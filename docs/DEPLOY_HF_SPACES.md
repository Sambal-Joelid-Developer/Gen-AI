# Deploy Hugging Face Spaces

Space: https://huggingface.co/spaces/hafourenai/sambal-joelid-ai
Base URL produksi: https://hafourenai-sambal-joelid-ai.hf.space

## Arsitektur aktif

README memakai `sdk: gradio`, `python_version: "3.12"`, `app_file: hf_app.py`,
dan `app_port: 7860`. Pertahankan frontmatter; port proses ditentukan oleh
`hf_app.py` melalui `PORT` (default 7860).

`build_app()` menetapkan `GRADIO_SSR_MODE=false` sebelum import Gradio,
memasang UI minimal di `/ui`, dan menjalankan FastAPI melalui Uvicorn.
Root `/` mengarah ke `/docs`; `/redoc`, `/openapi.json`, `/health`, dan endpoint
`/api/v1/*` tetap tersedia. `packages.txt` berisi `libgomp1`.

Tombol **Cek Status Runtime** di `/ui` memanggil fungsi berdekorator `@spaces.GPU`.
Fungsi ini hanya mengembalikan teks status dan dapat meminta alokasi ZeroGPU;
bukan pemeriksaan model atau komputasi CUDA. Endpoint API tidak memanggilnya.
Gunakan `/health` untuk status model dan layanan. Import `spaces`/`gradio`
opsional: tanpa Gradio, entrypoint hanya mengembalikan FastAPI.

Entrypoint mempercayai seluruh forwarded headers. Jalankan hanya di belakang
proxy tepercaya yang membersihkan header dari klien.

## Secrets dan Variables

Atur di **Settings > Variables and secrets** pada Space. Jangan simpan key di Git.

| Jenis | Nama | Nilai / perilaku |
|---|---|---|
| Secret | `API_KEY` | Key tunggal server Express; isi ini atau `API_KEYS` |
| Secret | `API_KEYS` | Opsional multi-key: `express-prod:key,qa-swagger:key` |
| Secret | `GEMINI_API_KEY` | Opsional; tanpa key, narasi/chat memakai fallback |
| Variable | `GEMINI_MODEL` | Default kode `gemini-3.5-flash-lite` |
| Variable | `GEMINI_TIMEOUT_SECONDS` | Default 30 detik per panggilan SDK narrative/intent/chat |
| Variable | `GEMINI_TIMEOUT` | Default 20 detik untuk REST `/api/v1/narasi`; independen dari timeout SDK |
| Variable | `ALLOWED_ORIGINS` | Daftar origin dipisah koma; default `*` |
| Variable | `CERVINO_MODEL_DIR` | Opsional, `models` dari root proyek |
| Variable | `KNOWLEDGE_DIR` | Opsional, `knowledge` dari root proyek |
| Variable | `SERING_HABIS_MIN_HARI` | Default 3 hari dari 14 |
| Variable | `LOG_LEVEL` | Default `INFO` |
| Variable | `PORT` | Default entrypoint 7860; jangan ubah tanpa menyesuaikan akses Space |

Biarkan `ALLOW_NO_AUTH` kosong/tidak diset. `GRADIO_SSR_MODE=false` dan
`GRADIO_ANALYTICS_ENABLED=False` ditetapkan langsung oleh entrypoint.
Key berlabel dikirim lewat `X-API-Key` tanpa label atau prefix `Bearer`.

## Mengirim kode dan model

Jalankan dari repository utama pada branch `main`. Tambahkan remote sekali;
jika `hf` sudah ada, periksa URL-nya dengan `git remote get-url hf`.

```bash
git remote add hf https://huggingface.co/spaces/hafourenai/sambal-joelid-ai
git lfs install
git lfs fetch origin main
git lfs checkout
python scripts/validate_package.py
git lfs push --all hf main
git push hf main
```

Jika objek belum tersedia pada `origin main`, ambil dari remote/revisi pemilik
artefak dengan `git lfs fetch <remote> <revisi>`, lalu jalankan checkout dan validasi
ulang. Jangan push kode sebelum unggahan LFS selesai. Jangan gunakan force push
untuk pembaruan rutin.

Validator memeriksa lima biner model (minimal 100.000 byte dan bukan pointer LFS)
serta tiga file knowledge JSON. HF membangun ulang setelah push; periksa build
dan runtime logs di halaman Space, bukan hanya status Git berhasil.

## Verifikasi setelah deploy

```bash
python scripts/smoke_test.py --url https://hafourenai-sambal-joelid-ai.hf.space --api-key KEY --timeout 90
```

Ganti `KEY` dengan nilai secret server; jangan salin key ke laporan/log publik.
Script menjalankan sembilan pemeriksaan: health, docs, OpenAPI, auth negatif,
RAG, intent, chat, dan kedua kontrak narasi. Exit 0 hanya jika semua lulus.
Field `source` membedakan Gemini dari fallback; PASS tidak membuktikan Gemini dipakai.
Untuk Space privat tambahkan `--hf-token TOKEN`; token HF terpisah dari `X-API-Key`.

Periksa juga https://hafourenai-sambal-joelid-ai.hf.space/redoc dan tombol
Authorize/Try it out di https://hafourenai-sambal-joelid-ai.hf.space/docs.
Uji forecast memakai contoh ilustratif lengkap di Swagger atau riwayat produksi;
smoke test tidak mengirim forecast historis penuh.

## Diagnosis

- Build/model gagal: periksa `libgomp1`, ukuran biner LFS, lalu jalankan validator.
- Health 503: lihat pesan model di respons/log; forecast masih dapat memakai baseline jika riwayat valid.
- RAG belum siap: periksa `knowledge/*.json` dan `KNOWLEDGE_DIR`.
- Narasi/chat fallback: periksa secret Gemini, model yang disetel, timeout, dan log kegagalan upstream.
- Port terpakai: periksa listener/proses ganda serta `GRADIO_SSR_MODE=false`.
- Cold start: panggilan pertama dapat lebih lama; sesuaikan timeout Express berdasarkan pengukuran.
  Client contoh hanya retry sekali untuk HTTP 502/503/504, bukan timeout/network error.

Jangan menganggap `layanan_ai.gemini=true` sebagai bukti akses upstream berhasil:
flag tersebut hanya menunjukkan konfigurasi key. Tes offline tidak menguji alokasi
ZeroGPU; periksa fungsi UI dan runtime Space secara terpisah bila diperlukan.

## Self-hosted/lokal

`Dockerfile` tetap tersedia untuk self-hosted/lokal dengan FastAPI pada port 7860
(atau `PORT`). Ini bukan jalur deployment Space aktif yang memakai SDK Gradio.
Pasang Secrets sebagai environment container, gunakan proxy tepercaya, dan jalankan
validator serta smoke test yang sama sebelum menerima traffic.

Kontrak payload: [KONTRAK_API.md](KONTRAK_API.md).
Timeout dan adapter backend: [EXPRESS_INTEGRATION.md](EXPRESS_INTEGRATION.md).
