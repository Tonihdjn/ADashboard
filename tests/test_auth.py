"""Demo login (backend/auth.py + middleware) and conversation ownership (chat_sessions)."""
import os
import unittest
from unittest import mock

from tests.test_artifacts import patch_store

try:
    from fastapi.testclient import TestClient

    from backend import app as backend_app
    from backend import auth
    from backend.chat import service, sessions
except ImportError:  # pragma: no cover - optional API dependencies
    TestClient = None

ENV = {"DEMO_USERNAME": "demo", "DEMO_PASSWORD": "s3cret-pass", "DEMO_NAME": "Demo ADashboard", "AUTH_SECRET": "x" * 32}


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class AuthTests(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.dict(os.environ, ENV), mock.patch.object(backend_app.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)
        patch_store(self)
        self.client = TestClient(backend_app.app)

    def login(self, password="s3cret-pass"):
        return self.client.post("/api/login", json={"username": "Demo", "password": password})

    def test_protected_routes_need_a_token(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/schema").status_code, 401)
        self.assertEqual(self.client.get("/api/chat/sessions").status_code, 401)
        # published links stay public: a missing one is 404, not 401
        self.assertEqual(self.client.get("/api/artifacts/0123456789abcdef").status_code, 404)
        self.assertEqual(self.client.delete("/api/artifacts/0123456789abcdef").status_code, 401)

    def test_login_issues_a_token_for_the_demo_user(self):
        self.assertEqual(self.login("wrong").status_code, 401)
        body = self.login().json()
        self.assertEqual(body["user"], {"username": "demo", "name": "Demo ADashboard"})
        me = self.client.get("/api/me", headers={"Authorization": f"Bearer {body['token']}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["username"], "demo")
        # query token is accepted for plain links such as the SOP PDF
        self.assertEqual(self.client.get(f"/api/sessions-nope?token={body['token']}").status_code, 404)

    def test_tampered_or_expired_tokens_are_rejected(self):
        token = self.login().json()["token"]
        body, _, sig = token.partition(".")
        self.assertIsNone(auth.read_token(body + "x." + sig))
        self.assertIsNone(auth.read_token(body + "." + sig[:-2] + "aa"))
        with mock.patch.object(auth.time, "time", return_value=10**12):
            self.assertIsNone(auth.read_token(token))


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class SessionOwnershipTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(sessions, "_memory", {})
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_the_owner_sees_or_continues_a_conversation(self):
        sessions.touch("t1", "demo", "Berapa total omset?")
        self.assertEqual([s["title"] for s in service.list_sessions("demo")], ["Berapa total omset?"])
        self.assertEqual(service.list_sessions("other"), [])
        with self.assertRaises(LookupError):
            service.history("t1", "other")
        with self.assertRaises(LookupError):
            service.chat("hi", "standard", "t1", {"user_id": "other"})
        with self.assertRaises(LookupError):
            service.delete_session("t1", "other")

