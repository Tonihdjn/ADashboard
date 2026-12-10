# Panduan Deployment: Railway (backend) + Vercel (frontend)

Arsitektur: browser → Vercel (Next.js) → rewrite `/api/*` → Railway (FastAPI) → Supabase / LLM.
Browser hanya berbicara dengan domain Vercel, jadi CORS tidak perlu diatur.

## 0. Prasyarat

- Kode sudah di-push ke GitHub (`Tonihdjn/ADashboard`, branch `main`).
- Akun Railway, Vercel, Supabase.
- Schema database sudah dijalankan di Supabase SQL Editor, berurutan: `supabase/schema.sql`, `supabase/medallion.sql`, `supabase/artifacts.sql` (link yang dibagikan), lalu `supabase/chat_artifacts.sql` (kartu halaman Artifacts).
- Percakapan lama yang sudah ada disalin ke tabel artifact dengan `python -m backend.chat.artifact_log` (aman diulang).
- Kunci LLM: Groq/OpenAI-compatible dan/atau Gemini.

## 1. Siapkan Supabase

1. Buka project Supabase → **Connect** → **Session pooler**. Salin connection string.
   - Jangan pakai host langsung `db.<ref>.supabase.co`. Host itu hanya IPv6 dan Railway kemungkinan besar tidak bisa menjangkaunya.
   - URL-encode karakter khusus di password (mis. `@` menjadi `%40`).
   - Nilai ini menjadi `CHAT_DB_URL`.
2. Dari **Project Settings → API**, ambil `SUPABASE_URL` dan service key (`SUPABASE_SERVICE_KEY`). Key ini rahasia, jangan dipakai di frontend.

## 2. Buat secret produksi

Jangan pakai ulang nilai dari `.env` lokal.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"   # untuk AUTH_SECRET
python -c "import secrets; print(secrets.token_urlsafe(16))"   # untuk DEMO_PASSWORD
```

## 3. Deploy backend di Railway

1. **New Project → Deploy from GitHub repo** → pilih `ADashboard`.
2. Root directory: `/` (root repo). Railway membaca `railway.json` dan membangun `Dockerfile`.
3. Healthcheck sudah diatur ke `/api/health` (timeout 60 detik).
4. Isi **Variables**:

| Kelompok | Variabel |
|---|---|
| LLM | `GENBI_PROVIDER=openai`, `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_API_KEY_2`, `GENBI_OPENAI_MODEL`, `GENBI_FALLBACKS`, `GEMINI_API_KEY`, `GENBI_GEMINI_MODEL` |
| Data | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `CHAT_DB_URL` (pooler) |
| Login | `DEMO_USERNAME`, `DEMO_NAME`, `DEMO_PASSWORD`, `AUTH_SECRET` |
| Tracing (opsional) | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` |

   - Opsional: `ARTIFACT_TTL_DAYS` (masa berlaku link publish, default 7 hari).
   - `PORT` diisi otomatis oleh Railway. Jangan diatur manual.
   - `CORS_ORIGINS` tidak perlu diisi selama frontend memakai proxy Vercel.
5. **Volume**: tidak perlu. Artifact tersimpan di Supabase, bukan di disk.
6. **Replica**: biarkan satu.
7. **Settings → Networking → Generate Domain**. Catat domain publiknya, mis. `https://adashboard-production.up.railway.app`.
8. Verifikasi:

```powershell
curl.exe https://<domain-railway>/api/health
```

Harus mengembalikan HTTP 200.

## 4. Deploy frontend di Vercel

1. **Add New → Project** → import repo `ADashboard`.
2. **Root Directory**: `web`. Framework: Next.js (terdeteksi otomatis).
3. **Environment Variables**:
   - `API_PROXY_TARGET=https://<domain-publik-railway>` (tanpa slash di akhir).
   - Pakai domain publik. Vercel tidak bisa menjangkau `*.railway.internal`.
4. **Deploy**.
5. Rewrite dibaca saat build. Setiap kali `API_PROXY_TARGET` berubah, lakukan **Redeploy**.
6. `web/Dockerfile` dan `web/railway.json` tidak dipakai kalau frontend di Vercel.

## 5. Verifikasi end-to-end

1. Buka `https://<domain-vercel>/login`, masuk dengan `DEMO_USERNAME` dan `DEMO_PASSWORD` produksi.
2. Buka `/chat`, tanya "Berapa total omset?". Harus muncul event progres lalu jawaban.
3. Cek halaman Artifacts, Reports, SOP, Customers.

## 6. Catatan batas waktu stream

Chat memakai streaming SSE. Backend langsung mengirim `: open`, lalu `: keep-alive` tiap 15 detik, supaya proxy Vercel (batas byte pertama ±2 menit) dan Railway (putus setelah 60 detik tanpa data) tidak memutus request yang lambat.

## 7. Troubleshooting

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| Build Railway gagal | Image Docker belum pernah dibangun lokal | Baca build log, perbaiki dependensi di `requirements-api.txt` |
| Healthcheck Railway gagal | App gagal start (variabel hilang) atau DB tidak terjangkau | Cek deploy log, pastikan `CHAT_DB_URL` memakai pooler |
| Koneksi DB timeout / network unreachable | Memakai host langsung Supabase (IPv6) | Ganti ke Session pooler |
| Frontend 404/500 di `/api/*` | `API_PROXY_TARGET` salah atau belum redeploy | Perbaiki nilai, lalu Redeploy |
| Login 401 | `DEMO_PASSWORD` / `AUTH_SECRET` tidak sama dengan yang dipakai | Cek variabel di Railway |
| Link publish atau halaman Artifacts error 503 | Tabel belum dibuat di Supabase | Jalankan `supabase/artifacts.sql` dan `supabase/chat_artifacts.sql` |
| Jawaban lambat | Kuota Groq habis, jatuh ke fallback Gemma | Tambah `OPENAI_API_KEY_2` atau naikkan kuota |
| Kartu Artifacts kosong untuk percakapan lama | Belum disalin ke tabel | Jalankan `python -m backend.chat.artifact_log` |

## 8. Checklist sebelum go-live

- [x] Kode terbaru sudah di `origin/main`
- [x] `CHAT_DB_URL` memakai Session pooler
- [ ] `DEMO_PASSWORD` dan `AUTH_SECRET` baru, bukan dari `.env` lokal
- [ ] Tabel `published_artifacts` dan `chat_artifacts` sudah dibuat di Supabase
- [ ] `/api/health` di Railway mengembalikan 200
- [ ] `API_PROXY_TARGET` mengarah ke domain publik Railway, dan Vercel sudah di-redeploy
- [ ] Login dan chat berhasil dari domain Vercel
