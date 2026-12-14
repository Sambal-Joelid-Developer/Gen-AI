---
title: Sambal Joelid AI Service
emoji: 🌶️
colorFrom: red
colorTo: yellow
sdk: gradio
python_version: "3.12"
app_file: hf_app.py
app_port: 7860
pinned: false
---

# Sambal Joelid AI Service

API untuk prediksi pemakaian dan saran stok cabang Cervino, narasi stok, serta intent dan chatbot RAG.
Backend Express mengirim riwayat/konteks operasional dan menerima JSON; layanan tidak menyimpan percakapan atau membuat pesanan.

## URL Produksi & Dokumentasi

- Base URL: https://hafourenai-sambal-joelid-ai.hf.space
- Swagger UI: https://hafourenai-sambal-joelid-ai.hf.space/docs
- ReDoc: https://hafourenai-sambal-joelid-ai.hf.space/redoc
- OpenAPI: https://hafourenai-sambal-joelid-ai.hf.space/openapi.json
- Health: https://hafourenai-sambal-joelid-ai.hf.space/health

Di Swagger, klik **Authorize** dan masukkan nilai API key saja, tanpa `Bearer` atau label key.
Otorisasi bertahan saat refresh; keluar dari Authorize setelah memakai komputer bersama.
Space dapat mengalami cold start; periksa `/health` sebelum pengujian dan sesuaikan timeout client.

## Daftar Endpoint

| Method | Path | Auth | Fungsi |
|---|---|---|---|
| GET | `/` | Publik | Redirect ke `/docs` |
| GET | `/health` | Publik | Status model, Gemini, dan RAG |
| GET | `/docs` | Publik | Swagger UI |
| GET | `/redoc` | Publik | ReDoc |
| GET | `/openapi.json` | Publik | Skema OpenAPI runtime |
| POST | `/api/v1/forecast` | `X-API-Key` | Prediksi dan saran stok 30 menu |
| POST | `/api/v1/narasi` | `X-API-Key` | Narasi datar; menerima respons forecast utuh |
| POST | `/api/v1/forecast/narrative` | `X-API-Key` | Statistik dan narasi bertingkat; field ekstra ditolak |
| POST | `/api/v1/intent` | `X-API-Key` | Klasifikasi pesan dan ekstraksi entitas |
| POST | `/api/v1/chat` | `X-API-Key` | Jawaban dengan riwayat dan konteks dari Express |
| GET | `/api/v1/rag/status` | `X-API-Key` | Kesiapan dan sumber knowledge base |

Forecast produksi memakai riwayat 30 menu sejak 2026-05-01 sampai H-1 tanpa celah, minimal 28 hari.
Contoh Swagger memakai 28 hari ilustratif untuk 2026-05-29, bukan data penjualan produksi.
Jika model gagal, forecast memakai baseline rata-rata 28 hari dan `fallback=true`.
Tanpa Gemini atau saat jawabannya ditolak, narasi memakai template dan intent/chat memakai aturan atau RAG.
Fallback tetap dapat menghasilkan HTTP 200; periksa field sumber dan catatan fallback.
Prediksi bukan stok aktual; Express harus memasok harga/ketersediaan dan memvalidasi akses staf.

## Menjalankan Secara Lokal

Gunakan Python 3.12. Perintah berikut untuk PowerShell dari root repository.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Isi `.env` sebelum menjalankan server:

```dotenv
API_KEY=isi-kunci-server-lokal
API_KEYS=
GEMINI_API_KEY=
ALLOW_NO_AUTH=
```

Jangan commit `.env`. `GEMINI_API_KEY` opsional; kosong berarti memakai jalur tanpa Gemini.
`API_KEYS` mendukung rotasi key dengan format `label:key,label:key`; kirim hanya nilai key di header.
Jangan aktifkan `ALLOW_NO_AUTH=1` di produksi.

Unduh model Git LFS dan periksa artefak sebelum startup:

```powershell
git lfs install
git lfs fetch origin main
git lfs checkout
python scripts/validate_package.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 7860
```

Jalankan smoke test dari terminal kedua dengan environment yang sama:

```powershell
python scripts/smoke_test.py --url http://localhost:7860 --api-key isi-kunci-server-lokal --timeout 90
```

Health 503 berarti model tidak dimuat; forecast masih dapat memakai baseline jika riwayat valid.
Status `layanan_ai.gemini` hanya menunjukkan key dikonfigurasi, bukan bukti panggilan Gemini berhasil.
Smoke test juga menerima fallback HTTP 200; periksa `source` dalam hasilnya.

## Deploy (Hugging Face Spaces)

Space aktif: [hafourenai/sambal-joelid-ai](https://huggingface.co/spaces/hafourenai/sambal-joelid-ai).
Frontmatter memakai `sdk: gradio`, Python 3.12, dan entrypoint `hf_app.py`.
Entrypoint menjalankan FastAPI pada port 7860 (atau `PORT`) dan memasang Gradio minimal di `/ui`.
`GRADIO_SSR_MODE=false` ditetapkan sebelum import Gradio untuk menghindari server SSR tambahan.
Tombol status `/ui` memanggil fungsi `@spaces.GPU` untuk ZeroGPU; endpoint API tidak memakai GPU.

- `packages.txt` memasang `libgomp1` untuk model.
- File `.joblib` harus berupa biner Git LFS penuh, bukan pointer.
- Secrets: `API_KEY`/`API_KEYS` dan opsional `GEMINI_API_KEY`.
- Variables: model Gemini, timeout, path data/model, CORS, dan logging sesuai kebutuhan.
- Jangan mengubah YAML frontmatter saat memperbarui isi README.

```powershell
git lfs fetch origin main
git lfs checkout
git lfs push --all hf main
git push hf main
```

Detail konfigurasi, remote, verifikasi, dan diagnosis: [Deploy Hugging Face Spaces](docs/DEPLOY_HF_SPACES.md).
`Dockerfile` tetap tersedia untuk self-hosted/lokal, bukan deployment Space aktif.

## Referensi Dokumen

- [Kontrak API](docs/KONTRAK_API.md): field JSON, validasi riwayat, error, dan dua kontrak narasi.
- [Integrasi Express](docs/EXPRESS_INTEGRATION.md): timeout, retry, middleware, dan pemetaan respons.
- [Deploy Hugging Face Spaces](docs/DEPLOY_HF_SPACES.md): konfigurasi Space dan pengiriman artefak LFS.
- [Contoh Express](examples/express/): client ESM dan router dengan autentikasi pengguna/staf.
- [Evaluasi model](docs/MODEL.md): metrik dan keterbatasan prediksi.
