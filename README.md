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

# API ML Sambal Joelid (Cervino)
**Layanan AI lengkap**: Prediksi Stok ML + Narasi Gemini + Intent & RAG Chatbot

## Fitur
1. **Prediksi Stok ML** (`POST /api/v1/forecast`) - Ensemble LightGBM + RF + ET + baseline, saran stok dari model kuantil q80/q90
2. **Narasi AI** (`POST /api/v1/forecast/narrative`) - Narasi bisnis dari Gemini dengan anti-halusinasi
   - Kontrak tim tetap tersedia melalui `POST /api/v1/narasi` (respons datar; bukan alias format narrative).
3. **Intent & RAG Chatbot** (`POST /api/v1/intent`, `/api/v1/chat`, `GET /api/v1/rag/status`) - Chatbot stateless dengan RAG lightweight (TF-IDF hybrid)

## Setup
Panduan backend: [Integrasi Express](docs/EXPRESS_INTEGRATION.md).
Deploy dan handover: [Hugging Face Spaces](docs/DEPLOY_HF_SPACES.md).
Kontrak kedua endpoint narasi: [Kontrak API](docs/KONTRAK_API.md). Evaluasi dan keterbatasan: [Model v2](docs/MODEL.md).
Smoke test setelah server berjalan: `python scripts/smoke_test.py --api-key KEY`.

HF Spaces memakai entrypoint `hf_app.py` untuk menjalankan FastAPI pada port 7860
(atau `PORT` jika diset), dengan paket sistem `libgomp1` dari `packages.txt`.
Ini workflow Python custom melalui SDK Gradio, bukan UI Gradio; verifikasi build
dan runtime di Space sebelum dipakai produksi. `app_port` hanya berlaku pada
SDK Docker; pada konfigurasi ini port ditentukan entrypoint.
`Dockerfile` tetap tersedia untuk penggunaan lokal/Render.
Entrypoint mempercayai seluruh forwarded headers; gunakan hanya di belakang
proxy tepercaya yang membersihkan header dari klien.

1. **Copy model files** ke `models/`: `meta.json`, `forecast_model_v2_1_lgb`, `v2_2_rf`, `v2_3_et`, `forecast_model_q80_v2`, `forecast_model_q90_v2` (.joblib).
2. **Copy knowledge base** ke `knowledge/`: `menu_katalog.json`, `outlet_faq.json`, `sop_stok_operasional.json` (sudah tersedia di repo).
3. **Install dependencies**: `pip install -r requirements-dev.txt`
4. **Set environment**: Copy `.env.example` ke `.env` dan isi `API_KEY` dan `GEMINI_API_KEY` (opsional untuk narasi & chatbot).
5. **Run server**:
   - PowerShell: `$env:API_KEY="<kunci-rahasia>"; uvicorn app.main:app --port 7860`
   - Linux/macOS: `API_KEY=<kunci-rahasia> uvicorn app.main:app --port 7860`
   - Dev tanpa API key (opsional): set `ALLOW_NO_AUTH=1`
6. **Test**: Letakkan CSV test di `tests/data/`, jalankan `pytest -q`.
7. **Docker**: `docker build -t sj-forecast . && docker run -p 7860:7860 -e API_KEY=<key> -e GEMINI_API_KEY=<key> sj-forecast`.

## Autentikasi & Contoh Pemanggilan
Semua endpoint `/api/v1/*` mewajibkan header `X-API-Key` yang cocok dengan `API_KEY` atau salah satu key di `API_KEYS` (`GET /health` tetap terbuka tanpa autentikasi).

```bash
curl http://localhost:7860/health
python scripts/contoh_request.py --url http://localhost:7860 --tanggal 2026-11-01 --api-key <kunci-rahasia>
```

## Deploy ke Render
- **Blueprint**: Gunakan [render.yaml](render.yaml) (Docker Web Service, plan `free`, region `singapore`, health check `/health`, `PORT` disuntikkan otomatis oleh Render dan dibaca oleh `Dockerfile` dengan default `7860`).
- **Environment variable**: Isi `API_KEY` langsung di dashboard Render saat menerapkan Blueprint (`sync: false` agar tidak disimpan di repo).
- **URL layanan**: `<akan-diperbarui-setelah-deploy>` (mis. `https://sj-forecast-api.onrender.com`).
- **Cold start & verifikasi**: Layanan plan `free` akan tidur setelah tidak aktif beberapa menit; panggilan pertama setelah tidur dapat memerlukan waktu lebih lama. Cek kesiapan dengan `GET <URL>/health` (harus mengembalikan `status: "ok"`).

`scikit-learn` harus 1.6.1 (versi latih model). Env opsional: `CERVINO_MODEL_DIR`, `SERING_HABIS_MIN_HARI` (default 3, asumsi), `ALLOW_NO_AUTH` (`1` hanya untuk dev/tes lokal).
