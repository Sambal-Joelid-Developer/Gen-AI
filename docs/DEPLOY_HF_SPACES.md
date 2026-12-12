# Deploy ke Hugging Face Spaces

Entrypoint SDK Gradio saat ini adalah `hf_app.py`; bagian Docker di bawah tetap
menjadi panduan alternatif bila memilih SDK Docker.

## SDK Gradio dan ZeroGPU

`hf_app.py` membangun aplikasi melalui `build_app()`. Jika `spaces` tersedia,
fungsi status ringan didaftarkan dengan `@spaces.GPU` dan terhubung ke tombol
**Cek Status Runtime** pada Gradio minimal di `/ui`. Swagger tetap di `/docs`,
ReDoc di `/redoc`, dan status model/layanan tersedia di `/health`.
Root `/` tetap mengarah ke `/docs`; seluruh endpoint `/api/v1/*` tidak berubah
dan tidak memanggil fungsi GPU. Menekan tombol status dapat meminta alokasi
ZeroGPU meskipun fungsi tersebut hanya mengembalikan teks, bukan menjalankan
komputasi CUDA. Pesan tombol bukan pengganti pemeriksaan `/health`.

Import `spaces` dan `gradio` bersifat opsional: tanpa Gradio (misalnya lokal atau
Docker), entrypoint mengembalikan FastAPI saja. Tidak ada import `torch` atau
inisialisasi CUDA dalam entrypoint, dan requirements lokal tidak ditambah paket HF.
Verifikasi startup di Space ZeroGPU setelah deploy; tes offline hanya memverifikasi
registrasi dekorator/event dengan mock, bukan alokasi GPU atau pemeriksaan runtime HF.

## Prasyarat

1. **Akun Hugging Face** dengan Git LFS terinstall: `git lfs install`
2. **Model files** sudah dimuat penuh via Git LFS (bukan pointer)
3. **API keys** disiapkan: `API_KEY` dan `GEMINI_API_KEY` (opsional)

## Langkah Deploy

### 1. Buat Space Baru di Hugging Face

- Buka https://huggingface.co/new-space
- Pilih nama Space (mis. `sambal-joelid-ai`)
- SDK: **Docker**
- Visibility: Public atau Private (sesuai kebutuhan)
- Klik **Create Space**

### 2. Clone Repository Space

```bash
git clone https://huggingface.co/spaces/<username>/<space-name>
cd <space-name>
```

### 3. Push Kode dari Repository Lokal

```bash
# Di dalam repo lokal Sambal Joelid AI
git remote add hf https://huggingface.co/spaces/<username>/<space-name>

# Push ke HF Spaces (branch main)
git push hf main --force

# Pastikan LFS files ter-push
git lfs push hf main --all
```

**Penting:** File `.joblib` di `models/` harus berukuran >100KB. Jika masih pointer LFS, jalankan:
```bash
git lfs fetch --all
git lfs checkout
git lfs push hf main --all
```

### 4. Set Environment Variables di HF Spaces

Buka halaman Space → **Settings** → **Variables and Secrets** → **New Secret**:

- `API_KEY`: Key server untuk autentikasi endpoint (wajib)
- `GEMINI_API_KEY`: Key Google AI Studio untuk narasi & chatbot (opsional; fallback tetap berfungsi tanpa ini)

**Catatan:**
- Jangan set `ALLOW_NO_AUTH=1` di production
- `PORT` sudah otomatis diset HF ke `7860`
- `GEMINI_MODEL` default sudah `gemini-3.5-flash-lite` (stabil dan murah)

### 5. Build & Deploy

HF Spaces otomatis build setelah push. Pantau log di halaman Space:
- **Building...** (~5-10 menit untuk download base image + install dependencies)
- **Running** = server aktif, API siap diakses

### 6. Verifikasi Deployment

#### Via Browser

Buka `https://<username>-<space-name>.hf.space/docs` untuk Swagger UI.

#### Via Smoke Test Script

```bash
python scripts/smoke_test.py \
  --url https://<username>-<space-name>.hf.space \
  --api-key <API_KEY> \
  --timeout 90
```

**Private Space:** tambahkan `--hf-token <HF_TOKEN>` (token dari https://huggingface.co/settings/tokens).

#### Expected Output

```
[PASS] health: HTTP 200
[PASS] docs: HTTP 200
[PASS] openapi: HTTP 200
[PASS] auth negatif: HTTP 401
[PASS] RAG: HTTP 200
[PASS] intent: HTTP 200
[PASS] chat: HTTP 200
[PASS] narasi: HTTP 200
```

Jika test gagal, cek **Logs** di halaman Space.

## Troubleshooting

### Build Gagal: "model tidak lengkap atau berupa penunjuk Git LFS"

**Penyebab:** File `.joblib` masih pointer LFS, bukan binary penuh.

**Solusi:**
```bash
git lfs fetch --all
git lfs checkout
ls -lh models/*.joblib  # Cek ukuran; harus >1MB masing-masing
git add models/
git commit -m "fix: checkout LFS files"
git push hf main
git lfs push hf main --all
```

### Runtime Error: "Knowledge base tidak dimuat"

**Penyebab:** File `knowledge/*.json` tidak valid atau kosong.

**Solusi:**
```bash
python scripts/validate_package.py  # Test lokal
# Pastikan 3 file JSON ada dan valid, lalu push ulang
```

### Timeout / Cold Start Lambat

**Penyebab:** Space idle >15 menit (HF free tier) atau Gemini API lambat.

**Solusi:**
- Panggilan pertama bisa 60-90 detik; retry sekali jika timeout
- Upgrade ke HF Pro untuk zero cold start
- Express client sudah retry otomatis untuk 502/503/504

### Narasi / Chat Selalu Fallback

**Penyebab:** `GEMINI_API_KEY` tidak diset atau tidak valid.

**Solusi:**
1. Set secret `GEMINI_API_KEY` di HF Spaces Settings
2. Restart Space: Settings → **Factory Reboot**
3. Cek log: harus ada "Gemini client diinisialisasi"

Fallback tetap fungsional; Gemini opsional untuk kualitas lebih tinggi.

## Production Checklist

- [ ] Model LFS sudah ter-push penuh (cek ukuran file)
- [ ] `API_KEY` dan `GEMINI_API_KEY` sudah diset di Secrets
- [ ] Smoke test 9/9 PASS pada URL production (cek info source; fallback juga dapat PASS)
- [ ] Dokumentasi `/docs` dapat dibuka publik
- [ ] Log tidak menampilkan API key atau error kritis
- [ ] Rate limit Express diset (rekomendasi: 60 req/min per IP)
- [ ] Monitoring Express mencatat handoff dan error rate

## Model Gemini yang Direkomendasikan

Aplikasi ini sudah dikonfigurasi untuk `gemini-3.5-flash-lite` (default):
- **Stabil** (bukan preview/experimental)
- **Murah**: $0.30/1M token input, $2.50/1M token output (Standard tier)
- **Cepat**: sub-detik untuk chat, <5 detik untuk narasi

**Alternatif (optional override):**
- `gemini-3.6-flash`: lebih cerdas, $0.35/$4.00 per 1M token
- `gemini-3.8-flash`: generasi terbaru, $0.40/$4.50 per 1M token
- `gemini-4-hydrogen`: frontier terbaru (lebih mahal, 1M context)

Set via secret `GEMINI_MODEL=gemini-3.6-flash` jika ingin ganti.

**Warning:** Jangan gunakan model deprecated:
- ❌ `gemini-2.5-flash` (auto-redirect ke 3.5-flash-lite)
- ❌ `gemini-2.5-pro` (auto-redirect ke 3.8-flash)

## Maintenance & Update

```bash
# Update kode
git pull origin main
git push hf main

# Update model (retrain)
# 1. Train ulang di lokal, replace models/*.joblib
# 2. Update models/meta.json (tanggal_latih, mae_validasi_silang)
git add models/
git commit -m "chore: update model v2.1 with Dec 2026 data"
git lfs push hf main --all
git push hf main

# Rollback ke versi sebelumnya
git log --oneline
git reset --hard <commit-sha>
git push hf main --force
```

## Handover ke Tim Ops

**URL Production:** `https://<username>-<space-name>.hf.space`

**Credentials (simpan di password manager):**
- HF account: `<email>`
- API_KEY: `<redacted>` (tersimpan di HF Secrets)
- GEMINI_API_KEY: `<redacted>` (optional, tersimpan di HF Secrets)

**Monitoring:**
- Health check: `GET /health` (200 = OK, 503 = model tidak dimuat)
- RAG status: `GET /api/v1/rag/status` (header `X-API-Key`)
- Logs: HF Spaces → Container Logs (realtime)

**Support:**
- Dokumentasi lengkap: `/docs` pada Space URL
- Integrasi Express: `docs/EXPRESS_INTEGRATION.md`
- Smoke test: `python scripts/smoke_test.py --url <URL> --api-key <KEY>`

**Rate Limit Rekomendasi (di Express, bukan HF):**
- `/api/v1/forecast`: 10 req/min per user
- `/api/v1/forecast/narrative`: 5 req/min per user
- `/api/v1/intent`, `/api/v1/chat`: 20 req/min per user
- Quota Gemini gratis: 15 RPM, 1500 RPD (shared semua endpoint)
- Paid tier: 2000 RPM, 20000 RPD (cek https://ai.google.dev/pricing)

**Escalation:**
- Build error: cek LFS dan `validate_package.py`
- Runtime error: cek Logs, lalu restart via Factory Reboot
- Quota Gemini habis: fallback otomatis aktif; upgrade ke paid tier jika diperlukan
- Support HF: https://huggingface.co/support (hanya untuk masalah platform)
