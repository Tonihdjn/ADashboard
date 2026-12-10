"""Sales pipeline: bronze -> silver -> gold against a fake Supabase."""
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
    from genbi.engine import build_schema
    from pipelines import sales
except ImportError:  # pragma: no cover - optional dependencies
    TestClient = None

CSV = (
    "Tanggal & Waktu,ID Struk,Tipe Penjualan,Nama Pelanggan,Nama Produk,"
    "Kategori,Jumlah Produk,Harga Produk,Metode Pembayaran\n"
    "01/01/2025 10.30,A,Online,Ani,Kopi,Minuman,2,\"10,000\",Cash\n"
    "01/01/2025 11.15,A,Online,Ani,Teh,Minuman,1,\"5,000\",Cash\n"
    "02/01/2025 09.00,B,Online,Budi,Roti,Makanan,3,\"20,000\",QRIS\n"
    "bukan tanggal,C,Online,Cici,Roti,Makanan,1,\"20,000\",QRIS\n"
).encode()


class FakeSupabase:
    """Just enough PostgREST + Storage for the sales pipeline.

    ``refresh_gold_sales`` mimics the SQL function (supabase/medallion.sql, tested on a real
    Postgres separately): first row per (id_struk, nama_produk, tanggal_waktu) wins.
    """

    def __init__(self):
        self.objects, self.runs = {}, {}
        self.tables = {"bronze_sales": [], "silver_sales": [], "silver_rejected_rows": []}
        self.gold = []

    def refresh_gold(self, run_id):
        keys = {(g["id_struk"], g["nama_produk"], g["tanggal_waktu"]) for g in self.gold}
        new = 0
        for r in self.tables["silver_sales"]:
            key = (r["id_struk"], r["nama_produk"], r["tanggal_waktu"])
            if r["run_id"] != run_id or key in keys:
                continue
            keys.add(key)
            new += 1
            attrs = {
                "Tipe Penjualan": r["tipe_penjualan"],
                "Nama Pelanggan": r["nama_pelanggan"],
                "Metode Pembayaran": r["metode_pembayaran"],
            }
            extra = {**r["extra"], **{k: v for k, v in attrs.items() if v is not None}}
            self.gold.append({**{k: r[k] for k in sales.COLUMNS.values()}, "extra": extra, "id": len(self.gold) + 1})
        return new

    def handler(self, request):
        path, method = request.url.path, request.method
        params = request.url.params
        if path.startswith("/storage/v1/object/"):
            name = path.removeprefix("/storage/v1/object/")
            if method == "POST":
                self.objects[name] = request.content
                return httpx.Response(200, json={"Key": name})
            if name not in self.objects:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, content=self.objects[name])

        table = path.removeprefix("/rest/v1/")
        if table == "rpc/refresh_gold_sales":
            return httpx.Response(200, json=self.refresh_gold(json.loads(request.content)["p_run"]))
        if method == "PATCH":
            self.runs[params["id"].removeprefix("eq.")].update(json.loads(request.content))
            return httpx.Response(204)
        if method == "DELETE":
            run_id = params["run_id"].removeprefix("eq.")
            self.tables[table][:] = [r for r in self.tables[table] if r["run_id"] != run_id]
            return httpx.Response(204)
        if method == "GET":
            if table == "ingest_runs":
                return httpx.Response(200, json=[{"id": i} for i in self.runs if i == params["id"].removeprefix("eq.")])
            offset, limit = int(params["offset"]), int(params["limit"])
            rows = self.gold if table == "gold_sales" else [
                r for r in self.tables[table] if r["run_id"] == params["run_id"].removeprefix("eq.")
            ]
            return httpx.Response(200, json=rows[offset : offset + limit])
        rows = json.loads(request.content)
        if table == "ingest_runs":
            self.runs.update({r["id"]: {**r, "status": "running"} for r in rows})
        else:
            self.tables[table].extend(rows)
        return httpx.Response(201)

    @property
    def silver(self):
        return self.tables["silver_sales"]


@unittest.skipIf(TestClient is None, "fastapi/httpx not installed")
class SalesPipelineTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self.http = httpx.Client(transport=httpx.MockTransport(self.fake.handler))
        env = {"SUPABASE_URL": "http://sb.test", "SUPABASE_SERVICE_KEY": "k"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_csv_reaches_gold_with_archive_bronze_and_run_log(self):
        result = sales.run("jan.csv", CSV, client=self.http)
        self.assertEqual(
            (result["rows_in"], result["rows_ok"], result["rows_rejected"], result["rows_new"]),
            (4, 3, 1, 3),
        )
        self.assertEqual(self.fake.objects[f"raw-files/{result['file_path']}"], CSV)
        self.assertEqual(self.fake.runs[result["run_id"]]["status"], "success")
        bronze = self.fake.tables["bronze_sales"]
        self.assertEqual(len(bronze), 4)  # raw: even the bad row, values untouched
        self.assertEqual((bronze[0]["harga_produk"], bronze[0]["jumlah_produk"]), ("10,000", "2"))
        self.assertEqual(len(self.fake.silver), 3)
        self.assertEqual(self.fake.silver[0]["total_harga"], 20000)
        self.assertEqual(self.fake.gold[0]["extra"]["Metode Pembayaran"], "Cash")
        [rejected] = self.fake.tables["silver_rejected_rows"]
        self.assertEqual((rejected["row_no"], rejected["reason"]), (4, "Tanggal & Waktu is invalid"))
        self.assertEqual(rejected["raw"]["Nama Pelanggan"], "Cici")

    def test_same_file_twice_does_not_duplicate_gold(self):
        sales.run("jan.csv", CSV, client=self.http)
        again = sales.run("jan.csv", CSV, client=self.http)
        self.assertEqual(again["rows_new"], 0)
        self.assertEqual(len(self.fake.gold), 3)
        self.assertEqual(len(self.fake.silver), 6)
        self.assertEqual(len(self.fake.tables["bronze_sales"]), 8)

    def test_missing_columns_fails_run_but_keeps_file_and_bronze(self):
        with self.assertRaises(sales.PipelineError):
            sales.run("bad.csv", b"foo,bar\n1,2\n", client=self.http)
        [run] = self.fake.runs.values()
        self.assertEqual(run["status"], "failed")
        self.assertIn("Required columns", run["error"])
        self.assertEqual(self.fake.objects[f"raw-files/{run['file_path']}"], b"foo,bar\n1,2\n")
        self.assertEqual(self.fake.tables["bronze_sales"][0]["extra"], {"foo": "1", "bar": "2"})
        self.assertEqual(self.fake.gold, [])

    def test_rerun_rebuilds_silver_and_gold_from_bronze(self):
        first = sales.run("jan.csv", CSV, client=self.http)
        self.fake.gold.clear()
        rerun = sales.reprocess(first["run_id"], client=self.http)
        self.assertEqual((rerun["rows_ok"], rerun["rows_new"]), (3, 3))
        self.assertEqual(len(self.fake.silver), 3)  # replaced, not doubled
        self.assertEqual(len(self.fake.tables["silver_rejected_rows"]), 1)
        with self.assertRaises(sales.PipelineError):
            sales.reprocess("00000000-0000-0000-0000-000000000000", client=self.http)

    def test_rejection_reasons(self):
        raw = sales.read_raw(
            (
                "Tanggal & Waktu,ID Struk,Nama Produk,Kategori,Jumlah Produk,Harga Produk\n"
                "01/01/2025 10.00,A,Kopi,Minuman,1,10000\n"
                "01/01/2025 10.00,,Kopi,Minuman,1,10000\n"
                "01/01/2025 10.00,B,Kopi,Minuman,-2,10000\n"
                "01/01/2025 10.00,C,Kopi,Minuman,abc,10000\n"
                "01/01/2025 10.00,D,Kopi,Minuman,1,gratis\n"
            ).encode()
        )
        raw["row_no"] = range(1, len(raw) + 1)
        reasons = [r["reason"] for r in sales.reject_rows(raw, sales.clean_frame(raw), "run")]
        self.assertEqual(
            reasons,
            ["ID Struk is empty", "Jumlah Produk is negative", "Jumlah Produk is not a number", "Harga Produk is invalid"],
        )
    def test_load_gold_restores_dashboard_columns(self):
        sales.run("jan.csv", CSV, client=self.http)
        frame = sales.load_gold(client=self.http)
        self.assertEqual(len(frame), 3)
        self.assertEqual(frame["Total_harga"].sum(), 20000 + 5000 + 60000)
        self.assertEqual(set(frame["Metode Pembayaran"]), {"Cash", "QRIS"})
        names = {c["name"] for c in build_schema(frame)["columns"]}
        self.assertTrue({"Tanggal & Waktu", "Jam", "Nama Pelanggan"} <= names)

    def test_api_upload_serves_gold_to_genbi(self):
        @contextmanager
        def use(_client):
            yield self.http

        backend_app._gold = None
        self.addCleanup(setattr, backend_app, "_gold", None)
        with mock.patch.object(db, "_use", use):
            client = TestClient(backend_app.app)
            response = client.post(
                "/api/upload", files={"file": ("jan.csv", io.BytesIO(CSV), "text/csv")}
            )
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertEqual((body["dataset_id"], body["storage"]), ("gold", "supabase"))
            self.assertEqual(body["run"]["rows_new"], 3)
            schema = client.get("/api/schema").json()["schema"]  # no dataset_id -> gold
            self.assertEqual(schema["row_count"], 3)


if __name__ == "__main__":
    unittest.main()
