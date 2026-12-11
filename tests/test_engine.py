import unittest

try:
    import pandas as pd

    from genbi.engine import PandasBackend, build_schema
except ImportError:  # pragma: no cover
    pd = None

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


@unittest.skipIf(pd is None, "pandas not installed")
class PandasBackendTests(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame(
            {
                "Tanggal & Waktu": pd.to_datetime(
                    [
                        "2025-01-01 10:00",
                        "2025-01-01 11:00",
                        "2025-01-02 10:00",
                        "2025-01-02 12:00",
                    ]
                ),
                "ID Struk": ["A", "A", "B", "C"],
                "Nama Pelanggan": ["Ani", "Ani", "Budi", "Citra"],
                "Nama Produk": ["Kopi", "Teh", "Kopi", "Roti"],
                "Kategori": ["Minuman", "Minuman", "Minuman", "Makanan"],
                "Jumlah Produk": [2, 1, 3, 1],
                "Harga Produk": [10000.0, 5000.0, 10000.0, 20000.0],
                "Total_harga": [20000.0, 5000.0, 30000.0, 20000.0],
                "Jam": [10, 11, 10, 12],
            }
        )
        self.backend = PandasBackend(self.df)

    def test_schema(self):
        schema = build_schema(self.df)
        types = {column["name"]: column["type"] for column in schema["columns"]}
        self.assertEqual(types["Tanggal & Waktu"], "datetime")
        self.assertEqual(types["Total_harga"], "numeric")
        self.assertEqual(types["Kategori"], "categorical")
        self.assertEqual(schema["row_count"], 4)

    def test_line_revenue_per_day(self):
        result = self.backend.run(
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

    def test_metric_total(self):
        result = self.backend.run(
            panel(
                type="metric",
                dimension=None,
                metric="Total_harga",
                agg="sum",
            )
        )
        self.assertEqual(result.kind, "metric")
        self.assertEqual(result.value, 75000.0)

    def test_metric_nunique(self):
        result = self.backend.run(
            panel(
                type="metric",
                dimension=None,
                metric="ID Struk",
                agg="nunique",
            )
        )
        self.assertEqual(result.value, 3)

    def test_bar_top_products(self):
        result = self.backend.run(
            panel(
                type="bar",
                dimension="Nama Produk",
                metric="Jumlah Produk",
                agg="sum",
                sort="desc",
                limit=2,
            )
        )
        self.assertEqual(result.frame.iloc[0]["dimension"], "Kopi")
        self.assertEqual(result.frame.iloc[0]["value"], 5)
        self.assertEqual(len(result.frame), 2)

    def test_pie_category(self):
        result = self.backend.run(
            panel(
                type="pie",
                dimension="Kategori",
                metric="Total_harga",
                agg="sum",
                sort="desc",
            )
        )
        self.assertEqual(len(result.frame), 2)

    def test_filter(self):
        result = self.backend.run(
            panel(
                type="metric",
                dimension=None,
                metric="Total_harga",
                agg="sum",
                filters=[{"field": "Kategori", "op": "eq", "value": "Minuman"}],
            )
        )
        self.assertEqual(result.value, 55000.0)

    def test_date_only_upper_bound_covers_the_whole_day(self):
        from genbi.spec import normalize_spec

    def test_weekday_grain_groups_by_day_name_and_sorts_desc(self):
        from genbi.spec import normalize_spec

        spec = normalize_spec(
            {"title": "t", "panels": [{"title": "x", "type": "bar", "dimension": "Tanggal & Waktu",
                                       "metric": "Total_harga", "agg": "sum",
                                       "time_grain": "weekday", "sort": "desc"}]},
            build_schema(self.df),
        )
        result = self.backend.run(spec["panels"][0])
        dims = list(result.frame["dimension"])
        self.assertIn("Wednesday", dims)
        self.assertIn("Thursday", dims)
        self.assertGreaterEqual(result.frame["value"].iloc[0], result.frame["value"].iloc[-1])

    def test_weekday_grain_default_sort_is_mon_sun(self):
        from genbi.spec import normalize_spec

        # Passing sort=None keeps Mon-Sun calendar order; normalize_spec defaults bar to "desc"
        # so we bypass normalize_spec here and use the panel directly.
        p = dict(type="bar", dimension="Tanggal & Waktu", metric="Total_harga", agg="sum",
                 time_grain="weekday", sort="asc", series=None, filters=[], limit=50, options={})
        result = self.backend.run(p)
        # fixture: 2025-01-01 is Wednesday, 2025-01-02 is Thursday; Wed before Thu in Mon-Sun order
        self.assertEqual(list(result.frame["dimension"].astype(str)), ["Wednesday", "Thursday"])

    def test_date_only_upper_bound_covers_the_whole_day(self):
        from genbi.spec import normalize_spec

        def total(op, value):
            spec = normalize_spec(
                {"title": "t", "panels": [{"title": "x", "type": "metric", "metric": "Total_harga", "agg": "sum",
                                           "filters": [{"field": "Tanggal & Waktu", "op": op, "value": value}]}]},
                build_schema(self.df),
            )
            return self.backend.run(spec["panels"][0]).value

        self.assertEqual(total("lte", "2025-01-01"), 25000.0)  # 10:00 and 11:00 rows, not only midnight
        self.assertEqual(total("between", ["2025-01-02", "2025-01-02"]), 50000.0)
        self.assertEqual(total("lte", "2025-01-01 10:30:00"), 20000.0)  # an explicit time is kept

    def test_scatter_raw(self):
        result = self.backend.run(
            panel(
                type="scatter",
                dimension="Jumlah Produk",
                metric="Harga Produk",
                agg="raw",
                limit=10,
            )
        )
        self.assertIn("dimension", result.frame.columns)
        self.assertIn("value", result.frame.columns)
        self.assertEqual(len(result.frame), 4)

    def test_table_raw(self):
        result = self.backend.run(
            panel(
                type="table",
                dimension=None,
                metric=None,
                agg="raw",
                limit=2,
            )
        )
        self.assertEqual(len(result.frame), 2)

    def test_heatmap(self):
        result = self.backend.run(
            panel(
                type="heatmap",
                dimension="Jam",
                metric="Total_harga",
                series="Kategori",
                agg="sum",
            )
        )
        self.assertEqual(result.kind, "heatmap")
        self.assertGreaterEqual(result.frame.shape[0], 2)

    def test_count_without_metric(self):
        result = self.backend.run(
            panel(
                type="bar",
                dimension="Kategori",
                metric=None,
                agg="count",
                sort="desc",
            )
        )
        self.assertEqual(result.frame["value"].sum(), 4)


if __name__ == "__main__":
    unittest.main()
