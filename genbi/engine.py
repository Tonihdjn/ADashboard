"""Execution backends for Gen BI panels.

Two backends share one tidy output contract:

    metric   -> PanelResult(kind="metric", value=...)
    chart    -> DataFrame[dimension, value] (+ optional "series")
    heatmap  -> DataFrame pivot (index=dimension, columns=series)
    raw      -> DataFrame of selected columns (scatter/table)

The pandas backend is the default so the app works with an uploaded CSV.
The OpenSearch backend translates the same spec into query DSL.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass
class PanelResult:
    kind: str
    value: Any = None
    frame: pd.DataFrame | None = None
    x: str | None = None
    y: str | None = None


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


def _classify(series: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return "numeric"
    return "categorical"


def _sample(value: Any) -> Any:
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            return str(value)
    return value


def build_schema(df: pd.DataFrame) -> dict:
    columns = []
    for name in df.columns:
        series = df[name]
        values: list[Any] = []
        for value in series.dropna().unique()[:5]:
            sample = _sample(value)
            if sample not in values:
                values.append(sample)
        columns.append(
            {
                "name": str(name),
                "type": _classify(series),
                "sample": values,
            }
        )

    date_range = None
    for column in columns:
        if column["type"] == "datetime":
            series = df[column["name"]].dropna()
            if not series.empty:
                date_range = {
                    "min": str(series.min()),
                    "max": str(series.max()),
                }
            break

    return {
        "row_count": len(df),
        "columns": columns,
        "date_range": date_range,
    }


# ---------------------------------------------------------------------------
# Pandas backend
# ---------------------------------------------------------------------------


def _is_datetime(series: pd.Series) -> bool:
    return pd.api.types.is_datetime64_any_dtype(series)


def _apply_filters(df: pd.DataFrame, filters: list[dict]) -> pd.DataFrame:
    if not filters:
        return df
    out = df
    for item in filters:
        field = item.get("field")
        op = item.get("op")
        value = item.get("value")
        if not field or field not in out.columns or op is None:
            continue
        series = out[field]
        if _is_datetime(series) and op != "contains":
            if isinstance(value, list):
                value = [pd.to_datetime(v, errors="coerce") for v in value]
            else:
                value = pd.to_datetime(value, errors="coerce")

        if op == "eq":
            mask = series == value
        elif op == "neq":
            mask = series != value
        elif op == "gt":
            mask = series > value
        elif op == "gte":
            mask = series >= value
        elif op == "lt":
            mask = series < value
        elif op == "lte":
            mask = series <= value
        elif op == "in":
            mask = series.isin(value if isinstance(value, list) else [value])
        elif op == "not_in":
            mask = ~series.isin(value if isinstance(value, list) else [value])
        elif op == "contains":
            mask = series.astype(str).str.contains(str(value), case=False, na=False)
        elif op == "between":
            if not isinstance(value, list) or len(value) != 2:
                continue
            mask = series.between(value[0], value[1])
        else:
            continue

        try:
            out = out[mask.fillna(False)]
        except AttributeError:
            out = out[mask]
    return out.copy()


def _dimension_values(df: pd.DataFrame, dimension: str, grain: str | None) -> pd.Series:
    series = df[dimension]
    if not _is_datetime(series):
        return series
    grain = grain or "day"
    if grain == "hour":
        return series.dt.floor("h")
    if grain == "weekday":
        # Return the English day name so the axis label is readable ("Monday", "Friday" …).
        return series.dt.day_name()
    if grain == "day":
        return series.dt.floor("D")
    if grain == "week":
        return series.dt.to_period("W").dt.start_time
    if grain == "month":
        return series.dt.to_period("M").dt.start_time
    if grain == "year":
        return series.dt.to_period("Y").dt.start_time
    return series


def _to_python(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    return value


def _compute_metric(df: pd.DataFrame, panel: dict) -> Any:
    agg = panel["agg"]
    metric = panel.get("metric")
    if agg == "count":
        if metric:
            return int(df[metric].count())
        return len(df)
    if not metric:
        return None
    if agg == "nunique":
        return int(df[metric].nunique())
    return _to_python(df[metric].agg(agg))


class PandasBackend:
    def __init__(self, df: pd.DataFrame):
        self.df = df

    def run(self, panel: dict) -> PanelResult:
        ptype = panel["type"]
        df = _apply_filters(self.df, panel.get("filters", []))

        if ptype == "metric":
            return PanelResult(kind="metric", value=_compute_metric(df, panel))

        if ptype in ("scatter", "table") and panel["agg"] == "raw":
            selected: list[str] = []
            for column in (
                panel.get("dimension"),
                panel.get("metric"),
                panel.get("series"),
            ):
                if column and column not in selected:
                    selected.append(column)
            if ptype == "table" and not selected:
                selected = list(df.columns)
            frame = df[selected].head(panel["limit"]).copy()
            if ptype == "scatter":
                frame = frame.rename(
                    columns={
                        panel["dimension"]: "dimension",
                        panel["metric"]: "value",
                    }
                )
                if panel.get("series"):
                    frame = frame.rename(columns={panel["series"]: "series"})
            return PanelResult(kind="raw", frame=frame)

        work = df.copy()
        work["_dim"] = _dimension_values(
            work, panel["dimension"], panel.get("time_grain")
        )
        if panel.get("series"):
            work["_series"] = work[panel["series"]]

        group_columns = ["_dim"]
        if panel.get("series"):
            group_columns.append("_series")

        agg = panel["agg"]
        metric = panel.get("metric")
        if agg == "count":
            grouped = (
                work.groupby(group_columns, observed=True, dropna=True)
                .size()
                .rename("value")
            )
        elif agg == "nunique":
            grouped = (
                work.groupby(group_columns, observed=True, dropna=True)[metric]
                .nunique()
                .rename("value")
            )
        else:
            grouped = (
                work.groupby(group_columns, observed=True, dropna=True)[metric]
                .agg(agg)
                .rename("value")
            )

        frame = grouped.reset_index()
        frame = frame.rename(columns={"_dim": "dimension", "_series": "series"})

        if ptype in ("line", "area"):
            frame = frame.sort_values("dimension", kind="mergesort")
        elif panel.get("time_grain") == "weekday":
            # sort="desc" → value descending; anything else → Mon-Sun calendar order.
            _DOW = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            if panel.get("sort") == "desc":
                frame = frame.sort_values("value", ascending=False, kind="mergesort")
            else:
                cat = pd.Categorical(frame["dimension"], categories=_DOW, ordered=True)
                frame = frame.assign(dimension=cat).sort_values("dimension", kind="mergesort")
        elif panel.get("sort") == "desc":
            frame = frame.sort_values("value", ascending=False, kind="mergesort")
        elif panel.get("sort") == "asc":
            frame = frame.sort_values("value", ascending=True, kind="mergesort")

        if ptype in ("bar", "pie", "table"):
            frame = frame.head(panel["limit"])
        elif ptype in ("line", "area") and len(frame) > panel["limit"]:
            frame = frame.tail(panel["limit"])

        if ptype == "heatmap":
            pivot = frame.pivot_table(
                index="dimension",
                columns="series",
                values="value",
                aggfunc="first",
            )
            return PanelResult(kind="heatmap", frame=pivot)

        return PanelResult(kind="frame", frame=frame)


# ---------------------------------------------------------------------------
# OpenSearch backend
# ---------------------------------------------------------------------------


def make_opensearch_client():
    try:
        from opensearchpy import OpenSearch
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "The 'opensearch-py' package is not installed. Run: pip install opensearch-py"
        ) from exc

    host = os.getenv("OPENSEARCH_HOST", "http://localhost:9200")
    user = os.getenv("OPENSEARCH_USER")
    password = os.getenv("OPENSEARCH_PASSWORD")
    kwargs: dict[str, Any] = {"hosts": [host], "timeout": 60}
    if user:
        kwargs["http_auth"] = (user, password or "")
    if host.startswith("https"):
        kwargs["use_ssl"] = True
        kwargs["verify_certs"] = (
            os.getenv("OPENSEARCH_VERIFY_CERTS", "true").lower() == "true"
        )
    return OpenSearch(**kwargs)


def schema_from_opensearch(client, index: str) -> dict:
    try:
        mapping = client.indices.get_mapping(index=index)
    except Exception as exc:
        raise RuntimeError(
            f"Could not read the mapping of index '{index}'. "
            f"Make sure OpenSearch is running and the index has been loaded. Details: {exc}"
        ) from exc

    properties: dict[str, dict] = {}
    for body in mapping.values():
        properties.update(body.get("mappings", {}).get("properties", {}))

    columns = []
    for name, spec in properties.items():
        field_type = spec.get("type")
        if field_type == "date":
            column_type = "datetime"
        elif field_type in {
            "integer",
            "long",
            "short",
            "byte",
            "float",
            "double",
            "half_float",
            "scaled_float",
        }:
            column_type = "numeric"
        else:
            column_type = "categorical"
        columns.append({"name": str(name), "type": column_type, "sample": []})

    names = [column["name"] for column in columns]
    if names:
        try:
            response = client.search(index=index, body={"size": 5, "_source": names})
            docs = [hit.get("_source", {}) for hit in response["hits"]["hits"]]
            for column in columns:
                values = []
                for doc in docs:
                    value = doc.get(column["name"])
                    if value is None:
                        continue
                    text = str(value)
                    if text not in values:
                        values.append(text)
                    if len(values) >= 5:
                        break
                column["sample"] = values
        except Exception:  # noqa: BLE001, S110 - samples are best-effort
            pass

    date_range = None
    date_column = next(
        (column["name"] for column in columns if column["type"] == "datetime"), None
    )
    if date_column:
        try:
            response = client.search(
                index=index,
                body={
                    "size": 0,
                    "aggs": {
                        "min": {"min": {"field": date_column}},
                        "max": {"max": {"field": date_column}},
                    },
                },
            )
            low = response["aggregations"]["min"].get("value_as_string")
            high = response["aggregations"]["max"].get("value_as_string")
            if low or high:
                date_range = {"min": low, "max": high}
        except Exception:  # noqa: BLE001, S110 - date range is optional
            pass

    row_count = None
    try:
        row_count = int(client.count(index=index)["count"])
    except Exception:  # noqa: BLE001, S110 - row count is optional
        pass

    return {"row_count": row_count, "columns": columns, "date_range": date_range}


class OpenSearchBackend:
    def __init__(self, client, index: str, schema: dict):
        self.client = client
        self.index = index
        self.schema = schema

    # -- helpers ---------------------------------------------------------

    def _column_type(self, name: str) -> str:
        for column in self.schema.get("columns", []):
            if column["name"] == name:
                return column["type"]
        return "categorical"

    def _date_field(self) -> str | None:
        for column in self.schema.get("columns", []):
            if column["type"] == "datetime":
                return column["name"]
        return None

    def _filters(self, panel: dict) -> dict:
        clauses = []
        for item in panel.get("filters", []):
            field = item.get("field")
            op = item.get("op")
            value = item.get("value")
            if not field:
                continue
            if op == "eq":
                clauses.append({"term": {field: value}})
            elif op == "neq":
                clauses.append({"bool": {"must_not": [{"term": {field: value}}]}})
            elif op in ("gt", "gte", "lt", "lte"):
                clauses.append({"range": {field: {op: value}}})
            elif op == "in":
                clauses.append({"terms": {field: value}})
            elif op == "not_in":
                clauses.append({"bool": {"must_not": [{"terms": {field: value}}]}})
            elif op == "contains":
                clauses.append({"wildcard": {field: f"*{value}*"}})
            elif op == "between":
                clauses.append(
                    {"range": {field: {"gte": value[0], "lte": value[1]}}}
                )
        return {"bool": {"filter": clauses}} if clauses else {"match_all": {}}

    def _metric_agg(self, panel: dict) -> dict | None:
        agg = panel["agg"]
        metric = panel.get("metric")
        if agg == "count":
            return {"value_count": {"field": metric}} if metric else None
        if agg == "nunique":
            return {"cardinality": {"field": metric}}
        if agg == "median":
            return {"percentiles": {"field": metric, "percents": [50]}}
        return {agg: {"field": metric}}

    def _extract_value(self, result: dict, agg: str) -> Any:
        if not isinstance(result, dict):
            return None
        if agg == "median":
            return result.get("values", {}).get("50.0")
        return result.get("value")

    def _bucket_value(self, bucket: dict, panel: dict) -> Any:
        if panel["agg"] == "count" and not panel.get("metric"):
            return bucket.get("doc_count", 0)
        return self._extract_value(bucket.get("metric", {}), panel["agg"])

    def _dimension_bucket(self, panel: dict, metric_agg: dict | None) -> dict:
        dimension = panel["dimension"]
        dimension_type = self._column_type(dimension)
        limit = panel["limit"]
        if dimension_type == "datetime":
            grain = panel.get("time_grain") or "day"
            if grain == "weekday":
                # OpenSearch cannot group by a computed day-of-week without a scripted field.
                raise NotImplementedError("time_grain 'weekday' is only supported on the CSV/Pandas backend.")
            if grain == "hour":
                bucket = {
                    "date_histogram": {
                        "field": dimension,
                        "fixed_interval": "1h",
                        "min_doc_count": 0,
                    }
                }
            else:
                bucket = {
                    "date_histogram": {
                        "field": dimension,
                        "calendar_interval": grain,
                        "min_doc_count": 0,
                    }
                }
        else:
            order: dict[str, str] = {"_count": "desc"}
            if (
                metric_agg is not None
                and panel.get("sort") in ("asc", "desc")
                and panel["agg"] != "median"
            ):
                order = {"metric": panel["sort"]}
            bucket = {
                "terms": {
                    "field": dimension,
                    "size": limit,
                    "order": order,
                }
            }
        if metric_agg is not None:
            bucket["aggs"] = {"metric": metric_agg}
        return bucket

    # -- execution -------------------------------------------------------

    def run(self, panel: dict) -> PanelResult:
        ptype = panel["type"]
        query = self._filters(panel)

        if ptype == "metric":
            return PanelResult(kind="metric", value=self._metric(panel, query))

        if ptype in ("scatter", "table") and panel["agg"] == "raw":
            return PanelResult(kind="raw", frame=self._raw(panel, query))

        frame = self._grouped(panel, query)
        if ptype == "heatmap":
            pivot = frame.pivot_table(
                index="dimension",
                columns="series",
                values="value",
                aggfunc="first",
            )
            return PanelResult(kind="heatmap", frame=pivot)
        return PanelResult(kind="frame", frame=frame)

    def _metric(self, panel: dict, query: dict) -> Any:
        if panel["agg"] == "count" and not panel.get("metric"):
            response = self.client.search(
                index=self.index,
                body={"size": 0, "track_total_hits": True, "query": query},
            )
            total = response["hits"]["total"]
            return total["value"] if isinstance(total, dict) else total

        agg = self._metric_agg(panel)
        response = self.client.search(
            index=self.index,
            body={"size": 0, "query": query, "aggs": {"value": agg}},
        )
        return self._extract_value(response["aggregations"]["value"], panel["agg"])

    def _raw(self, panel: dict, query: dict) -> pd.DataFrame:
        selected = []
        for column in (
            panel.get("dimension"),
            panel.get("metric"),
            panel.get("series"),
        ):
            if column and column not in selected:
                selected.append(column)

        body: dict[str, Any] = {
            "size": panel["limit"],
            "query": query,
            "_source": selected or True,
        }
        date_field = self._date_field()
        if date_field:
            body["sort"] = [{date_field: "desc"}]

        response = self.client.search(index=self.index, body=body)
        rows = [
            hit.get("_source", {}) for hit in response.get("hits", {}).get("hits", [])
        ]
        frame = pd.DataFrame(rows)
        if (
            panel["type"] == "scatter"
            and panel.get("dimension")
            and panel.get("metric")
            and not frame.empty
        ):
            frame = frame.rename(
                columns={
                    panel["dimension"]: "dimension",
                    panel["metric"]: "value",
                }
            )
            if panel.get("series"):
                frame = frame.rename(columns={panel["series"]: "series"})
        return frame

    def _grouped(self, panel: dict, query: dict) -> pd.DataFrame:
        metric_agg = self._metric_agg(panel)
        bucket = self._dimension_bucket(panel, metric_agg)

        if panel.get("series"):
            series_agg: dict[str, Any] = {
                "terms": {"field": panel["series"], "size": min(panel["limit"], 50)}
            }
            if metric_agg is not None:
                series_agg["aggs"] = {"metric": metric_agg}
            bucket.setdefault("aggs", {})["series"] = series_agg

        response = self.client.search(
            index=self.index,
            body={
                "size": 0,
                "query": query,
                "aggs": {"groups": bucket},
            },
        )
        buckets = response.get("aggregations", {}).get("groups", {}).get("buckets", [])

        rows = []
        for bucket_item in buckets:
            key = bucket_item.get("key_as_string", bucket_item.get("key"))
            if isinstance(key, (int, float)) and panel.get("time_grain"):
                key = pd.to_datetime(key, unit="ms")
            if panel.get("series"):
                for series_bucket in bucket_item.get("series", {}).get("buckets", []):
                    rows.append(
                        {
                            "dimension": key,
                            "series": series_bucket.get("key"),
                            "value": self._bucket_value(series_bucket, panel),
                        }
                    )
            else:
                rows.append(
                    {
                        "dimension": key,
                        "value": self._bucket_value(bucket_item, panel),
                    }
                )

        columns = ["dimension", "value"]
        if panel.get("series"):
            columns.append("series")
        frame = pd.DataFrame(rows, columns=columns)
        if frame.empty:
            return frame

        if panel.get("time_grain"):
            frame["dimension"] = pd.to_datetime(frame["dimension"], errors="coerce")

        if panel["type"] in ("line", "area"):
            frame = frame.sort_values("dimension", kind="mergesort")
        elif panel.get("sort") == "desc":
            frame = frame.sort_values("value", ascending=False, kind="mergesort")
        elif panel.get("sort") == "asc":
            frame = frame.sort_values("value", ascending=True, kind="mergesort")
        return frame