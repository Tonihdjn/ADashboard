"""Chat artifacts table: cards built from a turn, the list/detail endpoints, and a failing store."""
import unittest
from unittest import mock

from backend.chat import artifact_log

try:
    from fastapi.testclient import TestClient

    from backend import app as backend_app
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None

ARTIFACTS = [
    {"kind": "bi", "spec": {"title": "Omset"}, "panels": [{}, {}]},
    {"kind": "bi", "spec": {"title": "Margin"}, "panels": [{}]},
    {"kind": "sop", "sources": [{"n": 1, "filename": "SOP-01.pdf"}, {"n": 1, "filename": "SOP-01.pdf"}]},
    {"kind": "db", "table": "produk", "rows": [{"a": 1}, {"a": 2}]},
    {"kind": "db", "table": "struk", "rows": []},
]


class CardsTests(unittest.TestCase):
    def test_cards_merge_dashboards_dedupe_sources_and_skip_empty_records(self):
        cards = {c["kind"]: c for c in artifact_log.cards_of(ARTIFACTS)}
        self.assertEqual(cards["bi"]["title"], "Omset \u00b7 Margin")
        self.assertEqual(cards["bi"]["subtitle"], "3 panels")
        self.assertEqual(cards["sources"], {"kind": "sources", "title": "SOP-01", "subtitle": "1 citation"})
        self.assertEqual(cards["records"]["subtitle"], "2 rows")
        self.assertEqual(artifact_log.cards_of([]), [])

    def test_record_never_raises_when_the_store_fails(self):
        with mock.patch.object(artifact_log.artifact_store, "save_turn", side_effect=RuntimeError("down")):
            artifact_log.record("demo", "s1", 1, "q", "standard", ARTIFACTS)  # must not raise

    def test_record_saves_one_row_per_turn_and_skips_empty(self):
        with mock.patch.object(artifact_log.artifact_store, "save_turn") as save:
            artifact_log.record("demo", "s1", 2, "grafik", "standard", ARTIFACTS)
            artifact_log.record("demo", "s1", 3, "halo", "standard", [])
        (rows,), _ = save.call_args
        self.assertEqual([(r["id"], r["user_id"], r["turn"]) for r in rows], [("s1:2", "demo", 2)])
        self.assertEqual(save.call_count, 1)


@unittest.skipIf(TestClient is None, "fastapi not installed")
class EndpointTests(unittest.TestCase):
    def test_list_and_detail(self):
        row = {"session_id": "s1", "turn": 2, "question": "q", "mode": "standard", "cards": [], "updated_at": "2026-01-01T00:00:00+00:00"}
        client = TestClient(backend_app.app)
        store = backend_app.artifact_store
        with mock.patch.object(store, "list_turns", return_value=[row]), mock.patch.object(
            store, "get_turn_payload", side_effect=lambda user, sid, turn: [{"kind": "bi"}] if user == "local" and turn == 2 else None
        ):
            turns = client.get("/api/chat/artifacts").json()["turns"]
            self.assertIsInstance(turns[0]["updated_at"], float)
            self.assertEqual(client.get("/api/chat/artifacts/s1/2").json(), {"artifacts": [{"kind": "bi"}]})
            self.assertEqual(client.get("/api/chat/artifacts/s1/9").status_code, 404)


    def test_list_is_paged_and_reports_whether_more_follow(self):
        rows = [{"session_id": "s", "turn": n, "question": "q", "mode": None, "cards": [], "updated_at": "2026-01-01T00:00:00+00:00"} for n in range(3)]
        client = TestClient(backend_app.app)
        seen = {}

        def fake(user, limit, offset):
            seen["args"] = (limit, offset)
            return rows[offset : offset + limit]

        with mock.patch.object(backend_app.artifact_store, "list_turns", side_effect=fake):
            first = client.get("/api/chat/artifacts", params={"limit": 2}).json()
            self.assertEqual((len(first["turns"]), first["has_more"], seen["args"]), (2, True, (3, 0)))
            last = client.get("/api/chat/artifacts", params={"limit": 2, "offset": 2}).json()
            self.assertEqual((len(last["turns"]), last["has_more"]), (1, False))
            self.assertEqual(client.get("/api/chat/artifacts", params={"limit": 0}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
