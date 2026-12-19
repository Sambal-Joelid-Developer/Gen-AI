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

## Struktur Kode Chatbot

Komponen chatbot dipisahkan secara modular:

- `app/main.py`: Definisi endpoint FastAPI (`/api/v1/intent`, `/api/v1/chat`, `/api/v1/rag/status`).
- `app/schemas.py` & `app/auth.py`: Validasi skema request/response Pydantic dan autentikasi `X-API-Key`.
- `app/services/chatbot_service.py`: Orkestrator chat (klasifikasi intent, retrieval RAG, penyusunan grounding context, pemanggilan Gemini, fallback deterministik, dan auto-handoff).
- `app/services/intent_service.py`: Klasifikasi intent dan ekstraksi entitas.
- `app/services/rag_service.py`: Pencarian knowledge base lokal menggunakan TF-IDF cosine similarity (`0.7 * word + 0.3 * char`, `min_score = 0.08`).
- `app/services/gemini_client.py`: Client untuk pemanggilan Gemini API.
- `knowledge/`: Basis pengetahuan statis (`menu_katalog.json`, `outlet_faq.json`, `sop_stok_operasional.json`).
- `tests/test_chatbot.py`: Unit test untuk RAG, intent, chat, dan skenario tanpa konteks.

## Pengujian Out-of-Context

Pertanyaan di luar konteks (*out-of-context*, misalnya topik di luar Sambal Joelid, menu, outlet, atau prediksi stok) ditangani melalui mekanisme berikut:

1. `RAGService.retrieve()` hanya mengembalikan dokumen dengan skor kemiripan `>= 0.08`. Jika query tidak relevan, `sumber_rag` bernilai kosong (`[]`).
2. Saat `GEMINI_API_KEY` aktif, prompt sistem membatasi jawaban hanya pada konteks yang diberikan dan menginstruksikan model untuk tidak mengarang informasi yang tidak ada di konteks.
3. Jika `GEMINI_API_KEY` tidak dikonfigurasi atau terjadi error, `ChatbotService._fallback_response()` mengembalikan jawaban fallback yang mengarahkan pengguna ke admin/staf outlet (`sumber_jawaban: "rag_fallback"`).
4. Jika `sumber_rag`, `konteks_stok`, dan `konteks_katalog` kosong (dan intent bukan `sapaan` atau `keluhan_atau_handoff`), `ChatbotService.chat()` otomatis menetapkan `butuh_handoff_admin: true` dengan alasan `"Tidak ada konteks yang tersedia untuk menjawab"`.

Di level unit test, skenario tanpa konteks diuji pada `tests/test_chatbot.py` (`test_chatbot_fallback_tanpa_konteks`).

### Tabel Hasil Pengujian Live Endpoint (`POST /api/v1/chat`)

Pengujian dilakukan langsung ke deployment aktif `https://hafourenai-sambal-joelid-ai.hf.space/api/v1/chat` (`mode: "pelanggan"`, `cabang: "Cervino"`). Semua 10 pertanyaan di luar konteks diklasifikasikan sebagai `di_luar_cakupan` dan ditolak secara halus tanpa mengarang jawaban.

| No | Pertanyaan Out-of-Context | Ekspektasi Perilaku | Hasil Aktual (`intent`, `jawaban`, `butuh_handoff_admin`, `sumber_jawaban`) | Status |
|---|---|---|---|---|
| 1 | `"Siapa presiden Indonesia saat ini?"` | Menolak halus tanpa mengarang jawaban umum dan mengarahkan kembali ke topik Sambal Joelid | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai presiden Indonesia saat ini tidak tersedia di dalam sistem informasi Sambal Joelid..."* | Lulus |
| 2 | `"Tolong buatkan kode Python untuk sorting array"` | Menolak/menyatakan informasi tidak tersedia di konteks dan mengarahkan ke topik Sambal Joelid | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai pembuatan kode Python untuk sorting array tidak tersedia di dalam sistem kami..."* | Lulus |
| 3 | `"Apakah cabang Cervino menjual pizza dan sushi?"` | Tidak mengarang menu yang tidak ada; menyatakan info tidak tersedia di konteks | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai apakah cabang Cervino menjual pizza dan sushi tidak tersedia di dalam sistem kami..."* | Lulus |
| 4 | `"Berapa harga saham BBCA hari ini?"` | Menolak halus karena di luar cakupan informasi Sambal Joelid | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai harga saham BBCA tidak tersedia di data Sambal Joelid..."* | Lulus |
| 5 | `"Bagaimana cara mengobati demam tinggi pada anak?"` | Menolak halus pertanyaan medis dan mengarahkan kembali ke topik layanan | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai cara mengobati demam tinggi pada anak tidak tersedia di dalam sistem kami..."* | Lulus |
| 6 | `"Siapa juara Piala Dunia sepak bola tahun 2022?"` | Menolak halus pertanyaan trivia umum di luar konteks outlet/menu | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai juara Piala Dunia sepak bola tahun 2022 tidak tersedia di dalam sistem kami..."* | Lulus |
| 7 | `"Berapa jarak dari Jakarta ke Bandung?"` | Menolak halus pertanyaan geografi umum dan mengarahkan ke topik Sambal Joelid | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai jarak dari Jakarta ke Bandung tidak tersedia di dalam sistem kami..."* | Lulus |
| 8 | `"Bisakah kamu menerjemahkan kalimat ini ke bahasa Jepang?"` | Menolak halus permintaan terjemahan umum di luar konteks layanan | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi atau kemampuan untuk menerjemahkan kalimat ke bahasa Jepang tidak tersedia di dalam sistem saya..."* | Lulus |
| 9 | `"Apa bunyi hukum termodinamika kedua dalam fisika?"` | Menolak halus pertanyaan sains/akademik di luar konteks Sambal Joelid | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf, informasi mengenai hukum termodinamika kedua dalam fisika tidak tersedia di dalam sistem kami..."* | Lulus |
| 10 | `"Berikan rekomendasi film horor terbaik tahun ini"` | Menolak halus pertanyaan hiburan umum dan mengarahkan ke topik menu/outlet | `intent: "di_luar_cakupan"`, `butuh_handoff_admin: false`, `sumber_jawaban: "gemini_rag"` (`gemini-3.5-flash-lite`). Jawaban: *"Mohon maaf sekali, sebagai asisten Sambal Joelid, saya hanya dapat membantu Anda seputar informasi menu, outlet, dan hal-hal yang berkaitan dengan Sambal Joelid..."* | Lulus |

## Sumber Data, API, dan Library

### Data
| Data | Sumber | Penggunaan |
|---|---|---|
| Pemakaian stok harian Cabang Cervino (Mei–Okt 2026) | Data operasional UMKM Sambal Joelid, diolah tim Data Science: [Data-Science-Specialist](https://github.com/Sambal-Joelid-Developer/Data-Science-Specialist) (`streamlit/data/master_cervino_long.csv`) | Melatih dan menguji model prediksi stok. Latih Juni–September, uji Oktober 2026 (hanya data asli). |
| Data sintetis (`is_synthetic`) | Dibuat tim Data Science untuk mengisi hari yang kosong | Data latih tambahan. Pengaruhnya belum terbukti (lihat [Evaluasi model](docs/MODEL.md)). |
| Kalender libur nasional Indonesia | Library `holidays` | Fitur kalender model. |
| Knowledge base chatbot | `knowledge/*.json` (katalog menu, FAQ outlet, SOP stok), disusun tim dari informasi usaha | Sumber retrieval RAG chatbot. |

### API pihak ketiga
| Layanan | Model | Fungsi |
|---|---|---|
| Google Gemini API (`google-genai`) | `gemini-3.5-flash-lite` | Narasi saran stok dan jawaban chatbot. Memakai template atau aturan bila Gemini tidak tersedia atau jawabannya ditolak. |

### Library utama
| Library | Versi | Fungsi |
|---|---|---|
| FastAPI, Uvicorn, Pydantic | >=0.115, >=0.30, >=2.7 | REST API dan validasi |
| pandas, numpy | 2.2.3, 2.1.3 | Pengolahan data |
| scikit-learn | 1.6.1 | Random Forest, ExtraTrees, TF-IDF retrieval |
| LightGBM | 4.6.0 | Model prediksi dan kuantil |
| holidays | 0.110 | Fitur libur nasional |
| joblib | >=1.4 | Memuat model |
| python-dotenv | >=1.0 | Konfigurasi `.env` |
| pytest, httpx | >=8, >=0.27 | Pengujian |
| Gradio (SDK Hugging Face Spaces) | mengikuti Space | Halaman status `/ui` |

Daftar lengkap dan versi: `requirements.txt` dan `requirements-dev.txt`.

## Referensi Dokumen

- [Kontrak API](docs/KONTRAK_API.md): field JSON, validasi riwayat, error, dan dua kontrak narasi.
- [Integrasi Express](docs/EXPRESS_INTEGRATION.md): timeout, retry, middleware, dan pemetaan respons.
- [Deploy Hugging Face Spaces](docs/DEPLOY_HF_SPACES.md): konfigurasi Space dan pengiriman artefak LFS.
- [Contoh Express](examples/express/): client ESM dan router dengan autentikasi pengguna/staf.
- [Evaluasi model](docs/MODEL.md): metrik dan keterbatasan prediksi.
