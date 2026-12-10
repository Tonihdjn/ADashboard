import io
import unittest

try:
    import pandas as pd
    from fastapi.testclient import TestClient

    from backend import app as backend_app
except ImportError:  # pragma: no cover - optional API dependencies
    pd = None
    TestClient = None
    backend_app = None


CSV = (
    "Tanggal & Waktu,ID Struk,Tipe Penjualan,Nama Pelanggan,Nama Produk,"
    "Kategori,Jumlah Produk,Harga Produk,Metode Pembayaran\n"
    "01/01/2025 10.30,A,Online,Ani,Kopi,Minuman,2,\"10,000\",Cash\n"
    "01/01/2025 11.15,A,Online,Ani,Teh,Minuman,1,\"5,000\",Cash\n"
    "02/01/2025 09.00,B,Online,Budi,Roti,Makanan,3,\"20,000\",QRIS\n"
)


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class ApiTests(unittest.TestCase):
    def setUp(self):
        backend_app.DATASETS.clear()
        self.client = TestClient(backend_app.app)

    def upload(self) -> str:
        response = self.client.post(
            "/api/upload",
            files={"file": ("data.csv", io.BytesIO(CSV.encode()), "text/csv")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["dataset_id"]

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn(body["provider"], {"gemini", "ollama", "openai"})

    def test_upload_and_schema(self):
        dataset_id = self.upload()
        response = self.client.get(
            "/api/schema", params={"dataset_id": dataset_id}
        )
        self.assertEqual(response.status_code, 200)
        schema = response.json()["schema"]
        names = {column["name"] for column in schema["columns"]}
        self.assertIn("Total_harga", names)
        self.assertEqual(schema["row_count"], 3)

    def test_upload_rejects_missing_columns(self):
        response = self.client.post(
            "/api/upload",
            files={
                "file": (
                    "bad.csv",
                    io.BytesIO(b"foo,bar\n1,2\n"),
                    "text/csv",
                )
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_generate_uses_validated_spec(self):
        dataset_id = self.upload()
        original = backend_app.generate_valid_spec
        try:
            backend_app.generate_valid_spec = lambda *args, **kwargs: (
                {
                    "title": "Test",
                    "panels": [
                        {
                            "type": "metric",
                            "dimension": None,
                            "metric": "Total_harga",
                            "agg": "sum",
                        }
                    ],
                },
                "{}",
            )
            response = self.client.post(
                "/api/genbi/generate",
                json={
                    "question": "total omset",
                    "dataset_id": dataset_id,
                    "provider": "gemini",
                    "model": "gemini-2.5-flash",
                },
            )
        finally:
            backend_app.generate_valid_spec = original

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["spec"]["title"], "Test")
        self.assertEqual(body["panels"][0]["kind"], "metric")
        self.assertEqual(body["panels"][0]["value"], 85000)

    def test_run_rejects_invalid_spec(self):
        dataset_id = self.upload()
        response = self.client.post(
            "/api/genbi/run",
            json={
                "dataset_id": dataset_id,
                "spec": {
                    "panels": [
                        {
                            "type": "bar",
                            "dimension": "Tidak Ada",
                            "metric": "Total_harga",
                            "agg": "sum",
                        }
                    ]
                },
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_missing_dataset(self):
        response = self.client.post(
            "/api/genbi/generate",
            json={"question": "total", "dataset_id": "nope"},
        )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class StreamKeepAliveTests(unittest.TestCase):
    def test_slow_run_gets_keepalives_and_still_finishes(self):
        import time
        from unittest import mock

        def slow_events(*_args, **_kwargs):
            yield {"type": "progress", "text": "step 1"}
            time.sleep(0.35)  # quiet gap longer than the keep-alive interval below
            yield {"type": "done", "response": {"status": "done", "answer": "ok"}}

        client = TestClient(backend_app.app)
        with mock.patch.object(backend_app, "SSE_KEEPALIVE", 0.1), mock.patch.object(backend_app.chat_service, "chat", slow_events):
            text = client.post("/api/chat?stream=1", json={"question": "q"}).text
        self.assertTrue(text.startswith(": open"))
        self.assertIn(": keep-alive", text)
        self.assertLess(text.index('"progress"'), text.index('"done"'))

    def test_error_after_start_is_reported_as_an_event(self):
        from unittest import mock

        def failing(*_args, **_kwargs):
            yield {"type": "progress", "text": "step 1"}
            raise RuntimeError("model down")

        client = TestClient(backend_app.app)
        with mock.patch.object(backend_app.chat_service, "chat", failing):
            text = client.post("/api/chat?stream=1", json={"question": "q"}).text
        self.assertIn('"type": "error"', text)
        self.assertIn("model down", text)
