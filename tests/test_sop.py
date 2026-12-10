"""SOP RAG: upload, retrieval, routing."""
import os
import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient

    from backend import app as backend_app
    from backend import rag
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sop"


@unittest.skipIf(TestClient is None, "fastapi/pypdf not installed")
class SopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["SOP_DIR"] = self.tmp.name
        rag.reset()
        self.client = TestClient(backend_app.app)

    def tearDown(self):
        os.environ.pop("SOP_DIR", None)
        rag.reset()
        self.tmp.cleanup()

    def upload_all(self):
        for pdf in sorted(SAMPLE.glob("*.pdf")):
            r = self.client.post("/api/sop", files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
            self.assertEqual(r.status_code, 200, r.text)

    def test_rejects_non_pdf(self):
        r = self.client.post("/api/sop", files={"file": ("a.pdf", b"hello", "application/pdf")})
        self.assertEqual(r.status_code, 422)

    def test_upload_list_delete(self):
        self.upload_all()
        docs = self.client.get("/api/sop").json()["documents"]
        self.assertEqual(len(docs), 3)
        doc_id = docs[0]["id"]
        self.assertEqual(self.client.get(f"/api/sop/{doc_id}/file").status_code, 200)
        self.assertTrue(self.client.get(f"/api/sop/{doc_id}/text").json()["pages"])
        self.assertEqual(self.client.delete(f"/api/sop/{doc_id}").status_code, 200)
        self.assertEqual(len(self.client.get("/api/sop").json()["documents"]), 2)

    def test_retrieval_finds_right_document(self):
        self.upload_all()
        hits = rag.search("What temperature should milk be stored at?")
        self.assertIn("Hygiene", hits[0]["filename"])

    def test_routing(self):
        self.upload_all()
        q = "What is the refund time limit?"
        self.assertTrue(rag.is_sop_question(q, rag.search(q)))
        q = "show daily revenue trend"
        self.assertFalse(rag.is_sop_question(q, rag.search(q)))

    def test_doc_rag_tool_returns_excerpts_and_sources(self):
        from types import SimpleNamespace
        from unittest import mock

        from langchain_core.messages import HumanMessage, ToolMessage

        from backend.chat import tools

        self.upload_all()
        no_history = SimpleNamespace(state={"messages": [HumanMessage("q")]})
        text, artifact = tools.doc_rag.func("What is the refund time limit?", runtime=no_history)
        self.assertIn("24 hours", text)
        self.assertEqual(artifact["kind"], "sop")
        self.assertTrue(artifact["sources"][0]["filename"])
        self.assertEqual(artifact["sources"][0]["n"], 1)
        self.assertTrue(text.startswith("[1] "))
        # A second search in the same turn continues the numbering, so [1] stays unambiguous.
        earlier = ToolMessage("x", tool_call_id="1", artifact={"kind": "sop", "sources": [{"n": 1}, {"n": 2}, {"n": 3}]})
        second_turn = SimpleNamespace(state={"messages": [HumanMessage("q"), earlier]})
        text2, artifact2 = tools.doc_rag.func("What is the refund time limit?", runtime=second_turn)
        self.assertEqual(artifact2["sources"][0]["n"], 4)
        self.assertTrue(text2.startswith("[4] "))
        # Sources from an earlier question do not count.
        new_question = SimpleNamespace(state={"messages": [HumanMessage("old"), earlier, HumanMessage("new")]})
        self.assertEqual(tools.doc_rag.func("refund", runtime=new_question)[1]["sources"][0]["n"], 1)
        with mock.patch.object(tools.rag, "search", return_value=[]):
            self.assertEqual(tools.doc_rag.func("zzzzqqqq", runtime=no_history)[0], tools.NO_SOP)


class FakeSupabase:
    """Generic PostgREST (eq filters, cascade from sop_documents) + Storage."""

    def __init__(self):
        self.tables, self.objects, self.rpc_rows = {}, {}, []

    @staticmethod
    def _match(row, params):
        return all(
            str(row.get(k)) == v.removeprefix("eq.")
            for k, v in params.items()
            if v.startswith("eq.")
        )

    def handler(self, request):
        import json

        import httpx

        path, method = request.url.path, request.method
        params = dict(request.url.params)
        if path.startswith("/storage/v1/object/"):
            name = path.removeprefix("/storage/v1/object/")
            if method == "POST":
                self.objects[name] = request.content
                return httpx.Response(200, json={"Key": name})
            if method == "DELETE":
                for prefix in json.loads(request.content)["prefixes"]:
                    self.objects.pop(f"{name}/{prefix}", None)
                return httpx.Response(200, json=[])
            if name not in self.objects:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, content=self.objects[name])
        if path.endswith("/rpc/match_sop_chunks"):
            return httpx.Response(200, json=self.rpc_rows)

        table = path.removeprefix("/rest/v1/")
        rows = self.tables.setdefault(table, [])
        if method == "GET":
            found = [r for r in rows if self._match(r, params)]
            offset = int(params.get("offset", 0))
            return httpx.Response(200, json=found[offset : offset + int(params.get("limit", 10**6))])
        if method == "DELETE":
            gone = [r for r in rows if self._match(r, params)]
            rows[:] = [r for r in rows if r not in gone]
            if table == "sop_documents":
                ids = {r["id"] for r in gone}
                for child in ("silver_sop_pages", "sop_chunks"):
                    kept = [r for r in self.tables.get(child, []) if r["doc_id"] not in ids]
                    self.tables[child] = kept
            return httpx.Response(204)
        if method == "PATCH":
            for r in rows:
                if self._match(r, params):
                    r.update(json.loads(request.content))
            return httpx.Response(204)
        body = json.loads(request.content)
        new = [{"created_at": "2025-01-01T00:00:00+00:00", **r} for r in body]
        rows.extend(new)
        return httpx.Response(201, json=new)


def blank_pdf() -> bytes:
    import io

    from pypdf import PdfWriter

    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=200, height=200)
    writer.write(out)
    return out.getvalue()


@unittest.skipIf(TestClient is None, "fastapi/pypdf not installed")
class SopPipelineTests(unittest.TestCase):
    """Bronze -> silver -> gold with Supabase configured."""

    def setUp(self):
        from contextlib import contextmanager
        from unittest import mock

        import httpx

        from backend import db

        env = {"SUPABASE_URL": "http://sb.test", "SUPABASE_SERVICE_KEY": "k", "GEMINI_API_KEY": "g"}
        patches = [
            mock.patch.dict(os.environ, env),
            mock.patch.object(rag, "embed", lambda texts, task: [[0.5] * rag.EMBED_DIM for _ in texts]),
        ]
        self.fake = FakeSupabase()
        self.http = httpx.Client(transport=httpx.MockTransport(self.fake.handler))

        @contextmanager
        def use(_client):
            yield self.http

        patches.append(mock.patch.object(db, "_use", use))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        rag.reset()
        self.addCleanup(rag.reset)
        self.client = TestClient(backend_app.app)
        self.pdf = sorted(SAMPLE.glob("*.pdf"))[0]

    def upload(self, data=None):
        data = data or self.pdf.read_bytes()
        return self.client.post("/api/sop", files={"file": (self.pdf.name, data, "application/pdf")})

    def rows(self, table):
        return self.fake.tables.get(table, [])

    def test_pdf_reaches_all_layers(self):
        r = self.upload()
        self.assertEqual(r.status_code, 200, r.text)
        doc = r.json()["document"]
        self.assertEqual((doc["indexed"], doc["warning"]), ("vector", ""))
        self.assertEqual(self.fake.objects[f"raw-files/sop/{doc['id']}.pdf"], self.pdf.read_bytes())
        self.assertTrue(self.rows("silver_sop_pages"))
        self.assertTrue(self.rows("sop_chunks")[0]["embedding"].startswith("["))
        [run] = self.rows("ingest_runs")
        self.assertEqual((run["status"], run["rows_new"]), ("success", len(self.rows("sop_chunks"))))
        # Consumers: list, text (silver), file (bronze), keyword fallback (silver).
        self.assertEqual([d["id"] for d in self.client.get("/api/sop").json()["documents"]], [doc["id"]])
        self.assertTrue(self.client.get(f"/api/sop/{doc['id']}/text").json()["pages"])
        self.assertEqual(self.client.get(f"/api/sop/{doc['id']}/file").content, self.pdf.read_bytes())
        self.assertEqual(rag.tfidf_search("refund hygiene stock")[0]["doc_id"], doc["id"])

    def test_same_pdf_twice_is_stored_once(self):
        self.upload()
        chunks = len(self.rows("sop_chunks"))
        doc = self.upload().json()["document"]
        self.assertTrue(doc["skipped"])
        self.assertEqual(len(self.rows("sop_chunks")), chunks)
        self.assertEqual(len(self.rows("ingest_runs")), 1)

    def test_scanned_pdf_fails_run_and_keeps_bronze(self):
        r = self.upload(blank_pdf())
        self.assertEqual(r.status_code, 422)
        [run] = self.rows("ingest_runs")
        self.assertEqual(run["status"], "failed")
        self.assertIn(run["file_path"], {k.removeprefix("raw-files/") for k in self.fake.objects})
        self.assertEqual(self.rows("sop_documents"), [])

    def test_embedding_failure_keeps_silver_and_retries_on_reupload(self):
        from unittest import mock

        def boom(texts, task):
            raise RuntimeError("quota")

        with mock.patch.object(rag, "embed", boom):
            doc = self.upload().json()["document"]
        self.assertEqual(doc["indexed"], "tfidf")
        self.assertIn("quota", doc["warning"])
        self.assertEqual(self.rows("sop_chunks"), [])
        self.assertTrue(rag.search("refund hygiene stock"))  # rpc empty -> TF-IDF over silver
        self.assertEqual(self.upload().json()["document"]["indexed"], "vector")
        self.assertTrue(self.rows("sop_chunks"))

    def test_delete_clears_all_layers(self):
        doc_id = self.upload().json()["document"]["id"]
        self.assertEqual(self.client.delete(f"/api/sop/{doc_id}").status_code, 200)
        self.assertEqual(self.fake.objects, {})
        for table in ("sop_documents", "silver_sop_pages", "sop_chunks"):
            self.assertEqual(self.rows(table), [], table)
        self.assertEqual(self.client.get("/api/sop").json()["documents"], [])
        self.assertEqual(self.client.delete(f"/api/sop/{doc_id}").status_code, 404)

    def test_vector_search_applies_threshold(self):
        row = {"doc_id": "d", "filename": "f.pdf", "page": 1, "content": "x"}
        self.fake.rpc_rows = [{**row, "similarity": 0.8}, {**row, "similarity": 0.2}]
        hits = rag.vector_search("q")
        self.assertEqual([h["method"] for h in hits], ["vector"])
        self.fake.rpc_rows = []
        self.assertIsNone(rag.vector_search("q"))


if __name__ == "__main__":
    unittest.main()