# Adashboard by Group 15

This is a dashboard web application designed to analyze sales data and perform customer segmentation using machine learning models. It is built using Python and Streamlit, with integration of the Darts library for time series forecasting and clustering models for customer segmentation.

## Project Structure

- **main.py**: The entry point for the Streamlit application. It handles the page configuration, data loading, and user interactions. It also visualizes the data using various charts and graphs.
  
- **prepro.py**: Contains functions for data preprocessing, including cleaning data, fixing column names, and preparing various aggregations for the dashboard (sales, customer data, etc.).

- **genbi/**: Natural-language Gen BI layer. The LLM turns a question into a validated dashboard spec, which is executed against pandas or OpenSearch and rendered as Plotly panels.

- **backend/app.py**: FastAPI wrapper around the Gen BI engine (`/api/upload`, `/api/schema`, `/api/genbi/generate`, `/api/genbi/run`). Used by the Node.js UI; the Streamlit app keeps calling `genbi/` directly.

- **web/**: Next.js + Tailwind UI (light gray canvas, rounded white cards, orange accent, pill navigation) for the dashboard, Gen BI, upload, reports, and customers pages.

- **etl/ingest_opensearch.py**: Loads a cleaned sales CSV into OpenSearch for the OpenSearch backend.

- **docker-compose.yml**: Local OpenSearch + OpenSearch Dashboards stack.

- **requirements.txt** and **.env.example**: Python dependencies and environment configuration.

- **forecasting_model20.pth**: A saved forecasting model used for predicting future sales data (7 days ahead).

- **scaler.save**: A saved scaler used to scale the data before making predictions with the forecasting model.

- **Segmentasi_pembeli1.pkl** and **Segmentasi_pembeli22.pkl**: Saved customer segmentation models used for clustering customers based on their spending patterns.

## Installation

1. Clone this repository:

    ```bash
    git clone <repository-url>
    ```

2. Install the required dependencies:

    ```bash
    pip install -r requirements.txt
    ```

## How to Use

1. Run the Streamlit app:

    ```bash
    streamlit run main.py
    ```

2. On the homepage, upload a CSV file with the following columns:

    - Tanggal & Waktu
    - ID Struk
    - Tipe Penjualan
    - Nama Pelanggan
    - Nama Produk
    - Kategori
    - Jumlah Produk
    - Harga Produk
    - Metode Pembayaran

3. After the file is uploaded, the data will be cleaned and standardized. Then, you will be able to view various sales and customer data visualizations. The **Gen BI** page lets you ask for a dashboard in natural language.

## Features

- **Sales Analysis**: View average daily sales, total products sold, and other key metrics.
- **Product Insights**: See the most sold products and analyze sales over time.
- **Customer Segmentation**: Segment customers based on spending habits using KMeans and DBSCAN clustering models.
- **Time Series Forecasting**: Forecast future sales using a pre-trained N-BEATS model.
- **Gen BI (LLM)**: Ask for a dashboard in Indonesian or English and get a multi-panel dashboard generated automatically.
- **OpenSearch Backend**: Optionally store and aggregate the data in OpenSearch instead of pandas.

## Gen BI (LLM-powered dashboard)

The **Gen BI** page turns a natural-language question into a multi-panel dashboard:

```
question -> Gemini planner (or Ollama) -> JSON dashboard spec -> validator -> backend -> Plotly
```

- **Planner** (`genbi/llm.py`): calls **Gemini** by default (`google-genai`), with Ollama as an optional local provider. Responses use JSON mode and a strict prompt.
- **Validator** (`genbi/spec.py`): only allows real columns, supported chart types, aggregations, and simple filters. No code, SQL, PPL, or expressions are ever executed.
- **Backends** (`genbi/engine.py`): pandas for the uploaded CSV, or OpenSearch query DSL when **OpenSearch** is selected.
- **Renderer** (`genbi/charts.py`): line, area, bar, pie, scatter, metric, table, and heatmap panels.
- **Fallback** (`genbi/fallback.py`): if the LLM is unavailable or returns invalid JSON twice, a deterministic keyword planner builds the dashboard so the page still works.

### Setup Gemini (default)

Get an API key from https://aistudio.google.com/apikey, then copy `.env.example` to `.env`:

```bash
GENBI_PROVIDER=gemini
GEMINI_API_KEY=your-api-key
GENBI_GEMINI_MODEL=gemini-2.5-flash
```

`GOOGLE_API_KEY` is also accepted. The model can be changed in `.env` or in the Gen BI sidebar (for example `gemini-2.5-pro`).

### Ollama (optional, local)

If you prefer a fully local planner, switch the provider to **Ollama** in the sidebar:

```bash
ollama pull granite3-dense:2b
ollama serve
```

Better JSON quality:

```bash
ollama pull qwen2.5:7b
```

Then set `GENBI_PROVIDER=ollama` and `GENBI_OLLAMA_MODEL=qwen2.5:7b` in `.env`, or change it in the sidebar.

### Configuration

Copy `.env.example` to `.env`:

```bash
GENBI_PROVIDER=gemini
GEMINI_API_KEY=your-api-key
GENBI_GEMINI_MODEL=gemini-2.5-flash

OLLAMA_HOST=http://localhost:11434
GENBI_OLLAMA_MODEL=granite3-dense:2b

OPENSEARCH_HOST=http://localhost:9200
OPENSEARCH_INDEX=sales-transactions
```

### OpenSearch mode (optional)

Start OpenSearch + Dashboards:

```bash
docker compose up -d
```

Ingest a CSV:

```bash
python etl/ingest_opensearch.py data.csv --index sales-transactions --recreate
```

Then choose **OpenSearch** in the Gen BI sidebar. OpenSearch Dashboards is available at http://localhost:5601 for ad-hoc exploration; the Gen BI page remains the natural-language layer.

## Node.js UI (Next.js)

The web UI runs on Node.js and talks to a small FastAPI service that reuses the same Python Gen BI engine, so validation and query building are identical to the Streamlit app.

```
web (Next.js :3000) --/api/*--> backend FastAPI (:8000) --> genbi/ --> pandas or OpenSearch
```

### Run both services

Terminal 1 â€” Python API (from the repository root, with the Python env that has the requirements installed):

```bash
uvicorn backend.app:app --reload --port 8000
```

Terminal 2 â€” Next.js UI:

```bash
cd web
npm install
npm run dev
```

Open http://localhost:3000. `/api/*` is proxied to `http://localhost:8000`; override with `API_PROXY_TARGET` in `web/.env.local` (see `web/.env.example`).

### Pages

- **Overview** (`/`): the reference design with demo data. Switch to **Data saya** to render a real Gen BI overview from the uploaded dataset.
- **Gen BI** (`/genbi`): natural-language prompt, provider/model switch, KPI + chart grid, and an editable JSON spec viewer.
- **Upload** (`/upload`): CSV upload with schema detection and preview. The dataset is cached in the API process and its id is stored in the browser.
- **Reports** (`/reports`) and **Customers** (`/customers`): static report/customer views using the same design system.

### API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Provider, model, and whether `GEMINI_API_KEY` is set |
| POST | `/api/upload` | CSV upload â†’ cleaned dataset, schema, preview |
| GET | `/api/schema` | Schema for a dataset id or an OpenSearch index |
| POST | `/api/genbi/generate` | Question â†’ validated spec â†’ panel results |
| POST | `/api/genbi/run` | Re-run an edited spec |
| POST | `/api/chat` | Chatbot turn in one of three modes (`?stream=1` for progress events) |
| POST | `/api/chat/{session_id}/resume` | Approve, revise or reject a waiting multitask plan |
| POST | `/api/suggest-mode` | LLM suggestion of the best mode for a question |
| POST / GET / DELETE | `/api/artifacts`, `/api/artifacts/{id}` | Publish, open and remove a share link |

### Build

```bash
cd web
npm run build
npm run start
```

If the backend is not running, the Gen BI page falls back to a demo dashboard and says so; the design still renders.

### Deployment

Two services, because the engine is Python and the UI is Node.js:

| Service | Platform | What to run |
| --- | --- | --- |
| `web/` | Vercel (free tier works) | Framework: Next.js, root directory `web` |
| `backend/` | Render / Railway / Fly.io, or a VPS | `uvicorn backend.app:app --host 0.0.0.0 --port $PORT` |

**Backend (Render/Railway example):**

- Build: `pip install -r requirements-api.txt` (slim set; no Streamlit/Torch)
- Start: `uvicorn backend.app:app --host 0.0.0.0 --port $PORT`
- Environment variables: `GEMINI_API_KEY`, `GENBI_PROVIDER=gemini`, `GENBI_GEMINI_MODEL=gemini-2.5-flash`
- Only if the browser calls the API directly: `CORS_ORIGINS=https://your-app.vercel.app`

**Frontend (Vercel):**

- Root directory: `web`, framework preset Next.js
- Environment variable: `API_PROXY_TARGET=https://your-backend.onrender.com`
- Redeploy after changing it (the rewrite is compiled at build time)

The browser only talks to the Next.js origin. The Gemini key lives in the backend environment; it is never sent to the client and must not be a `NEXT_PUBLIC_*` variable. For a single-VPS setup, run both processes behind nginx/Caddy, keep `.env` on the server, and proxy `/api/` to the FastAPI port.

Note: the API keeps uploaded datasets in memory, so a free-tier backend that sleeps loses them; re-upload after a cold start. OpenSearch is optional and can stay local/self-hosted; without it the pandas backend is used.

### Example prompts

- "Buat dashboard penjualan: tren omset harian, top 5 produk, dan share omset per kategori"
- "Tampilkan KPI total omset, jumlah transaksi, dan rata-rata belanja per struk"
- "Analisis jam sibuk: rata-rata jumlah produk per jam dan tren transaksi harian"
- "Segmentasi pelanggan per cluster"

### Guardrails

- The LLM output is treated as **data**, never code.
- Every column is checked against the real schema.
- Chart types, aggregations, filter operators, limits, and time grains are allow-listed.
- OpenSearch queries are built by the app from the validated spec; the model cannot inject DSL/PPL.
- The generated spec is shown in the UI and can be edited, downloaded, or rejected.

### Limitations

- DBSCAN/KMeans and N-BEATS forecasting still run in Python; OpenSearch does not provide those algorithms.
- The Gemini planner needs `GEMINI_API_KEY` and an internet connection (or use Ollama locally). Without a working planner, the rule-based fallback is used.
- Gemini free-tier quotas and rate limits apply; large dashboards may need a retry or a paid key.
- The OpenSearch backend expects the cleaned schema produced by `etl/ingest_opensearch.py`.

## Tests

```bash
python -m unittest discover -s tests -t . -v
```

Tests for the pandas/OpenSearch backends are skipped automatically when pandas is not installed.

## Notes

- The app uses the `darts` library for time series forecasting and scaling.
- Models for customer segmentation and forecasting are pre-trained and saved as `.pkl` and `.pth` files.
- The Gen BI planner uses Gemini (`gemini-2.5-flash` by default); the existing chatbot still uses Ollama and is independent from it.



## Database (Supabase)

1. Jalankan `supabase/schema.sql`, lalu `supabase/medallion.sql`, di Supabase SQL Editor (keduanya aman dijalankan ulang). Tabel `silver_sales` dan `gold_sales` versi lama tidak dihapus, tapi diganti nama menjadi `legacy_silver_sales` dan `legacy_gold_sales`.
2. Isi `SUPABASE_URL` dan `SUPABASE_SERVICE_KEY` (service role, hanya server) di `.env`.
3. Upload `data/dummy_penjualan.csv` (buat ulang dengan `python etl/generate_dummy_data.py`) lewat halaman Upload. Tanpa variabel Supabase, data disimpan di memori saja.

### Jenis file yang bisa diupload

Halaman Upload punya dropdown "Jenis file". Default-nya otomatis: jenis dikenali dari nama kolom, dan kalau tidak jelas kamu memilih sendiri.

| Jenis | Kolom wajib | Opsional | Gold |
|---|---|---|---|
| Transaksi penjualan | Tanggal & Waktu, ID Struk, Nama Produk, Kategori, Jumlah Produk, Harga Produk | Tipe Penjualan, Nama Pelanggan, Metode Pembayaran | `fact_transaksi`, `fact_item_transaksi`, agregat |
| Master produk | Nama Produk, Kategori, Harga List | HPP | `dim_produk` |
| Master pelanggan | Nama Pelanggan | Kontak, Kota, Tanggal Daftar | `dim_pelanggan` |
| Target penjualan | Periode (`2026-03` atau tanggal apa saja di bulan itu), Target Omset | Kategori, Nama Produk (kosong semua = target total) | `fact_target`, view `gold_target_vs_aktual` |

Upload ulang master memperbarui data yang sama (baris terakhir menang, kategori dan harga list dari master menggantikan hasil tebakan dari transaksi). Master dan target butuh Supabase. Contoh file: `python etl/generate_dummy_data.py --master` menulis `data/dummy_produk.csv`, `dummy_pelanggan.csv`, dan `dummy_target.csv`. Baris yang gagal validasi masuk ke `silver_rejected_rows`; tiap feed punya tabel `bronze_<jenis>` dan `silver_<jenis>`.

```bash
python -m pipelines.feeds data/dummy_produk.csv            # jenis dikenali otomatis
python -m pipelines.feeds data/dummy_target.csv --jenis target
python -m pipelines.feeds --rerun <run_id>                 # untuk jenis apa pun
```

### Specialist DB

`backend/records.py` mencari record tertentu (isi satu struk, data produk, profil pelanggan, target) di tabel gold, read-only. LLM hanya memilih satu dari lima tabel (`transaksi`, `item`, `produk`, `pelanggan`, `target`) dan filternya dari daftar putih; tidak ada SQL bebas, hasil maksimal 50 baris, dan `kontak` pelanggan tidak pernah dikembalikan. Agregasi tetap tugas Gen BI. Specialist ini tersedia sebagai `db` di mode Planning & Execution dan Reasoning & Action.

### Pipeline ingestion CSV penjualan (bronze, silver, gold)

Upload di halaman Upload (atau CLI) menjalankan `pipelines/sales.py`. File asli diarsipkan di Supabase Storage `raw-files/sales/<run_id>_<nama>.csv`. Arsip ini bukan layer, hanya salinan file.

- **Bronze:** `bronze_sales`, tabel staging. Semua kolom bertipe teks dan dimuat apa adanya (termasuk baris yang rusak), ditambah `run_id`, `row_no`, `source_file`, `loaded_at`. Kolom CSV di luar sembilan kolom standar masuk ke `extra`.
- **Silver:** `silver_sales`, baris bertipe benar hasil `clean_data` dari semua run. Baris yang ditolak (ID struk atau nama produk kosong, jumlah atau harga tidak valid, tanggal tidak valid) masuk ke `silver_rejected_rows` beserta alasannya.
- **Gold:** fungsi SQL `refresh_gold_sales` membangun `dim_produk`, `dim_pelanggan` (`id_pelanggan` = md5 nama), `fact_transaksi` (satu baris per struk), `fact_item_transaksi` (dedup per `id_struk`, `nama_produk`, `tanggal_waktu`), serta `gold_penjualan_harian`, `gold_penjualan_per_jam`, `gold_ringkasan_produk`, dan `gold_ringkasan_kategori`. View `gold_sales` menjaga bentuk datar lama; dashboard dan Gen BI membaca dari sini (`dataset_id` kosong atau `gold`).
- Tiap run tercatat di `ingest_runs` (status, `rows_in`, `rows_ok`, `rows_rejected`, `rows_new`, `file_path`, error).

```bash
python -m pipelines.sales data/dummy_penjualan.csv
python -m pipelines.sales --rerun <run_id>   # bangun ulang silver dan gold dari bronze
```
## Artifact (link read-only)

Tombol Publish di Chatbot membuat link `/a/<id>`. Ada dua jenis untuk dashboard:

- **Live (default):** yang disimpan hanya spec dashboard (`data/artifacts/<id>.json`), tanpa hasil. Setiap link dibuka, backend memvalidasi spec lagi, menjalankannya pada data terbaru, dan memakai cache `LIVE_TTL_SECONDS` (60 detik). Cache data gold di backend kedaluwarsa tiap `GOLD_TTL_SECONDS` (60 detik), jadi data baru dari pipeline muncul tanpa restart. Link hanya bisa menjalankan spec miliknya sendiri, tidak query bebas.
- **Snapshot:** angka dibekukan seperti saat dipublish. Jawaban SOP selalu snapshot.

Untuk dashboard live, filter tanggal sebaiknya relatif: `{"field": "Tanggal & Waktu", "relative": "this_month"}`. Nilainya `today`, `yesterday`, `last_7_days`, `last_30_days`, `this_week`, `this_month`, `last_month`, `this_year`, dan dihitung ulang tiap dijalankan. LLM diarahkan memakainya untuk "bulan ini", "7 hari terakhir", dan sejenisnya; tanggal tetap dipakai hanya kalau kamu menyebut tanggal atau bulan tertentu.

Siapa pun yang punya link live bisa melihat data bisnis terkini. Cabut dengan tombol "Hapus link".
## Chatbot SOP (RAG)

Halaman **Chatbot** memanggil `POST /api/chat`: pertanyaan tentang SOP dijawab dari PDF lewat tool `doc_rag` (vector search atau TF-IDF, lengkap dengan sumber), pertanyaan data lewat tool `gen_bi`. Kelola PDF di halaman **SOP** (upload, review, hapus). Dengan Supabase, PDF melewati pipeline SOP (lihat di bawah). Tanpa Supabase, PDF disimpan di `data/sop` (ubah lewat `SOP_DIR`). Buat 3 PDF contoh: `pip install fpdf2; python etl/generate_sop_pdfs.py`.

### Vector ingestion

Jalankan blok pgvector di `supabase/schema.sql`, isi `SUPABASE_*` dan `GEMINI_API_KEY`. Upload PDF menjalankan `pipelines/sop.py`:

- **File asli:** PDF diarsipkan di Supabase Storage `raw-files/sop/<doc_id>.pdf` (`doc_id` = sha1 isi file, jadi file yang sama hanya disimpan sekali).
- **Silver:** `sop_documents` (metadata) dan `silver_sop_pages` (teks per halaman). Fallback TF-IDF dibangun dari sini. PDF hasil scan tanpa teks ditolak.
- **Gold:** `sop_chunks`, potongan teks dengan embedding `gemini-embedding-001` (768 dim) untuk vector search. Kalau embedding gagal, dokumen tetap bisa dicari lewat TF-IDF; upload ulang file yang sama mencoba gold lagi.
- Hapus dokumen membersihkan ketiga layer. Tiap file baru tercatat di `ingest_runs`.

PDF yang sudah ada di disk: `python -m pipelines.sop` (semua PDF di `data/sop`) atau `python -m pipelines.sop a.pdf folder/`. Tanpa Gemini, pencarian memakai TF-IDF. Ambang kemiripan bisa diatur lewat `VECTOR_MIN_SCORE` (0.5) dan `VECTOR_ROUTE_SCORE` (0.65).

### Chatbot (LangGraph, three modes)

`POST /api/chat` takes `{question, mode, session_id?, dataset_id?, provider?, model?}` and runs one of three modes. All of them use the same three read-only tools (`backend/chat/tools.py`): `gen_bi` (analytics and charts), `doc_rag` (SOP/document search) and `db_rag` (record lookup in the gold tables).

| Mode (`mode`) | UI name | How it works | Round limit |
|---|---|---|---|
| `standard` | Standard | One `create_agent` with the three tools | 12 graph steps |
| `deepdive` | Reasoning & Action | The same agent, told to write one sentence of reasoning before each tool call and to check that the evidence is enough | 35 |
| `multitask` | Planning & Execution | A `StateGraph`: planner, approval (`interrupt`), specialists run in parallel waves (`Send`, `depends_on` respected), synthesizer, verifier (reruns flagged steps, at most 2 times) | 60 |

- **One thread per conversation.** `session_id` is the LangGraph `thread_id`; `messages` is shared, so the user can switch mode in the middle of a conversation. Send the `session_id` of the previous response to continue; omit it to start a new one. The checkpointer is Postgres when `CHAT_DB_URL` is set (Supabase connection string, tables are created automatically), otherwise process memory (lost on restart).
- **Approval.** A multitask plan with more than one step returns `status: "pending_approval"` and a `plan`. Continue it with `POST /api/chat/{session_id}/resume` and `{action: "approve" | "revise" | "reject", notes?}`. The resume works after a restart when the Postgres checkpointer is used. Set `CHAT_APPROVAL_POLICY=always` to require approval for one-step plans too.
- **Response.** `{status, mode, session_id, answer, steps, artifacts, plan?, verdict?, results?}`. `artifacts` holds what the tools returned for the UI (dashboards with panels, SOP sources, records); the model only sees a text summary.
- **Streaming.** Add `?stream=1` to either endpoint for server-sent events: `progress` lines (tool calls, Deep Dive reasoning, plan and step status) and one final `done` event with the response, or an `error` event.
- **Suggestion.** While Standard is selected the UI calls `POST /api/suggest-mode`, an LLM guess at the best mode.
- **Models.** `provider` (`gemini` or `ollama`) and `model` come from each request; one compiled graph is cached per pair. Tool calling needs a model that supports it; very small Ollama models may not.

Limits and policies are in `backend/chat/config.py`; prompts in `backend/chat/prompts.py`. Planner, specialists and verifier use structured output (`backend/chat/schemas.py`); if the planner fails, the plan falls back to one step.
### Docker and Railway

Local: `docker compose up --build backend web` (UI on :3000, API on :8000; add `opensearch` only if you need it). Secrets come from `.env`.

Railway: create two services from this repo.

| Service | Root directory | Variables |
| --- | --- | --- |
| `backend` | `/` (uses `Dockerfile`, health check `/api/health`) | `GEMINI_API_KEY`, `GENBI_PROVIDER`, `OPENAI_*` (Groq), `OPENAI_API_KEY_2` + `GENBI_FALLBACKS` (fallback chain), `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `CHAT_DB_URL` (Session pooler), `CORS_ORIGINS=https://<web-domain>`, `DEMO_USERNAME`, `DEMO_NAME`, `DEMO_PASSWORD`, `AUTH_SECRET`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` (optional tracing) |
| `web` | `/web` | `API_PROXY_TARGET=http://backend.railway.internal:8080`, optional `NEXT_PUBLIC_API_BASE=https://<backend-domain>` |

Notes: set `PORT=8080` on the backend so the private URL is predictable. Both `web` variables are build-time, so redeploy after changing them. Generate a public domain for `web` (and for `backend` if you use `NEXT_PUBLIC_API_BASE`). Keep one replica. Attach a Volume at `/app/data/artifacts` so publish links survive redeploys.
