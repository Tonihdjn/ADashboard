"""Dashboard specification for Gen BI.

The LLM returns JSON. This module is the *only* place that decides whether
that JSON is safe and executable. It never evaluates code, never accepts
arbitrary expressions, and only allows columns that exist in the data.

Pure Python: no pandas/streamlit imports, so it can be tested anywhere.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

CHART_TYPES = {
    "line",
    "area",
    "bar",
    "pie",
    "scatter",
    "metric",
    "table",
    "heatmap",
}
AGGREGATIONS = {"sum", "mean", "count", "nunique", "min", "max", "median"}
FILTER_OPS = {
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "not_in",
    "contains",
    "between",
}
# A filter {"field": <date column>, "relative": <name>} is re-resolved to a "between" on every run,
# so a published live dashboard keeps showing "this month" instead of the month it was made in.
RELATIVE_PERIODS = (
    "today",
    "yesterday",
    "last_7_days",
    "last_30_days",
    "this_week",
    "this_month",
    "last_month",
    "this_year",
)
TIME_GRAINS = {"hour", "weekday", "day", "week", "month", "year"}
SORT_ORDERS = {"asc", "desc"}
FORMATS = {"currency", "number", "percent"}

MAX_PANELS = 8
MAX_FILTERS = 10
MAX_LIMIT = 5000

# Small models often use synonyms. Normalize them instead of forcing a repair.
CHART_ALIASES = {
    "donut": "pie",
    "column": "bar",
    "kpi": "metric",
    "number": "metric",
    "timeseries": "line",
    "time_series": "line",
}
AGG_ALIASES = {
    "avg": "mean",
    "average": "mean",
    "total": "sum",
    "distinct": "nunique",
    "unique": "nunique",
    "count_distinct": "nunique",
    "countdistinct": "nunique",
}
TIME_GRAIN_ALIASES = {
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
    "yearly": "year",
    "hourly": "hour",
    "by day of week": "weekday",
    "per day of week": "weekday",
    "by weekday": "weekday",
}
SORT_ALIASES = {"ascending": "asc", "descending": "desc"}
FILTER_OP_ALIASES = {
    "=": "eq",
    "==": "eq",
    "!=": "neq",
    "<>": "neq",
    ">": "gt",
    ">=": "gte",
    "<": "lt",
    "<=": "lte",
    "not in": "not_in",
    "like": "contains",
}

DEFAULT_LIMITS = {
    "line": 5000,
    "area": 5000,
    "bar": 50,
    "pie": 20,
    "scatter": 2000,
    "table": 200,
    "heatmap": 100,
    "metric": 1,
}


class SpecError(ValueError):
    """Raised when the LLM (or a user) produces an invalid dashboard spec."""

    def __init__(self, errors: list[str] | str):
        if isinstance(errors, str):
            errors = [errors]
        self.errors = errors
        super().__init__("; ".join(errors))


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _column_index(schema: dict) -> dict[str, dict]:
    """Lower-case name -> column metadata."""
    return {str(c["name"]).lower(): c for c in schema.get("columns", [])}


def _resolve_column(
    value: Any,
    index: dict[str, dict],
    errors: list[str],
    label: str,
) -> str | None:
    if _is_blank(value):
        return None
    if not isinstance(value, str):
        errors.append(f"{label} must be a column name (string).")
        return None
    key = value.strip()
    # Exact match first (column names are case-sensitive in pandas).
    for column in index.values():
        if column["name"] == key:
            return key
    hit = index.get(key.lower())
    if hit:
        return hit["name"]
    available = ", ".join(sorted(c["name"] for c in index.values()))
    errors.append(f"{label}: column '{value}' not found. Available columns: {available}.")
    return None


def _parse_datetime(value: Any) -> str | None:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).isoformat()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).isoformat()
        except ValueError:
            continue
    return None


def _day_end(raw: Any, parsed: str) -> str:
    """A date without a time ("2026-03-31") as an upper bound means the whole day."""
    is_date = isinstance(raw, date) and not isinstance(raw, datetime)
    if is_date or (isinstance(raw, str) and ":" not in raw):
        return datetime.combine(datetime.fromisoformat(parsed).date(), time.max).isoformat()
    return parsed


_INVALID = object()


def _coerce_filter_value(
    value: Any,
    column_type: str,
    op: str,
    errors: list[str],
    label: str,
) -> Any:
    if op in ("in", "not_in"):
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",") if part.strip()]
        if not isinstance(value, (list, tuple)):
            errors.append(f"{label}: the value for '{op}' must be a list.")
            return _INVALID
        values = list(value)
        if column_type == "numeric":
            try:
                values = [float(v) for v in values]
            except (TypeError, ValueError):
                errors.append(f"{label}: the '{op}' values must be numbers.")
                return _INVALID
        elif column_type == "datetime":
            parsed = [_parse_datetime(v) for v in values]
            if any(v is None for v in parsed):
                errors.append(f"{label}: invalid date value.")
                return _INVALID
            values = parsed
        else:
            values = [str(v) for v in values]
        return values

    if op == "between":
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",") if part.strip()]
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            errors.append(f"{label}: 'between' needs exactly 2 values.")
            return _INVALID
        low, high = value
        if column_type == "numeric":
            try:
                return [float(low), float(high)]
            except (TypeError, ValueError):
                errors.append(f"{label}: the 'between' bounds must be numbers.")
                return _INVALID
        if column_type == "datetime":
            low_dt, high_dt = _parse_datetime(low), _parse_datetime(high)
            if low_dt is None or high_dt is None:
                errors.append(f"{label}: invalid 'between' date bounds.")
                return _INVALID
            return [low_dt, _day_end(high, high_dt)]
        return [str(low), str(high)]

    if op == "contains":
        if value is None:
            errors.append(f"{label}: the 'contains' value must not be empty.")
            return _INVALID
        return str(value)

    # Scalar comparison.
    if column_type == "numeric":
        try:
            return float(value)
        except (TypeError, ValueError):
            errors.append(f"{label}: the value must be a number.")
            return _INVALID
    if column_type == "datetime":
        parsed = _parse_datetime(value)
        if parsed is None:
            errors.append(f"{label}: invalid date value.")
            return _INVALID
        return _day_end(value, parsed) if op == "lte" else parsed
    if value is None:
        errors.append(f"{label}: the filter value must not be empty.")
        return _INVALID
    return str(value)


def relative_range(name: str, today: date | None = None) -> tuple[str, str]:
    """ISO start and end (inclusive, whole days) of a relative period.

    shortcut: "today" is the server date; add a timezone setting if the server is not in
    the business timezone.
    """
    d = today or date.today()
    if name == "today":
        a = b = d
    elif name == "yesterday":
        a = b = d - timedelta(days=1)
    elif name == "last_7_days":
        a, b = d - timedelta(days=6), d
    elif name == "last_30_days":
        a, b = d - timedelta(days=29), d
    elif name == "this_week":
        a, b = d - timedelta(days=d.weekday()), d
    elif name == "this_month":
        a, b = d.replace(day=1), d
    elif name == "last_month":
        b = d.replace(day=1) - timedelta(days=1)
        a = b.replace(day=1)
    else:  # this_year
        a, b = d.replace(month=1, day=1), d
    return datetime.combine(a, time.min).isoformat(), datetime.combine(b, time.max).isoformat()


def _normalize_filters(
    raw_filters: Any,
    index: dict[str, dict],
    label: str,
    errors: list[str],
) -> list[dict]:
    if raw_filters in (None, ""):
        return []
    if not isinstance(raw_filters, list):
        errors.append(f"{label}.filters must be a list.")
        return []
    if len(raw_filters) > MAX_FILTERS:
        raw_filters = raw_filters[:MAX_FILTERS]

    out: list[dict] = []
    for i, raw in enumerate(raw_filters):
        item_label = f"{label}.filters[{i + 1}]"
        if not isinstance(raw, dict):
            errors.append(f"{item_label} must be an object.")
            continue
        field = _resolve_column(raw.get("field"), index, errors, f"{item_label}.field")
        if not field:
            continue
        if raw.get("relative"):
            name = str(raw["relative"]).strip().lower()
            if name not in RELATIVE_PERIODS:
                errors.append(f"{item_label}.relative '{name}' is not supported. Choose from: {list(RELATIVE_PERIODS)}.")
            elif index[field.lower()]["type"] != "datetime":
                errors.append(f"{item_label}: 'relative' only works on date columns.")
            else:
                start, end = relative_range(name)
                out.append({"field": field, "op": "between", "value": [start, end], "relative": name})
            continue
        op = str(raw.get("op") or "eq").strip().lower()
        op = FILTER_OP_ALIASES.get(op, op)
        if op not in FILTER_OPS:
            errors.append(
                f"{item_label}.op '{op}' is not supported. Choose from: {sorted(FILTER_OPS)}."
            )
            continue
        column_type = index[field.lower()]["type"]
        value = _coerce_filter_value(
            raw.get("value"), column_type, op, errors, item_label
        )
        if value is _INVALID:
            continue
        out.append({"field": field, "op": op, "value": value})
    return out


def _as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(value)


def _normalize_options(raw: Any, label: str, errors: list[str]) -> dict:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        errors.append(f"{label}.options must be an object.")
        return {}
    out: dict[str, Any] = {}
    for key in ("stacked", "donut", "horizontal", "show_legend"):
        if key in raw:
            out[key] = _as_bool(raw[key])
    fmt = raw.get("format")
    if fmt in FORMATS:
        out["format"] = fmt
    return out


def _infer_format(metric: str | None) -> str:
    if metric:
        name = metric.lower()
        if any(
            token in name
            for token in (
                "harga",
                "total",
                "omset",
                "revenue",
                "penjualan",
                "belanja",
                "spend",
                "pendapatan",
            )
        ):
            return "currency"
        if any(token in name for token in ("persen", "percent", "rate", "ratio")):
            return "percent"
    return "number"


def _default_title(panel: dict) -> str:
    ptype = panel["type"]
    metric = panel.get("metric") or "count"
    dimension = panel.get("dimension")
    if ptype == "metric":
        return f"{panel['agg'].title()} {metric}"
    if ptype == "table":
        return "Data Table"
    if ptype == "heatmap":
        return f"{metric.title()} by {dimension} and {panel.get('series')}"
    if ptype == "pie":
        return f"Share of {metric} by {dimension}"
    return f"{ptype.title()} of {metric} by {dimension}"


def _normalize_panel(
    raw: Any,
    position: int,
    index: dict[str, dict],
    errors: list[str],
) -> dict | None:
    label = f"Panel {position + 1}"
    if not isinstance(raw, dict):
        errors.append(f"{label} must be an object.")
        return None

    ptype = str(raw.get("type") or "").strip().lower()
    ptype = CHART_ALIASES.get(ptype, ptype)
    if ptype not in CHART_TYPES:
        errors.append(
            f"{label}.type '{ptype}' is not supported. Choose from: {sorted(CHART_TYPES)}."
        )
        return None

    dimension = _resolve_column(
        raw.get("dimension"), index, errors, f"{label}.dimension"
    )
    metric = _resolve_column(raw.get("metric"), index, errors, f"{label}.metric")
    series = _resolve_column(raw.get("series"), index, errors, f"{label}.series")

    # Scatter and ungrouped tables always use raw rows.
    if ptype == "scatter" or (ptype == "table" and dimension is None):
        agg = "raw"
    else:
        agg = str(raw.get("agg") or "").strip().lower()
        agg = AGG_ALIASES.get(agg, agg)
        if not agg:
            agg = "sum" if metric else "count"

    if agg not in AGGREGATIONS and agg != "raw":
        errors.append(
            f"{label}.agg '{agg}' is not supported. Choose from: {sorted(AGGREGATIONS)} or 'raw'."
        )
        return None
    if agg == "raw" and ptype not in ("scatter", "table"):
        errors.append(f"{label}.agg 'raw' is only for scatter/table.")
        return None
    if agg in AGGREGATIONS and agg != "count" and metric is None:
        errors.append(f"{label}.metric is required for the '{agg}' aggregation.")
        return None
    if agg == "nunique" and metric is None:
        errors.append(f"{label}.metric is required for the 'nunique' aggregation.")
        return None

    if ptype == "metric":
        if dimension is not None:
            errors.append(f"{label}: a 'metric' panel must not have a dimension.")
            return None
        if metric is None and agg != "count":
            errors.append(f"{label}: panel 'metric' butuh metric.")
            return None
    elif ptype == "heatmap":
        if dimension is None or series is None:
            errors.append(f"{label}: a heatmap needs a dimension and a series.")
            return None
    elif ptype == "scatter":
        if dimension is None or metric is None:
            errors.append(f"{label}: a scatter needs a dimension (x) and a metric (y).")
            return None
    elif ptype == "table" and dimension is None:
        if metric is not None or series is not None:
            errors.append(
                f"{label}: a table without a dimension must not have a metric/series."
            )
            return None
    else:
        # line, area, bar, pie, grouped table
        if dimension is None:
            errors.append(f"{label}: tipe '{ptype}' butuh dimension.")
            return None
        if metric is None and agg != "count":
            errors.append(f"{label}: tipe '{ptype}' butuh metric.")
            return None

    if series is not None and series == dimension:
        series = None
    if ptype == "pie":
        series = None

    dimension_type = index[dimension.lower()]["type"] if dimension else None
    time_grain = raw.get("time_grain")
    if dimension_type != "datetime":
        time_grain = None
    else:
        time_grain = str(time_grain or "").strip().lower() or None
        time_grain = TIME_GRAIN_ALIASES.get(time_grain, time_grain)
        if time_grain is not None and time_grain not in TIME_GRAINS:
            errors.append(
                f"{label}.time_grain '{time_grain}' is invalid. Choose from: {sorted(TIME_GRAINS)}."
            )
            return None
        if time_grain is None and ptype in ("line", "area", "bar", "heatmap"):
            time_grain = "day"  # default; "weekday" must be set explicitly

    sort = raw.get("sort")
    if sort is not None:
        sort = str(sort).strip().lower()
        sort = SORT_ALIASES.get(sort, sort)
        if sort not in SORT_ORDERS:
            errors.append(f"{label}.sort must be 'asc' or 'desc'.")
            return None
    if sort is None:
        if ptype in ("line", "area"):
            sort = "asc"
        elif ptype in ("bar", "pie"):
            sort = "desc"

    try:
        limit = int(raw.get("limit") or DEFAULT_LIMITS.get(ptype, 100))
    except (TypeError, ValueError):
        errors.append(f"{label}.limit must be an integer.")
        return None
    limit = max(1, min(limit, MAX_LIMIT))

    filters = _normalize_filters(raw.get("filters"), index, label, errors)
    options = _normalize_options(raw.get("options"), label, errors)
    options.setdefault("format", _infer_format(metric))

    title = raw.get("title")
    if _is_blank(title):
        title = _default_title(
            {
                "type": ptype,
                "agg": agg,
                "metric": metric,
                "dimension": dimension,
                "series": series,
            }
        )
    title = str(title).strip()[:120]

    description = raw.get("description")
    description = str(description).strip()[:300] if description else ""

    return {
        "title": title,
        "description": description,
        "type": ptype,
        "dimension": dimension,
        "metric": metric,
        "series": series,
        "agg": agg,
        "time_grain": time_grain,
        "filters": filters,
        "sort": sort,
        "limit": limit,
        "options": options,
    }


def normalize_spec(spec: Any, schema: dict) -> dict:
    """Validate and normalize an LLM dashboard spec.

    Raises:
        SpecError: with a list of human-readable problems.
    """
    if not isinstance(spec, dict):
        raise SpecError("The spec must be a JSON object.")

    errors: list[str] = []
    index = _column_index(schema)

    title = spec.get("title")
    title = str(title).strip()[:120] if title else "Gen BI Dashboard"
    description = spec.get("description")
    description = str(description).strip()[:500] if description else ""

    raw_panels = spec.get("panels")
    if not isinstance(raw_panels, list) or not raw_panels:
        raise SpecError("The spec must have at least one panel.")
    if len(raw_panels) > MAX_PANELS:
        raw_panels = raw_panels[:MAX_PANELS]

    panels: list[dict] = []
    for i, raw in enumerate(raw_panels):
        panel = _normalize_panel(raw, i, index, errors)
        if panel is not None:
            panels.append(panel)

    if errors:
        raise SpecError(errors)
    if not panels:
        raise SpecError("There are no valid panels.")

    return {
        "title": title,
        "description": description,
        "panels": panels,
    }
