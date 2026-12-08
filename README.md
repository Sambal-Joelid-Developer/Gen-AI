# API ML Sambal Joelid (Cervino)
`POST /api/v1/forecast`, `GET /health`. Model v2 = ensemble LightGBM tuning + RF + ET + median 28 hari; saran stok dari model kuantil q80/q90.

## Setup
1. Salin ke `models/`: `meta.json`, `forecast_model_v2_1_lgb`, `v2_2_rf`, `v2_3_et`, `forecast_model_q80_v2`, `forecast_model_q90_v2` (.joblib).
2. `pip install -r requirements-dev.txt` lalu set `API_KEY` dan jalankan server:
   - PowerShell: `$env:API_KEY="<kunci-rahasia>"; uvicorn app.main:app --port 7860`
   - Linux/macOS: `API_KEY=<kunci-rahasia> uvicorn app.main:app --port 7860`
   - Pengembangan lokal tanpa API key (opsional): set `ALLOW_NO_AUTH=1` (jika `API_KEY` dan `ALLOW_NO_AUTH` keduanya tidak diset, `/api/v1/forecast` mengembalikan `503`).
3. Tes: letakkan `master_cervino_long.csv`, `master_cervino_wide.csv`, `fe_cervino_long.csv` di `tests/data/`, jalankan `pytest -q`.
4. Docker: `docker build -t sj-forecast . && docker run -p 7860:7860 -e API_KEY=<kunci-rahasia> sj-forecast`.

## Autentikasi & Contoh Pemanggilan
`POST /api/v1/forecast` mewajibkan header `X-API-Key` yang cocok dengan env `API_KEY` (`GET /health` tetap terbuka tanpa autentikasi).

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
