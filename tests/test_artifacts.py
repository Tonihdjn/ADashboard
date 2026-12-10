"""Published artifacts: publish, read back, unpublish, id validation, expiry and view count."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

try:
    from fastapi.testclient import TestClient

    from backend import app as backend_app
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None


class FakeStore:
    """In-memory stand-in for backend.artifact_store (the Supabase table)."""

    def __init__(self):
        self.rows: dict[str, dict] = {}

    def insert(self, row):
        self.rows[row["id"]] = {**row, "created_at": datetime.now(timezone.utc).isoformat(),
                                "view_count": 0, "last_viewed_at": None}

    def get(self, artifact_id):
        return self.rows.get(artifact_id)

    def record_view(self, artifact_id, views):
        self.rows[artifact_id]["view_count"] = views + 1

    def list_for(self, owner, source_id=None):
        return [r for r in self.rows.values() if r["owner"] == owner and (source_id is None or r.get("source_id") == source_id)]

    def update(self, artifact_id, changes):
        self.rows[artifact_id].update(changes)

    def delete(self, artifact_id):
        self.rows.pop(artifact_id, None)


def patch_store(case: unittest.TestCase) -> FakeStore:
    fake = FakeStore()
    for name in ("insert", "get", "record_view", "list_for", "update", "delete"):
        patch = mock.patch.object(backend_app.artifact_store, name, getattr(fake, name))
        patch.start()
        case.addCleanup(patch.stop)
    return fake


@unittest.skipIf(TestClient is None, "fastapi not installed")
class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.store = patch_store(self)
        self.client = TestClient(backend_app.app)

    def test_roundtrip_and_unpublish(self):
        body = {"kind": "bi", "title": "Omset", "payload": {"spec": {"panels": []}}}
        artifact_id = self.client.post("/api/artifacts", json=body).json()["id"]
        got = self.client.get(f"/api/artifacts/{artifact_id}").json()
        self.assertEqual(got["title"], "Omset")
        self.client.delete(f"/api/artifacts/{artifact_id}")
        self.assertEqual(self.client.get(f"/api/artifacts/{artifact_id}").status_code, 404)

    def test_list_counts_views_and_expires(self):
        body = {"kind": "bi", "title": "Omset", "payload": {"spec": {"panels": []}}}
        made = self.client.post("/api/artifacts", json=body).json()
        self.assertIsNotNone(made["expires_at"])
        never = self.client.post("/api/artifacts", json={**body, "ttl_days": None}).json()
        self.assertIsNone(never["expires_at"])
        self.client.get(f"/api/artifacts/{made['id']}")
        self.client.get(f"/api/artifacts/{made['id']}")
        rows = {a["id"]: a for a in self.client.get("/api/artifacts").json()["artifacts"]}
        self.assertEqual(rows[made["id"]]["view_count"], 2)
        self.assertFalse(rows[made["id"]]["expired"])
        # Force expiry: the link answers 410 and the list flags it.
        self.store.rows[made["id"]]["expires_at"] = "2000-01-01T00:00:00+00:00"
        self.assertEqual(self.client.get(f"/api/artifacts/{made['id']}").status_code, 410)
        rows = {a["id"]: a for a in self.client.get("/api/artifacts").json()["artifacts"]}
        self.assertTrue(rows[made["id"]]["expired"])
        self.assertFalse(rows[never["id"]]["expired"])

    def test_links_are_tied_to_the_card_they_came_from(self):
        body = {"kind": "bi", "title": "Omset", "payload": {"spec": {"panels": []}}}
        a = self.client.post("/api/artifacts", json={**body, "source_id": "s1:2:bi"}).json()["id"]
        self.client.post("/api/artifacts", json={**body, "source_id": "s1:3:bi"})
        self.client.post("/api/artifacts", json=body)
        found = self.client.get("/api/artifacts", params={"source_id": "s1:2:bi"}).json()["artifacts"]
        self.assertEqual([x["id"] for x in found], [a])
        self.assertEqual(len(self.client.get("/api/artifacts").json()["artifacts"]), 3)
        self.assertNotIn("source_id", self.store.rows[a]["data"])  # metadata only, not in the shared payload
    def test_view_limit_blocks_the_link_after_n_opens(self):
        body = {"kind": "bi", "title": "Omset", "payload": {"spec": {"panels": []}}, "max_views": 2}
        artifact_id = self.client.post("/api/artifacts", json=body).json()["id"]
        self.assertEqual([self.client.get(f"/api/artifacts/{artifact_id}").status_code for _ in range(3)], [200, 200, 410])
        listed = self.client.get("/api/artifacts").json()["artifacts"][0]
        self.assertTrue(listed["exhausted"])
        self.assertEqual(listed["max_views"], 2)

    def test_chosen_expiry_is_validated(self):
        body = {"kind": "bi", "title": "t", "payload": {"spec": {"panels": []}}}
        soon = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        made = self.client.post("/api/artifacts", json={**body, "expires_at": soon}).json()
        self.assertEqual(datetime.fromisoformat(made["expires_at"]), datetime.fromisoformat(soon))
        for bad in ((datetime.now(timezone.utc) - timedelta(hours=1)), (datetime.now(timezone.utc) + timedelta(days=400))):
            response = self.client.post("/api/artifacts", json={**body, "expires_at": bad.isoformat()})
            self.assertEqual(response.status_code, 422)

    def test_patch_changes_only_the_sent_limits(self):
        body = {"kind": "bi", "title": "t", "payload": {"spec": {"panels": []}}, "max_views": 5}
        artifact_id = self.client.post("/api/artifacts", json=body).json()["id"]
        before = self.store.rows[artifact_id]["expires_at"]
        self.assertEqual(self.client.patch(f"/api/artifacts/{artifact_id}", json={"max_views": 9}).status_code, 200)
        self.assertEqual(self.store.rows[artifact_id]["max_views"], 9)
        self.assertEqual(self.store.rows[artifact_id]["expires_at"], before)  # not sent, not changed
        self.client.patch(f"/api/artifacts/{artifact_id}", json={"expires_at": None, "max_views": None})
        self.assertIsNone(self.store.rows[artifact_id]["expires_at"])
        self.assertIsNone(self.store.rows[artifact_id]["max_views"])
        self.store.rows[artifact_id]["owner"] = "someone-else"
        self.assertEqual(self.client.patch(f"/api/artifacts/{artifact_id}", json={"max_views": 1}).status_code, 404)
    def test_rejects_bad_id_and_kind(self):
        self.assertEqual(self.client.get("/api/artifacts/not-an-id").status_code, 422)
        bad = {"kind": "x", "title": "t", "payload": {}}
        self.assertEqual(self.client.post("/api/artifacts", json=bad).status_code, 422)


if __name__ == "__main__":
    unittest.main()
