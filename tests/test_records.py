"""DB specialist: query validation and lookup."""
import json
import os
import unittest
from unittest import mock

from backend import db, records
from backend.chat import tools


class BuildQueryTests(unittest.TestCase):
    def test_text_range_order_and_limit(self):
        table, params = records.build_query(
            {
                "table": "transaksi",
                "where": {
                    "nama_pelanggan": "an*i%",
                    "tanggal_waktu": {"gte": "2026-03-01", "lte": "2026-03-31"},
                    "total_harga": 50000,
                },
                "order": "total_harga.asc",
                "limit": 999,
            }
        )
        self.assertEqual(table, "transaksi")
        self.assertEqual(params["nama_pelanggan"], "ilike.*ani*")  # wildcards stripped
        self.assertEqual(params["tanggal_waktu"], ["gte.2026-03-01", "lte.2026-03-31T23:59:59"])
        self.assertEqual((params["total_harga"], params["order"], params["limit"]), ("eq.50000", "total_harga.asc", 50))
        self.assertNotIn("kontak", params["select"])

    def test_defaults(self):
        _, params = records.build_query({"table": "produk"})
        self.assertEqual((params["order"], params["limit"]), ("nama_produk.asc", 20))

    def test_rejects_anything_outside_the_whitelist(self):
        bad = [
            {"table": "silver_sales"},
            {"table": "pelanggan", "where": {"kontak": "08"}},
            {"table": "item", "where": {"nama_produk": {"gte": "a"}}},
            {"table": "item", "where": 1},
            {"table": "item", "where": {"total_harga": {"gt": 1}}},
            {"table": "item", "where": {"total_harga": [1]}},
            {"table": "item", "order": "id; drop table x.asc"},
            {"table": "item", "order": "total_harga.sideways"},
            {"table": "item", "limit": "banyak"},
        ]
        for plan in bad:
            with self.assertRaises(ValueError, msg=plan):
                records.build_query(plan)


class LookupTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"SUPABASE_URL": "http://sb.test", "SUPABASE_SERVICE_KEY": "k"})
        patcher.start()
        self.addCleanup(patcher.stop)
        llm = json.dumps({"table": "item", "where": {"id_struk": "INV-1"}})
        for target in (
            mock.patch.object(records, "_chat", return_value=llm),
            mock.patch.object(records, "resolve", lambda request: ("gemini", "m")),
        ):
            target.start()
            self.addCleanup(target.stop)

    def test_lookup_reads_only_the_chosen_table(self):
        rows = [{"id_struk": "INV-1", "nama_produk": "Kopi", "total_harga": 25000, "kategori": None}]
        with mock.patch.object(records, "select", return_value=rows) as select:
            found = records.lookup("isi struk INV-1", {})
        self.assertEqual(select.call_args.args[1], "fact_item_transaksi")
        self.assertEqual(select.call_args.args[2]["id_struk"], "ilike.*INV-1*")
        self.assertIn("- id_struk=INV-1, nama_produk=Kopi, total_harga=25000", found["answer"])
        self.assertNotIn("kategori", found["answer"])  # NULLs are left out

    def test_empty_result_and_missing_database(self):
        with mock.patch.object(records, "select", return_value=[]):
            self.assertIn("No matching records", records.lookup("x", {})["answer"])
        with mock.patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_SERVICE_KEY": ""}):
            with self.assertRaises(db.DatabaseError):
                records.lookup("x", {})

    def test_db_rag_tool_returns_text_and_keeps_rows_as_artifact(self):
        found = {"table": "item", "rows": [{"a": 1}], "answer": "1 record"}
        call = {"name": "db_rag", "args": {"query": "t"}, "id": "1", "type": "tool_call"}
        with mock.patch.object(records, "lookup", return_value=found):
            message = tools.db_rag.invoke(call, {"configurable": {"dataset_id": "gold"}})
        self.assertEqual((message.content, message.artifact["table"], message.artifact["rows"]), ("1 record", "item", [{"a": 1}]))

    def test_db_rag_tool_reports_errors_as_text(self):
        call = {"name": "db_rag", "args": {"query": "t"}, "id": "1", "type": "tool_call"}
        with mock.patch.object(records, "lookup", side_effect=db.DatabaseError("down")):
            message = tools.db_rag.invoke(call, {})
        self.assertEqual((message.content, message.artifact), ("Error: down", None))


if __name__ == "__main__":
    unittest.main()
