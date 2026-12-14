# Integrasi Express — Sambal Joelid AI

Alur: **Frontend → Backend Express → FastAPI AI Service**.
`X-API-Key` **TIDAK BOLEH** ditaruh di kode frontend browser. Simpan di environment server Express:

```dotenv
AI_SERVICE_URL=https://hafourenai-sambal-joelid-ai.hf.space
AI_SERVICE_API_KEY=isi-key-server
```

Salin `examples/express/aiServiceClient.js` dan `aiRoutes.example.js` ke backend.
Gunakan Node.js 18+, ESM (`"type": "module"`, seperti package.json contoh).
Untuk CommonJS gunakan dynamic `import()`; pertahankan folder client sebagai ESM.
Client tidak memerlukan dependency tambahan; router memakai Express milik aplikasi.
Environment harus dimuat oleh deployment/aplikasi sebelum request pertama.

```js
import express from 'express';
import { createAiRouter } from './aiRoutes.example.js';
const app = express();
// requireUser, requireStaff, loadCatalog, loadForecast berasal dari aplikasi Anda.
app.use(express.json());
app.use('/api/ai', createAiRouter({ requireUser, requireStaff, loadCatalog, loadForecast }));
```

Adapter `loadCatalog(user, cabang)` mengembalikan array
`{komoditas: "ayam", harga: 25000, tersedia: true}`.
`loadForecast(user, cabang)` mengembalikan array `hasil` forecast
`{komoditas: "ayam", prediksi: 15.2, saran_stok: 18, sumber: "model"}`.
Validasi akses cabang di adapter. Router mengganti konteks kiriman browser dengan data server.
Mode operasional bukan otorisasi: middleware `requireStaff` wajib memvalidasi akses staf.
Prediksi bukan stok aktual. Flag handoff harus diproses Express; tidak berarti admin sudah terhubung.
Riwayat chat dikelola Express, bukan disimpan layanan AI.

## Endpoint dan timeout per percobaan

| Method | Path FastAPI | Header | Timeout client |
|---|---|---|---|
| GET | `/` → `/docs` | Tidak ada | 20s |
| GET | `/health` | Tidak ada | 60s |
| GET | `/docs`, `/redoc`, `/openapi.json` | Tidak ada | 20s |
| POST | `/api/v1/forecast` | X-API-Key, Content-Type: application/json | 60s |
| POST | `/api/v1/narasi` | Sama | 35s (`generateNarasi(payload)`) |
| POST | `/api/v1/forecast/narrative` | Sama | 35s |
| POST | `/api/v1/intent` | Sama | 20s |
| POST | `/api/v1/chat` | Sama | 35s |
| GET | `/api/v1/rag/status` | X-API-Key | 20s |

Client menyediakan `generateNarasi(forecastResponse)` untuk kontrak datar tanpa
memetakan ulang respons forecast. Router contoh meneruskannya lewat
`POST /api/ai/narasi` dengan `requireUser` dan `requireStaff`, sedangkan
`POST /api/ai/narrative` tetap memakai `generateNarrative(payload)` untuk kontrak bertingkat.

Client melakukan maksimal satu retry setelah 3 detik, hanya untuk HTTP 502/503/504.
Total waktu maksimal dua percobaan + jeda; timeout/network error tidak di-retry.
503 konfigurasi juga di-retry sekali, lalu diteruskan. Respons HTML gateway dinormalisasi.
Retry generasi dapat memakai kuota Gemini tambahan walau API ini tidak membuat pesanan.

`GEMINI_TIMEOUT_SECONDS=30` di FastAPI berlaku per panggilan SDK, bukan deadline seluruh endpoint.
Khusus `/api/v1/narasi`, timeout REST memakai `GEMINI_TIMEOUT=20` secara independen.
Kontrak ini menerima respons forecast utuh dan menghasilkan respons datar
`{ringkasan, rekomendasi, cabang, tanggal, sumber, model}`; bukan alias respons
`/api/v1/forecast/narrative`. Endpoint narrative menolak field ekstra:
petakan `cabang`, `tanggal`, `target_layanan`, `fallback`, `hasil` dari forecast,
tanpa `versi_model`, `alasan_fallback`, atau `narasi`. Detail: [Kontrak API](KONTRAK_API.md).
Chat dapat memanggil Gemini dua kali berurutan; default client 35s bisa habis lebih dahulu.
Intent 20s juga lebih pendek dari timeout Gemini. Override bila diperlukan:
`chat(payload, 75000)` atau `classifyIntent(payload, 35000)`.
Pembatalan fetch tidak menjamin pekerjaan server ikut berhenti.

## Error

Client melempar `AIServiceError` dengan `{status, kode, pesan, rincian}`.
Detail tambahan DATA_KURANG dipertahankan dalam `rincian` bila field itu tidak tersedia.
Router contoh meneruskannya sebagai `{status, kode, pesan, rincian}`, bukan envelope
`{error: {...}}` FastAPI. Error selain `AIServiceError` diteruskan ke error handler aplikasi.

| Status / kode | Tindakan Express |
|---|---|
| 401 TIDAK_BERWENANG | Periksa API key server; jangan meminta key dari browser |
| 422 DATA_KURANG | Lengkapi 30 komoditas dan minimal 28 hari historis berurutan |
| 422 REQUEST_TIDAK_VALID | Koreksi payload berdasarkan rincian lokasi field |
| 503 AUTH_BELUM_DIKONFIGURASI | Set API_KEY/API_KEYS pada layanan AI |
| 503 SERVICE_UNAVAILABLE | Periksa startup layanan AI |
| 504 AI_TIMEOUT | Tampilkan coba lagi; tinjau timeout/cold start |
| 502 AI_NETWORK_ERROR / AI_RESPONSE_TIDAK_VALID | Periksa URL, koneksi, dan respons upstream |

## Swagger dan curl

Buka `/docs`, klik **Authorize**, masukkan nilai key saja, pilih endpoint → **Try it out** → **Execute**.
Otorisasi dipertahankan saat refresh; logout Authorize setelah memakai komputer bersama.
Contoh semua request tersedia di UI. Forecast memakai 30 menu selama 28 hari ilustratif untuk 2026-05-29;
ganti dengan riwayat produksi sejak 2026-05-01 sampai H-1 untuk prediksi operasional.
Root mengarah ke Swagger; tautan `/redoc`, `/openapi.json`, `/health` tersedia pada deskripsi.

Contoh Bash (gunakan `curl.exe` bila PowerShell mengalias curl):

```bash
curl "$AI_SERVICE_URL/health"
curl "$AI_SERVICE_URL/docs"
curl "$AI_SERVICE_URL/openapi.json"
curl "$AI_SERVICE_URL/api/v1/rag/status" -H "X-API-Key: $AI_SERVICE_API_KEY"
curl "$AI_SERVICE_URL/api/v1/intent" -H "X-API-Key: $AI_SERVICE_API_KEY" -H 'Content-Type: application/json' -d '{"pesan":"Mau pesan 2 ayam dan 1 es teh manis"}'
curl "$AI_SERVICE_URL/api/v1/chat" -H "X-API-Key: $AI_SERVICE_API_KEY" -H 'Content-Type: application/json' -d '{"pesan":"Ada menu apa saja di cabang Cervino?"}'
curl "$AI_SERVICE_URL/api/v1/forecast/narrative" -H "X-API-Key: $AI_SERVICE_API_KEY" -H 'Content-Type: application/json' -d '{"tanggal":"2026-11-01","hasil":[{"komoditas":"ayam","prediksi":15.2,"saran_stok":18,"sumber":"model"},{"komoditas":"nasi","prediksi":42.5,"saran_stok":48,"sumber":"model"},{"komoditas":"the_tawar","prediksi":3,"saran_stok":4,"sumber":"baseline"}]}'
# forecast.json: payload riwayat lengkap sesuai /docs, bukan contoh satu hari.
curl "$AI_SERVICE_URL/api/v1/forecast" -H "X-API-Key: $AI_SERVICE_API_KEY" -H 'Content-Type: application/json' --data-binary @forecast.json
```

## Smoke test tanpa pip

```bash
python scripts/smoke_test.py --url https://hafourenai-sambal-joelid-ai.hf.space --api-key KEY --timeout 90
# Space private: tambahkan --hf-token TOKEN
```

Script menjalankan 9 pemeriksaan (termasuk kedua endpoint narasi) dan exit 0 hanya jika semua lolos.
Baris PASS intent/chat/narasi/forecast-narrative menampilkan `source` agar fallback terlihat.
Key server wajib dikonfigurasi;
ALLOW_NO_AUTH menyebabkan tes negatif gagal. Health 503 karena model tidak dimuat tetap dianggap gagal.
Token HF mengisi Authorization: Bearer, terpisah dari X-API-Key. Client Express contoh menargetkan
Space publik; untuk Space private tambahkan header token server-side pada transport sebelum dipakai.
Smoke test tidak membuktikan Gemini benar-benar digunakan karena fallback dapat mengembalikan HTTP 200.
