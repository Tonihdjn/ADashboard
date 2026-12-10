"""Master and target feeds (produk, pelanggan, target) against a fake Supabase."""
import io
import json
import os
import unittest
from contextlib import contextmanager
from unittest import mock

try:
    import httpx
    from fastapi.testclient import TestClient

    from backend import app as backend_app
    from backend import db
    from pipelines import feeds, sales
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None

PRODUK = (
    "Nama Produk,Kategori,Harga List,HPP,Catatan\n"
    "Kopi,Minuman,\"12,500\",4000,favorit\n"
    "Teh,Minuman,8000,,\n"
    "Roti,Makanan,abc,3000,\n"
).encode()


class FakeFeeds:
    """Storage, ingest_runs and the bronze/silver tables; the gold rpc just counts silver rows."""

    def __init__(self):
        self.objects, self.runs, self.tables = {}, {}, {}

    def rows(self, table):
        return self.tables.setdefault(table, [])

    def handler(self, request):
        path, method, params = request.url.path, request.method, request.url.params
        if path.startswith("/storage/v1/object/"):
            name = path.removeprefix("/storage/v1/object/")
            self.objects[name] = request.content
            return httpx.Response(200, json={"Key": name})
        table = path.removeprefix("/rest/v1/")
        if table.startswith("rpc/refresh_gold_"):
            feed = table.removeprefix("rpc/refresh_gold_")
            run_id = json.loads(request.content)["p_run"]
            return httpx.Response(200, json=len([r for r in self.rows(f"silver_{feed}") if r["run_id"] == run_id]))
        if method == "PATCH":
            self.runs[params["id"].removeprefix("eq.")].update(json.loads(request.content))
            return httpx.Response(204)
        if method == "DELETE":
            run_id = params["run_id"].removeprefix("eq.")
            self.tables[table] = [r for r in self.rows(table) if r["run_id"] != run_id]
            return httpx.Response(204)
        if method == "GET":
            if table == "ingest_runs":
                run_id = params["id"].removeprefix("eq.")
                return httpx.Response(200, json=[{"pipeline": r["pipeline"]} for i, r in self.runs.items() if i == run_id])
            wanted = params["run_id"].removeprefix("eq.")
            rows = [r for r in self.rows(table) if r["run_id"] == wanted]
            return httpx.Response(200, json=rows[int(params["offset"]) : int(params["offset"]) + int(params["limit"])])
        rows = json.loads(request.content)
        if table == "ingest_runs":
            self.runs.update({r["id"]: {**r, "status": "running"} for r in rows})
        else:
            self.rows(table).extend(rows)
        return httpx.Response(201)


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class FeedTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeFeeds()
        self.http = httpx.Client(transport=httpx.MockTransport(self.fake.handler))
        patcher = mock.patch.dict(os.environ, {"SUPABASE_URL": "http://sb.test", "SUPABASE_SERVICE_KEY": "k"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_produk_flows_bronze_silver_with_rejects(self):
        result = feeds.ingest("produk.csv", PRODUK, client=self.http)
        self.assertEqual(result["jenis"], "produk")
        self.assertEqual(
            (result["rows_in"], result["rows_ok"], result["rows_rejected"], result["rows_new"]), (3, 2, 1, 2)
        )
        self.assertEqual(self.fake.objects[f"raw-files/{result['file_path']}"], PRODUK)
        self.assertTrue(result["file_path"].startswith("produk/"))
        self.assertEqual(self.fake.runs[result["run_id"]]["status"], "success")
        bronze = self.fake.rows("bronze_produk")
        self.assertEqual((len(bronze), bronze[0]["harga_list"], bronze[0]["extra"]), (3, "12,500", {"Catatan": "favorit"}))
        kopi, teh = self.fake.rows("silver_produk")
        self.assertEqual((kopi["harga_list"], kopi["hpp"], kopi["extra"]), (12500.0, 4000.0, {"Catatan": "favorit"}))
        self.assertEqual((teh["hpp"], teh["kategori"]), (None, "Minuman"))
        [rejected] = self.fake.rows("silver_rejected_rows")
        self.assertEqual((rejected["row_no"], rejected["reason"]), (3, "Harga List is empty or invalid"))

    def test_target_period_becomes_first_of_month_and_blank_means_total(self):
        csv = b"Periode,Kategori,Nama Produk,Target Omset\n2026-03,,,\"5,000,000\"\n2026-03-17,Minuman,,2000000\n,Makanan,,1\n"
        result = feeds.ingest("t.csv", csv, client=self.http)
        self.assertEqual(result["jenis"], "target")
        total, minuman = self.fake.rows("silver_target")
        self.assertEqual((total["periode"], total["kategori"], total["target_omset"]), ("2026-03-01", None, 5000000.0))
        self.assertEqual((minuman["periode"], minuman["kategori"]), ("2026-03-01", "Minuman"))
        self.assertEqual(self.fake.rows("silver_rejected_rows")[0]["reason"], "Periode is empty or invalid")

    def test_pelanggan_and_missing_required_column(self):
        csv = b"Nama Pelanggan,Kontak,Kota,Tanggal Daftar\nAni,0812,Bandung,2025-04-18\nBudi,,,\n"
        feeds.ingest("p.csv", csv, client=self.http)
        ani, budi = self.fake.rows("silver_pelanggan")
        self.assertEqual((ani["kota"], ani["tanggal_daftar"]), ("Bandung", "2025-04-18"))
        self.assertEqual((budi["kontak"], budi["tanggal_daftar"]), (None, None))
        with self.assertRaises(sales.PipelineError):
            feeds.ingest("x.csv", b"Nama Produk,HPP\nA,1\n", "produk", client=self.http)
        failed = [r for r in self.fake.runs.values() if r["status"] == "failed"]
        self.assertIn("Harga List", failed[0]["error"])
        self.assertEqual(len(self.fake.rows("bronze_produk")), 1)  # raw rows stay

    def test_detect(self):
        cases = {
            ("Nama Produk", "Kategori", "Harga List"): "produk",
            ("Periode", "Target Omset"): "target",
            ("Nama Pelanggan", "Kota"): "pelanggan",
            ("ID Struk", "Nama Pelanggan", "Nama Produk"): "sales",
            ("Nama Produk",): None,
        }
        for headers, want in cases.items():
            self.assertEqual(feeds.detect(list(headers)), want, headers)
        with self.assertRaises(sales.PipelineError):
            feeds.ingest("x.csv", PRODUK, "bukan-jenis", client=self.http)

    def test_reprocess_replaces_silver(self):
        run_id = feeds.ingest("produk.csv", PRODUK, client=self.http)["run_id"]
        again = feeds.reprocess(run_id, client=self.http)
        self.assertEqual((again["jenis"], again["rows_ok"]), ("produk", 2))
        self.assertEqual(len(self.fake.rows("silver_produk")), 2)
        self.assertEqual(len(self.fake.rows("silver_rejected_rows")), 1)
        with self.assertRaises(sales.PipelineError):
            feeds.reprocess("00000000-0000-0000-0000-000000000000", client=self.http)

    def test_api_upload_master_needs_supabase_and_reports_run(self):
        @contextmanager
        def use(_client):
            yield self.http

        client = TestClient(backend_app.app)
        files = {"file": ("produk.csv", io.BytesIO(PRODUK), "text/csv")}
        with mock.patch.object(db, "_use", use):
            body = client.post("/api/upload", files=files).json()  # jenis detected from headers
        self.assertEqual((body["jenis"], body["run"]["rows_ok"], len(body["preview"])), ("produk", 2, 2))
        with mock.patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}):
            files = {"file": ("produk.csv", io.BytesIO(PRODUK), "text/csv")}
            self.assertEqual(client.post("/api/upload?jenis=produk", files=files).status_code, 400)


if __name__ == "__main__":
    unittest.main()
