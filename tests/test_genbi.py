import os
import unittest
from unittest.mock import patch

from genbi.fallback import generate_spec
from genbi.llm import parse_json
from genbi.spec import SpecError, normalize_spec

SCHEMA = {
    "row_count": 10,
    "columns": [
        {"name": "Tanggal & Waktu", "type": "datetime", "sample": []},
        {"name": "ID Struk", "type": "categorical", "sample": []},
        {"name": "Nama Pelanggan", "type": "categorical", "sample": []},
        {"name": "Nama Produk", "type": "categorical", "sample": []},
        {"name": "Kategori", "type": "categorical", "sample": []},
        {"name": "Jumlah Produk", "type": "numeric", "sample": []},
        {"name": "Harga Produk", "type": "numeric", "sample": []},
        {"name": "Total_harga", "type": "numeric", "sample": []},
        {"name": "Jam", "type": "numeric", "sample": []},
    ],
    "date_range": None,
}


class SpecTests(unittest.TestCase):
    def test_minimal_line_gets_defaults(self):
        spec = normalize_spec(
            {
                "title": "Test",
                "panels": [
                    {
                        "type": "line",
                        "dimension": "Tanggal & Waktu",
                        "metric": "Total_harga",
                        "agg": "sum",
                    }
                ],
            },
            SCHEMA,
        )
        panel = spec["panels"][0]
        self.assertEqual(panel["time_grain"], "day")
        self.assertEqual(panel["sort"], "asc")
        self.assertEqual(panel["options"]["format"], "currency")

    def test_case_insensitive_columns(self):
        spec = normalize_spec(
            {
                "panels": [
                    {
                        "type": "bar",
                        "dimension": "kategori",
                        "metric": "total_harga",
                        "agg": "sum",
                    }
                ]
            },
            SCHEMA,
        )
        panel = spec["panels"][0]
        self.assertEqual(panel["dimension"], "Kategori")
        self.assertEqual(panel["metric"], "Total_harga")

    def test_invalid_column_raises(self):
        with self.assertRaises(SpecError):
            normalize_spec(
                {
                    "panels": [
                        {
                            "type": "bar",
                            "dimension": "Tidak Ada",
                            "metric": "Total_harga",
                            "agg": "sum",
                        }
                    ]
                },
                SCHEMA,
            )

    def test_metric_cannot_have_dimension(self):
        with self.assertRaises(SpecError):
            normalize_spec(
                {
                    "panels": [
                        {
                            "type": "metric",
                            "dimension": "Kategori",
                            "metric": "Total_harga",
                            "agg": "sum",
                        }
                    ]
                },
                SCHEMA,
            )

    def test_scatter_forces_raw(self):
        spec = normalize_spec(
            {
                "panels": [
                    {
                        "type": "scatter",
                        "dimension": "Jumlah Produk",
                        "metric": "Harga Produk",
                        "agg": "mean",
                    }
                ]
            },
            SCHEMA,
        )
        self.assertEqual(spec["panels"][0]["agg"], "raw")

    def test_synonym_aliases(self):
        spec = normalize_spec(
            {
                "panels": [
                    {
                        "type": "column",
                        "dimension": "Kategori",
                        "metric": "Total_harga",
                        "agg": "avg",
                        "sort": "descending",
                    },
                    {
                        "type": "line",
                        "dimension": "Tanggal & Waktu",
                        "metric": "Total_harga",
                        "agg": "total",
                        "time_grain": "daily",
                    },
                ]
            },
            SCHEMA,
        )
        self.assertEqual(spec["panels"][0]["type"], "bar")
        self.assertEqual(spec["panels"][0]["agg"], "mean")
        self.assertEqual(spec["panels"][0]["sort"], "desc")
        self.assertEqual(spec["panels"][1]["time_grain"], "day")

    def test_string_booleans_in_options(self):
        spec = normalize_spec(
            {
                "panels": [
                    {
                        "type": "bar",
                        "dimension": "Kategori",
                        "metric": "Total_harga",
                        "agg": "sum",
                        "options": {"stacked": "false", "horizontal": "true"},
                    }
                ]
            },
            SCHEMA,
        )
        options = spec["panels"][0]["options"]
        self.assertFalse(options["stacked"])
        self.assertTrue(options["horizontal"])

    def test_filter_validation(self):
        spec = normalize_spec(
            {
                "panels": [
                    {
                        "type": "bar",
                        "dimension": "Kategori",
                        "metric": "Total_harga",
                        "agg": "sum",
                        "filters": [
                            {
                                "field": "Kategori",
                                "op": "in",
                                "value": ["A", "B"],
                            }
                        ],
                    }
                ]
            },
            SCHEMA,
        )
        self.assertEqual(
            spec["panels"][0]["filters"][0]["value"], ["A", "B"]
        )

    def test_bad_filter_operator(self):
        with self.assertRaises(SpecError):
            normalize_spec(
                {
                    "panels": [
                        {
                            "type": "bar",
                            "dimension": "Kategori",
                            "metric": "Total_harga",
                            "agg": "sum",
                            "filters": [
                                {"field": "Kategori", "op": "drop", "value": "A"}
                            ],
                        }
                    ]
                },
                SCHEMA,
            )

    def test_fallback_dashboard_is_valid(self):
        raw = generate_spec(
            "Buat dashboard tren omset harian, top 5 produk, "
            "dan share omset per kategori",
            SCHEMA,
        )
        spec = normalize_spec(raw, SCHEMA)
        self.assertGreaterEqual(len(spec["panels"]), 3)
        types = {panel["type"] for panel in spec["panels"]}
        self.assertIn("line", types)
        self.assertIn("bar", types)
        self.assertIn("pie", types)

    def test_fallback_kpi_is_valid(self):
        raw = generate_spec(
            "Tampilkan KPI total omset dan jumlah transaksi", SCHEMA
        )
        spec = normalize_spec(raw, SCHEMA)
        self.assertTrue(
            any(panel["type"] == "metric" for panel in spec["panels"])
        )

    def test_fallback_hour_is_valid(self):
        raw = generate_spec(
            "Analisis jam sibuk: rata-rata jumlah produk per jam", SCHEMA
        )
        spec = normalize_spec(raw, SCHEMA)
        self.assertTrue(
            any(
                panel["dimension"] == "Jam" and panel["type"] == "line"
                for panel in spec["panels"]
            )
        )


class LLMFlowTests(unittest.TestCase):
    def test_generate_valid_spec(self):
        from genbi import llm

        original = llm._chat
        try:
            llm._chat = lambda messages, model, force_json=True, provider=None: (
                '{"title":"T","panels":[{"type":"bar","dimension":"Kategori",'
                '"metric":"Total_harga","agg":"sum"}]}'
            )
            spec, raw = llm.generate_valid_spec(
                "top kategori", SCHEMA, model="fake"
            )
            self.assertEqual(spec["panels"][0]["dimension"], "Kategori")
            self.assertIn("panels", raw)
        finally:
            llm._chat = original

    def test_repair_attempt(self):
        from genbi import llm

        original = llm._chat
        calls = {"count": 0}

        def fake_chat(messages, model, force_json=True, provider=None):
            calls["count"] += 1
            if calls["count"] == 1:
                return '{"panels":[{"type":"nope"}]}'
            return (
                '{"panels":[{"type":"metric","dimension":null,'
                '"metric":"Total_harga","agg":"sum"}]}'
            )

        try:
            llm._chat = fake_chat
            spec, _raw = llm.generate_valid_spec(
                "total omset", SCHEMA, model="fake"
            )
            self.assertEqual(calls["count"], 2)
            self.assertEqual(spec["panels"][0]["type"], "metric")
        finally:
            llm._chat = original

    def test_provider_is_forwarded(self):
        from genbi import llm

        original = llm._chat
        captured = {}

        def fake_chat(messages, model, force_json=True, provider=None):
            captured["provider"] = provider
            return (
                '{"panels":[{"type":"metric","dimension":null,'
                '"metric":"Total_harga","agg":"sum"}]}'
            )

        try:
            llm._chat = fake_chat
            llm.generate_valid_spec(
                "total omset", SCHEMA, model="gemini-2.5-flash", provider="gemini"
            )
            self.assertEqual(captured["provider"], "gemini")
        finally:
            llm._chat = original

    def test_default_provider_is_gemini(self):
        from genbi import llm

        with patch.dict(os.environ, {"GENBI_PROVIDER": ""}, clear=False):
            self.assertEqual(llm.resolve_provider(), "gemini")
        with patch.dict(os.environ, {"GENBI_PROVIDER": "ollama"}, clear=False):
            self.assertEqual(llm.resolve_provider(), "ollama")
        with self.assertRaises(llm.LLMError):
            llm.resolve_provider("unknown")

    def test_gemini_requires_api_key(self):
        from genbi import llm

        with patch.dict(
            os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}, clear=False
        ):
            with self.assertRaises(llm.LLMError) as ctx:
                llm._gemini_chat(
                    [{"role": "user", "content": "hi"}], "gemini-2.5-flash"
                )
            self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_gemini_message_mapping(self):
        from genbi import llm

        class FakeConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        class FakeTypes:
            GenerateContentConfig = FakeConfig

        class FakeResponse:
            text = '{"panels": []}'

        class FakeModels:
            def __init__(self):
                self.calls = []

            def generate_content(self, **kwargs):
                self.calls.append(kwargs)
                return FakeResponse()

        class FakeClient:
            def __init__(self):
                self.models = FakeModels()

        client = FakeClient()
        messages = [
            {"role": "system", "content": "SYSTEM RULES"},
            {"role": "user", "content": "QUESTION"},
            {"role": "assistant", "content": "OLD"},
            {"role": "user", "content": "REPAIR"},
        ]
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False),
            patch.object(llm, "_gemini_client", return_value=client),
            patch.object(llm, "_gemini_sdk", return_value=(object(), FakeTypes)),
        ):
            text = llm._gemini_chat(messages, "gemini-2.5-flash")

        self.assertEqual(text, '{"panels": []}')
        call = client.models.calls[0]
        self.assertEqual(call["model"], "gemini-2.5-flash")
        self.assertEqual(
            [item["role"] for item in call["contents"]],
            ["user", "model", "user"],
        )
        self.assertEqual(call["config"].kwargs["system_instruction"], "SYSTEM RULES")
        self.assertEqual(
            call["config"].kwargs["response_mime_type"], "application/json"
        )
        self.assertEqual(call["config"].kwargs["temperature"], 0)


class ParseJsonTests(unittest.TestCase):
    def test_markdown_fence(self):
        self.assertEqual(
            parse_json('```json\n{"a": 1}\n```'),
            {"a": 1},
        )

    def test_trailing_comma(self):
        self.assertEqual(
            parse_json('{"a": 1, "b": [2, 3,],}'),
            {"a": 1, "b": [2, 3]},
        )

    def test_python_style_quotes(self):
        self.assertEqual(parse_json("{'a': 1}"), {"a": 1})

    def test_missing_json(self):
        with self.assertRaises(ValueError):
            parse_json("no json here")


if __name__ == "__main__":
    unittest.main()
