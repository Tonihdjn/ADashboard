"""Live artifacts (spec only, run on current data) and relative date filters."""
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import pandas as pd

from genbi.engine import build_schema
from genbi.spec import RELATIVE_PERIODS, normalize_spec, relative_range

try:
    from fastapi.testclient import TestClient

    from backend import app as backend_app
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None


class RelativeRangeTests(unittest.TestCase):
    def test_periods(self):
        today = date(2026, 3, 18)  # a Wednesday
        day = lambda s: s[:10]  # noqa: E731
        got = {name: tuple(map(day, relative_range(name, today))) for name in RELATIVE_PERIODS}
        self.assertEqual(got["today"], ("2026-03-18", "2026-03-18"))
        self.assertEqual(got["yesterday"], ("2026-03-17", "2026-03-17"))
        self.assertEqual(got["last_7_days"], ("2026-03-12", "2026-03-18"))
        self.assertEqual(got["last_30_days"], ("2026-02-17", "2026-03-18"))
        self.assertEqual(got["this_week"], ("2026-03-16", "2026-03-18"))
        self.assertEqual(got["this_month"], ("2026-03-01", "2026-03-18"))
        self.assertEqual(got["last_month"], ("2026-02-01", "2026-02-28"))
        self.assertEqual(got["this_year"], ("2026-01-01", "2026-03-18"))
        self.assertEqual(relative_range("last_month", date(2026, 1, 5))[0][:10], "2025-12-01")
        self.assertTrue(relative_range("today", today)[1].endswith("23:59:59.999999"))  # whole last day

    def test_normalize_keeps_relative_and_rejects_bad_use(self):
        frame = pd.DataFrame({"Tanggal & Waktu": pd.to_datetime(["2026-03-01"]), "Total_harga": [1.0]})
        schema = build_schema(frame)

        def panel(filter_):
            return {"title": "t", "panels": [{"title": "p", "type": "metric", "metric": "Total_harga",
                                              "agg": "sum", "filters": [filter_]}]}

        spec = normalize_spec(panel({"field": "Tanggal & Waktu", "relative": "this_month"}), schema)
        [filter_] = spec["panels"][0]["filters"]
        self.assertEqual((filter_["op"], filter_["relative"]), ("between", "this_month"))
        self.assertLess(filter_["value"][0], filter_["value"][1])
        for bad in ({"field": "Tanggal & Waktu", "relative": "next_decade"}, {"field": "Total_harga", "relative": "today"}):
            with self.assertRaises(Exception):
                normalize_spec(panel(bad), schema)


@unittest.skipIf(TestClient is None, "fastapi not installed")
class LiveArtifactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for patch in (
            mock.patch.object(backend_app, "ARTIFACT_DIR", Path(tmp.name)),
            mock.patch.dict(backend_app._live_cache, clear=True),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        now = datetime.now()
        self.frame = pd.DataFrame(
            {"Tanggal & Waktu": [now, now - timedelta(days=40)], "Total_harga": [100.0, 5000.0]}
        )
        self.dataset_id = backend_app.store_dataset(self.frame, "t.csv")
        self.client = TestClient(backend_app.app)
        self.body = {
            "kind": "live",
            "title": "Omset 30 hari",
            "payload": {
                "dataset_id": self.dataset_id,
                "spec": {
                    "title": "Omset",
                    "panels": [{"title": "Total", "type": "metric", "metric": "Total_harga", "agg": "sum",
                                "filters": [{"field": "Tanggal & Waktu", "relative": "last_30_days"}]}],
                },
            },
        }

    def total(self, artifact_id):
        got = self.client.get(f"/api/artifacts/{artifact_id}").json()
        self.assertEqual((got["kind"], got["live"]), ("bi", True))
        return got["payload"]["panels"][0]["value"]

    def test_link_runs_the_spec_on_current_data(self):
        with mock.patch.object(backend_app, "LIVE_TTL", 0):
            artifact_id = self.client.post("/api/artifacts", json=self.body).json()["id"]
            self.assertEqual(self.total(artifact_id), 100.0)  # the 40-day-old row is outside the period
            self.frame.loc[len(self.frame)] = [datetime.now(), 23.0]  # new data after publishing
            self.assertEqual(self.total(artifact_id), 123.0)

    def test_result_is_cached_for_the_ttl_and_stored_file_has_no_results(self):
        with mock.patch.object(backend_app, "LIVE_TTL", 3600):
            artifact_id = self.client.post("/api/artifacts", json=self.body).json()["id"]
            self.assertEqual(self.total(artifact_id), 100.0)
            self.frame.loc[len(self.frame)] = [datetime.now(), 23.0]
            self.assertEqual(self.total(artifact_id), 100.0)  # still the cached run
            self.client.delete(f"/api/artifacts/{artifact_id}")
            self.assertEqual(self.client.get(f"/api/artifacts/{artifact_id}").status_code, 404)
        stored = (backend_app.ARTIFACT_DIR / f"{artifact_id}.json")
        self.assertFalse(stored.exists())

    def test_live_needs_a_spec_with_panels(self):
        bad = {"kind": "live", "title": "x", "payload": {"spec": {"title": "x"}}}
        self.assertEqual(self.client.post("/api/artifacts", json=bad).status_code, 422)

    def test_stored_live_artifact_keeps_only_the_spec(self):
        self.body["payload"]["panels"] = [{"huge": "result"}]
        artifact_id = self.client.post("/api/artifacts", json=self.body).json()["id"]
        text = (backend_app.ARTIFACT_DIR / f"{artifact_id}.json").read_text(encoding="utf-8")
        self.assertNotIn("huge", text)


if __name__ == "__main__":
    unittest.main()
