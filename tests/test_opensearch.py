import unittest

try:
    import pandas as pd

    from genbi.engine import OpenSearchBackend
except ImportError:  # pragma: no cover
    pd = None

SCHEMA = {
    "row_count": 4,
    "columns": [
        {"name": "Tanggal & Waktu", "type": "datetime", "sample": []},
        {"name": "ID Struk", "type": "categorical", "sample": []},
        {"name": "Kategori", "type": "categorical", "sample": []},
        {"name": "Jumlah Produk", "type": "numeric", "sample": []},
        {"name": "Harga Produk", "type": "numeric", "sample": []},
        {"name": "Total_harga", "type": "numeric", "sample": []},
    ],
    "date_range": None,
}

PANEL_DEFAULTS = {
    "series": None,
    "time_grain": None,
    "filters": [],
    "sort": None,
    "limit": 100,
    "options": {},
}


def panel(**overrides):
    value = dict(PANEL_DEFAULTS)
    value.update(overrides)
    return value


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.bodies = []

    def search(self, index, body):
        self.bodies.append(body)
        return self.response


@unittest.skipIf(pd is None, "pandas not installed")
class OpenSearchBackendTests(unittest.TestCase):
    def test_line_date_histogram(self):
        client = FakeClient(
            {
                "aggregations": {
                    "groups": {
                        "buckets": [
                            {
                                "key_as_string": "2025-01-01T00:00:00.000Z",
                                "key": 1735689600000,
                                "doc_count": 2,
                                "metric": {"value": 25000.0},
                            },
                            {
                                "key_as_string": "2025-01-02T00:00:00.000Z",
                                "key": 1735776000000,
                                "doc_count": 2,
                                "metric": {"value": 50000.0},
                            },
                        ]
                    }
                }
            }
        )
        backend = OpenSearchBackend(client, "sales", SCHEMA)
        result = backend.run(
            panel(
                type="line",
                dimension="Tanggal & Waktu",
                metric="Total_harga",
                agg="sum",
                time_grain="day",
                sort="asc",
            )
        )
        self.assertEqual(len(result.frame), 2)
        self.assertEqual(result.frame["value"].tolist(), [25000.0, 50000.0])
        body = client.bodies[0]
        self.assertEqual(
            body["aggs"]["groups"]["date_histogram"]["field"],
            "Tanggal & Waktu",
        )
        self.assertEqual(
            body["aggs"]["groups"]["aggs"]["metric"],
            {"sum": {"field": "Total_harga"}},
        )

    def test_metric_sum(self):
        client = FakeClient({"aggregations": {"value": {"value": 75000.0}}})
        backend = OpenSearchBackend(client, "sales", SCHEMA)
        result = backend.run(
            panel(
                type="metric",
                dimension=None,
                metric="Total_harga",
                agg="sum",
            )
        )
        self.assertEqual(result.value, 75000.0)

    def test_metric_count(self):
        client = FakeClient({"hits": {"total": {"value": 4}}})
        backend = OpenSearchBackend(client, "sales", SCHEMA)
        result = backend.run(
            panel(type="metric", dimension=None, metric=None, agg="count")
        )
        self.assertEqual(result.value, 4)

    def test_terms_bar(self):
        client = FakeClient(
            {
                "aggregations": {
                    "groups": {
                        "buckets": [
                            {
                                "key": "Minuman",
                                "doc_count": 3,
                                "metric": {"value": 55000.0},
                            },
                            {
                                "key": "Makanan",
                                "doc_count": 1,
                                "metric": {"value": 20000.0},
                            },
                        ]
                    }
                }
            }
        )
        backend = OpenSearchBackend(client, "sales", SCHEMA)
        result = backend.run(
            panel(
                type="bar",
                dimension="Kategori",
                metric="Total_harga",
                agg="sum",
                sort="desc",
                limit=2,
            )
        )
        self.assertEqual(result.frame.iloc[0]["dimension"], "Minuman")
        self.assertEqual(result.frame.iloc[0]["value"], 55000.0)
        body = client.bodies[0]
        self.assertEqual(body["aggs"]["groups"]["terms"]["field"], "Kategori")

    def test_filter_is_pushed_down(self):
        client = FakeClient({"aggregations": {"value": {"value": 55000.0}}})
        backend = OpenSearchBackend(client, "sales", SCHEMA)
        backend.run(
            panel(
                type="metric",
                dimension=None,
                metric="Total_harga",
                agg="sum",
                filters=[
                    {"field": "Kategori", "op": "eq", "value": "Minuman"}
                ],
            )
        )
        body = client.bodies[0]
        self.assertEqual(
            body["query"]["bool"]["filter"][0],
            {"term": {"Kategori": "Minuman"}},
        )

    def test_raw_scatter(self):
        client = FakeClient(
            {
                "hits": {
                    "hits": [
                        {
                            "_source": {
                                "Jumlah Produk": 2,
                                "Harga Produk": 10000,
                            }
                        },
                        {
                            "_source": {
                                "Jumlah Produk": 3,
                                "Harga Produk": 10000,
                            }
                        },
                    ]
                }
            }
        )
        backend = OpenSearchBackend(client, "sales", SCHEMA)
        result = backend.run(
            panel(
                type="scatter",
                dimension="Jumlah Produk",
                metric="Harga Produk",
                agg="raw",
                limit=10,
            )
        )
        self.assertEqual(len(result.frame), 2)
        self.assertIn("dimension", result.frame.columns)
        self.assertIn("value", result.frame.columns)


if __name__ == "__main__":
    unittest.main()
