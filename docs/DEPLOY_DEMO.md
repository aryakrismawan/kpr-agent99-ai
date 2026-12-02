# Deploy Demo Gratis: Frontend di Cloudflare, Backend di Render

Panduan ini menghasilkan demo publik dalam **mode mock**: panggilan disimulasikan, tidak ada
telepon yang benar-benar dihubungi. Biaya: **gratis** (Render free + Cloudflare Workers free).

```
Browser ──► Cloudflare Workers (dashboard statis, ./frontend/out)
   │
   └──────► Render (FastAPI, Docker, SQLite + scheduler in-process)   region: Singapore
```

> **Jangan unggah data lead asli** ke demo ini. Servernya di luar Indonesia, tanpa backup, dan
> data lead adalah data pribadi (UU PDP). Pakai data demo bawaan saja.

Urutannya penting: **backend dulu** (untuk mendapatkan URL API), **lalu frontend** (URL API
ditanam saat build), **lalu CORS** di backend (perlu URL frontend).

---

## Langkah 1: Backend di Render

1. Login ke https://dashboard.render.com (bisa pakai akun GitHub).
2. **New → Blueprint**, hubungkan GitHub, pilih repo `kpr-agent99-ai`. Render membaca
   [`render.yaml`](../render.yaml) dan menyiapkan service **`kpr-agent99-api`** (Docker, plan free,
   region Singapore).
3. Isi dua nilai yang diminta:
   - `SEED_ADMIN_PASSWORD`: password admin, **minimal 12 karakter**. Kalau lebih pendek atau
     memakai password default, server menolak start (sengaja, demi keamanan).
   - `CORS_ORIGINS`: untuk sementara isi `https://example.com`. Nilai yang benar diisi di Langkah 3.
   `JWT_SECRET` dan `MOCK_WEBHOOK_SECRET` dibuat otomatis oleh Render.
4. Klik **Apply** dan tunggu deploy selesai (build pertama ±5–10 menit). Log yang menandakan berhasil:
   `seeded users`, `simulated 61 calls`, lalu `Uvicorn running on http://0.0.0.0:10000`.
5. Catat URL service, misalnya `https://kpr-agent99-api.onrender.com` (bisa ada akhiran acak kalau
   nama sudah dipakai orang lain). Cek di browser: `https://<url-render>/health` harus menampilkan
   `{"status":"ok"}`.

## Langkah 2: Frontend di Cloudflare

URL API untuk dashboard adalah: `https://<url-render>/api/v1`

### Opsi A: dari komputer sendiri (paling pasti)

```bash
cd frontend
npm install
npx wrangler login                       # buka browser, izinkan akses akun Cloudflare
```

Build dengan URL API, lalu deploy:

```bash
# Git Bash / macOS / Linux
NEXT_PUBLIC_API_URL=https://<url-render>/api/v1 npm run build:static
npx wrangler deploy
```

```powershell
# PowerShell
$env:NEXT_PUBLIC_API_URL = "https://<url-render>/api/v1"; npm run build:static
npx wrangler deploy
```

`wrangler deploy` mencetak URL dashboard, misalnya
`https://kpr-agent99-dashboard.<akun-anda>.workers.dev`. Catat URL ini.

### Opsi B: otomatis dari GitHub (deploy ulang setiap push)

Cloudflare dashboard → **Workers & Pages → Create → Import a repository** → pilih repo, lalu:

| Pengaturan | Nilai |
|---|---|
| Project / Worker name | `kpr-agent99-dashboard` (samakan dengan `name` di `frontend/wrangler.jsonc`) |
| Root directory | `frontend` |
| Build command | `npm run build:static` |
| Deploy command | `npx wrangler deploy` |
| Build variable | `NEXT_PUBLIC_API_URL` = `https://<url-render>/api/v1` |

`NEXT_PUBLIC_API_URL` harus diisi sebagai **build variable** (bukan runtime variable), karena
nilainya ditanam ke bundle saat build. Setiap kali URL API berubah, build ulang.
(Label di dashboard Cloudflare bisa sedikit berbeda dari tabel ini.)

## Langkah 3: Sambungkan CORS

Render → service `kpr-agent99-api` → **Environment** → ubah `CORS_ORIGINS` menjadi URL dashboard
dari Langkah 2, **tanpa garis miring di akhir**, misalnya:

```
https://kpr-agent99-dashboard.<akun-anda>.workers.dev
```

Simpan; Render akan me-restart service.

## Langkah 4: Coba

Buka URL dashboard → login `admin@kpr.local` dengan password dari Langkah 1.

Untuk demo:
- **Overview**: KPI dan grafik dari data demo.
- **Campaigns → (kampanye) → Simulate calls**: menjalankan panggilan simulasi sekarang.
- **Leads → (lead) → Simulate call (mock)**: satu panggilan lengkap dengan transkrip.
- **Settings → AI agent sandbox**: ketik jawaban nasabah, lihat respons agen dan skornya.
- Akun peran lain (supervisor, sales, viewer) tidak dibuat otomatis di mode production. Buat lewat
  **Settings → Users & roles** kalau ingin menunjukkan pembagian akses.

---

## Yang perlu diketahui tentang paket gratis

| Hal | Dampak | Solusi |
|---|---|---|
| Render tidur setelah ±15 menit tanpa trafik | Request pertama butuh ±1 menit; scheduler kampanye berhenti saat tidur | Buka `https://<url-render>/health` ±1–2 menit sebelum demo |
| Disk Render tidak permanen | Setiap restart/bangun dari tidur, data kembali ke data demo awal; input selama demo hilang | Tambahkan Postgres gratis (lihat di bawah) |
| Login dibatasi ke URL di `CORS_ORIGINS` | Domain lain tidak bisa memakai API ini | Untuk beberapa domain, pisahkan dengan koma |

### Opsional: data permanen dengan Neon Postgres (gratis)

1. Buat project di https://neon.com (region Singapore jika tersedia) dan salin connection string.
2. Render → Environment → tambahkan `DATABASE_URL` dengan format:
   `postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require`
   (ganti awalan `postgresql://` dari Neon menjadi `postgresql+psycopg://`).
3. Simpan. Saat start, backend menjalankan migrasi dan seed sekali; data tetap ada setelah restart.

## Troubleshooting

| Gejala | Penyebab / solusi |
|---|---|
| Deploy Render gagal dengan `Set a strong SEED_ADMIN_PASSWORD` | Password admin kurang dari 12 karakter atau masih default |
| Deploy Render gagal dengan `Unsafe production configuration` | `CORS_ORIGINS` berisi `*`, atau secret dihapus. Isi origin yang jelas |
| Dashboard: "Failed to fetch" / tidak bisa login | `CORS_ORIGINS` belum sama persis dengan URL dashboard, atau backend sedang bangun dari tidur (tunggu 1 menit) |
| Dashboard memanggil `localhost:8000` | Frontend di-build tanpa `NEXT_PUBLIC_API_URL`. Build ulang dengan variabel itu |
