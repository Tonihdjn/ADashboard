> Catatan: pipeline penjualan sudah diubah. Bronze sekarang tabel staging (ronze_sales), file asli diarsipkan di bucket `raw-files`, dan gold berisi tabel dim, fact, dan agregat. Lihat README bagian Database dan `supabase/medallion.sql`. Isi dokumen di bawah menggambarkan rancangan awal.

# Rencana Ingestion Pipeline (Bronze → Silver → Gold)

Asumsi: **gold disimpan di Supabase Postgres** dan **upload CSV di-append dengan dedup**.
Kalau memilih OpenSearch atau replace, bagian gold perlu diubah.

| Layer | CSV penjualan | PDF SOP |
|---|---|---|
| Bronze (file mentah) | Supabase Storage `bronze/sales/` | Supabase Storage `bronze/sop/` |
| Silver (bersih, tervalidasi) | `silver_sales` | `sop_documents` + `silver_sop_pages` |
| Gold (siap pakai) | `gold_sales` | `sop_chunks` (pgvector) |
| Pemakai | Dashboard, Gen BI | Chatbot RAG |

---

## 0. Dasar bersama

1. **Bucket Storage `bronze`** (privat), folder `sales/` dan `sop/`. Menggantikan bucket `sop` yang dibuat sebelumnya.
2. **Tabel `ingest_runs`**: `id`, `pipeline` (`sales` | `sop`), `source_file`, `bronze_path`,
   `status` (`running` | `success` | `failed`), `rows_in`, `rows_ok`, `rows_rejected`, `error`,
   `started_at`, `finished_at`. Semua tabel baru memakai RLS tanpa policy (hanya service key backend).
3. **`backend/storage.py`**: upload, download, list, delete ke Supabase Storage (pindahan `_storage` dari `rag.py`).
4. **Folder `pipelines/`**: `sales.py` dan `sop.py`, masing-masing punya `bronze()`, `silver()`, `gold()`, `run()`.
   Endpoint upload dan CLI sama-sama memanggil `run()`.

---

## 1. Pipeline CSV penjualan (selesai)

### Bronze
- Simpan CSV apa adanya ke `bronze/sales/<run_id>_<nama>.csv`.
- Catat di `ingest_runs` dengan status `running`.
- Tidak ada parsing. Kalau tahap berikutnya gagal, file asli tetap ada dan bisa diproses ulang.

### Silver (`silver_sales`)
- Baca CSV, cek `REQUIRED_COLUMNS`. Kolom kurang: run `failed`, bronze tetap disimpan.
- Jalankan `clean_data` dari `prepro.py` (tipe angka dan tanggal, kolom `Total_harga` dan `Jam`).
- Baris dengan tanggal kosong atau harga/jumlah tidak valid dihitung sebagai `rows_rejected`.
- Kolom: `tanggal_waktu timestamptz`, `id_struk text`, `nama_produk text`, `kategori text`,
  `jumlah_produk numeric`, `harga_produk numeric`, `total_harga numeric`, `jam int`, `run_id`.

### Gold (`gold_sales`)
- Upsert dari silver dengan kunci unik (`id_struk`, `nama_produk`, `tanggal_waktu`).
  Baris yang sama di upload berikutnya dilewati.
- Status run menjadi `success` beserta jumlah baris.

### Pemakai
- Gen BI dan dashboard membaca `gold_sales` lewat `db.load_gold_sales()` (PostgREST, paginasi),
  di-cache di memori, cache dibuang setiap ada run sukses.
- `dataset_id` di `/api/genbi/*`, `/api/schema`, dan halaman web jadi opsional; default gold.
- Tanpa Supabase: data tetap di memori seperti sekarang, supaya development lokal jalan.

### File yang diubah
- `backend/app.py` (`/api/upload` memanggil pipeline, `get_dataset`)
- `backend/db.py`, `supabase/schema.sql`
- `web/app/upload`, `web/app/page.tsx`, `web/app/genbi`, `web/app/reports`, `web/app/customers`, `web/lib/api.ts`
- Tabel lama `datasets` dan `dataset_rows` tidak dipakai lagi; datanya tidak dihapus.

### CLI
- `python -m pipelines.sales <file.csv>`
- `python -m pipelines.sales --rerun <run_id>` (proses ulang dari bronze)

### Tes
- CSV valid sampai ke gold.
- Upload yang sama dua kali tidak menggandakan baris.
- Kolom kurang: run `failed`, bronze tetap ada.
- Gen BI membaca gold.

---

## 2. Pipeline PDF SOP (selesai)

### Bronze
- Simpan PDF asli ke `bronze/sop/<doc_id>.pdf`; `doc_id` = sha1 isi file, jadi file yang sama tidak masuk dua kali.
- Validasi tetap: maksimal 10 MB dan header `%PDF`. Catat di `ingest_runs`.

### Silver (`sop_documents` + `silver_sop_pages`)
- Ekstrak teks per halaman (pypdf), simpan `doc_id`, `page`, `text`.
- PDF hasil scan tanpa teks: run `failed` dengan pesan yang jelas.

### Gold (`sop_chunks`, sudah ada)
- Pecah dengan `chunk_text`, embed Gemini (`RETRIEVAL_DOCUMENT`, 768 dim), simpan beserta vektor.
- Gagal di tengah jalan: potongan yang sudah masuk dihapus (perilaku sekarang).

### Pemakai
- Chatbot RAG memakai `match_sop_chunks`, tanpa perubahan.
- Fallback TF-IDF dibangun dari `silver_sop_pages`, bukan dari folder lokal.
  `data/sop` / `SOP_DIR` hanya dipakai sebagai sumber ingest awal lewat CLI.
- `/api/sop/{id}/file` mengunduh dari bronze; `/api/sop/{id}/text` membaca dari silver.
- Hapus dokumen membersihkan bronze, silver, dan gold.

### File yang diubah
- `backend/rag.py` (penyimpanan dipisah ke pipeline; pencarian tetap)
- `backend/app.py` (endpoint SOP, termasuk menangani `RagError` di `sop_delete`)
- `etl/ingest_sop.py` diganti `python -m pipelines.sop [file/folder ...]`
- `supabase/schema.sql`

### Tes
- PDF valid sampai ke gold.
- Upload ulang PDF yang sama dilewati.
- PDF hasil scan: run `failed`.
- Embedding gagal: silver tetap ada dan fallback TF-IDF jalan.
- Hapus dokumen membersihkan ketiga layer.

---

## Urutan kerja

1. Dasar bersama + migrasi `schema.sql`.
2. Pipeline 1 + tes, lalu web disesuaikan.
3. Pipeline 2 + tes.
4. README: setup dan cara menjalankan ulang pipeline.

## Di luar cakupan (kecuali diminta)

- Tabel agregat gold terpisah (harian, per produk, per kategori). Gen BI menghitungnya saat query.
- Scheduler/orchestrator (Airflow, dsb.). Pipeline jalan saat upload dan bisa diulang lewat CLI.

## Perlu dikonfirmasi

- **Kunci dedup** (`id_struk`, `nama_produk`, `tanggal_waktu`): kalau satu struk bisa punya produk
  yang sama di dua baris berbeda, baris kedua ikut terbuang.
- **Skala gold di pandas**: diperkirakan cukup sampai ratusan ribu baris, belum diukur.
