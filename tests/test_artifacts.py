"""Published artifacts: publish, read back, unpublish, id validation."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from fastapi.testclient import TestClient

    from backend import app as backend_app
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None


@unittest.skipIf(TestClient is None, "fastapi not installed")
class ArtifactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(backend_app, "ARTIFACT_DIR", Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.client = TestClient(backend_app.app)

    def test_roundtrip_and_unpublish(self):
        body = {"kind": "bi", "title": "Omset", "payload": {"spec": {"panels": []}}}
        artifact_id = self.client.post("/api/artifacts", json=body).json()["id"]
        got = self.client.get(f"/api/artifacts/{artifact_id}").json()
        self.assertEqual(got["title"], "Omset")
        self.client.delete(f"/api/artifacts/{artifact_id}")
        self.assertEqual(self.client.get(f"/api/artifacts/{artifact_id}").status_code, 404)

    def test_rejects_bad_id_and_kind(self):
        self.assertEqual(self.client.get("/api/artifacts/not-an-id").status_code, 422)
        bad = {"kind": "x", "title": "t", "payload": {}}
        self.assertEqual(self.client.post("/api/artifacts", json=bad).status_code, 422)


if __name__ == "__main__":
    unittest.main()
