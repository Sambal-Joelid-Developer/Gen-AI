# Kontrak API Sambal Joelid

Pemilik: Haikal (AI-1). Konsumen: backend Express (Danar). Sumber kebenaran: `app/schemas.py`, `app/narasi.py`, dan `docs/openapi.json` (snapshot schema runtime `/openapi.json`).

Perbarui snapshot setelah perubahan route/schema dengan `python scripts/export_openapi.py` menggunakan environment dependency proyek. Tes kontrak membandingkan snapshot dengan schema runtime.

## 1. Dasar

| Item | Nilai |
|---|---|
| Base URL | https://hafourenai-sambal-joelid-ai.hf.space |
| Format | JSON |
| Auth | header `X-API-Key` (dikirim lewat kanal privat, simpan di env backend) |
| `GET /health` | tanpa auth |
| `POST /api/v1/forecast` | wajib auth |
| `POST /api/v1/narasi` | wajib auth; kontrak tim, respons datar |
| `POST /api/v1/forecast/narrative` | wajib auth; respons bertingkat |
| `POST /api/v1/intent`, `POST /api/v1/chat`, `GET /api/v1/rag/status` | wajib auth |

Server menerima key dari `API_KEY` atau `API_KEYS` (multi-key, mis. `express-prod:...`); backend sebaiknya punya key sendiri.

API hanya dipanggil dari backend, tidak dari frontend.

## 2. Request `POST /api/v1/forecast`

| Field | Tipe | Wajib / default | Aturan |
|---|---|---|---|
| `cabang` | string | wajib | hanya `"Cervino"` |
| `tanggal` | date | wajib | hari H, `YYYY-MM-DD` |
| `riwayat_komoditas[]` | array | wajib, min 1 item | lihat tabel item dan aturan data |
| `riwayat_harian[]` | array | default `[]` | `{tanggal, pelanggan_online}` |
| `harga` | `{menu: number}` | default harga terakhir | harga pada H |
| `target_layanan` | number | default `0.8` | `0.8` atau `0.9` |
| `hari_habis_14` | `{menu: int}` | default `null` | hari habis dalam 14 hari |
| `sertakan_narasi` | boolean | default `false` | sertakan objek narasi pada response forecast |
| `gaya_bahasa` | string | default `"operasional"` | `ringkas`, `operasional`, `eksekutif` |
| `catatan_tambahan` | string/null | default `null` | maksimal 500 karakter |

Field lain di level teratas ditolak.

| Item `riwayat_komoditas` | Tipe | Wajib / default |
|---|---|---|
| `tanggal` | date | wajib |
| `komoditas` | string | wajib |
| `pemakaian` | number >= 0 | wajib |
| `harga` | number >= 0 | wajib |
| `is_synthetic` | integer 0/1 (bukan boolean) | default `0` |
| `is_spike` | integer 0/1 (bukan boolean) | default `0` |

`riwayat_harian[].pelanggan_online`: number >= 0 atau `null` (tidak tercatat).

Aturan `riwayat_komoditas`:
- Memuat semua 30 menu.
- Mulai **2026-05-01** sampai **H-1**, tanggal berurutan tanpa celah (minimal 28 hari).
- Jangan dipotong menjadi 28 hari terakhir; hasil prediksi akan menyimpang.

Contoh (dipotong, angka ilustratif):

```json
{
  "cabang": "Cervino",
  "tanggal": "2026-11-01",
  "target_layanan": 0.8,
  "riwayat_komoditas": [
    {"tanggal": "2026-05-01", "komoditas": "ayam", "pemakaian": 20, "harga": 15000}
  ],
  "riwayat_harian": [
    {"tanggal": "2026-05-01", "pelanggan_online": null}
  ]
}
```

## 3. Response 200

| Field | Isi |
|---|---|
| `cabang`, `tanggal`, `target_layanan` | sesuai request |
| `versi_model` | versi model aktif |
| `fallback`, `alasan_fallback` | `true` jika model gagal; hasil memakai rata-rata 28 hari |
| `hasil[]` | satu baris per menu (30) |
| `hasil[].komoditas` | nama menu |
| `hasil[].prediksi` | number; perkiraan pemakaian hari H |
| `hasil[].saran_stok` | bilangan bulat |
| `hasil[].sering_habis` | `true`/`false`/`null` (`null` jika `hari_habis_14` tidak dikirim) |
| `hasil[].sumber` | `"model"` atau `"baseline"` |
| `hasil[].catatan` | keterangan tambahan |
| `narasi` | objek NarasiStok atau null; diisi bila diminta dan layanan tersedia (lihat bagian 8) |

`the_tawar` dan `badak` tidak dimodelkan; nilainya dari median 28 hari.

Nama menu dan cabang tidak peka huruf besar/kecil; `hasil[].komoditas` selalu huruf kecil.

## 4. Error

Error terkelola memakai bentuk ini (error internal 500/gateway tidak dijamin JSON):

```json
{"error": {"kode": "TIDAK_BERWENANG", "pesan": "API key tidak valid."}}
```

| HTTP | `error.kode` | Arti | Tindakan backend |
|---|---|---|---|
| 401 | `TIDAK_BERWENANG` | key salah/tidak ada | cek env, jangan retry |
| 422 | `DATA_KURANG` | cabang lain, menu kurang, riwayat berlubang atau < 28 hari; bisa ada field rinci tambahan (mis. `cabang_didukung`) | perbaiki data, jangan retry |
| 422 | `REQUEST_TIDAK_VALID` | format salah; `rincian[]` = `{lokasi, pesan}`, maks 20 | perbaiki request |
| 503 | `AUTH_BELUM_DIKONFIGURASI` | `API_KEY` belum diisi di server | hubungi Haikal/Aldi |

Schema error 401/422/503 endpoint bisnis pada `openapi.json` memakai `ErrorResponse`, sesuai envelope di atas. Intent/chat juga dapat mengembalikan 503 `SERVICE_UNAVAILABLE` jika layanan belum tersedia. Health memiliki bentuk respons tersendiri.

### `GET /health`

- 200: `{"status": "ok", "versi_model": "v2", "komponen": [...], "jumlah_fitur": 41, "layanan_ai": {"gemini": true}}`
- 503: `status` = `"model_tidak_dimuat"`, berisi `error` dan field model kosong/0. Pada kondisi ini `/api/v1/forecast` tetap dapat membalas 200 dengan `fallback: true` jika riwayat valid.
- `layanan_ai` juga memuat `rag: {ready, jumlah_dokumen}`. Status Gemini menunjukkan key dikonfigurasi, bukan bukti panggilan API berhasil.

## 5. Integrasi

- Ikuti kebijakan client pada [Integrasi Express](EXPRESS_INTEGRATION.md): timeout per endpoint, maksimal satu retry setelah 3 detik hanya untuk HTTP 502/503/504; timeout/network error tidak di-retry. Timeout SDK bukan deadline seluruh endpoint; cold start dapat memerlukan penyesuaian timeout client.
- Jika tetap gagal, tampilkan prediksi terakhir dari database beserta tanggalnya.
- Payload penuh sekitar 650 KB (per data s.d. 31 Okt) dan bertambah tiap hari; pastikan batas body mencukupi.

## 6. Perlu disepakati dengan Danar

1. Apakah data harian sejak 1 Mei sampai H-1 tersedia di database? Data latih berakhir 31 Okt; celah November–Desember akan menghasilkan 422.
2. Bagaimana hari tutup dicatat?
3. Definisi `sering_habis`: usulan `hari_habis_14 >= 3`.
4. `target_layanan` bawaan dashboard: 0.8 atau 0.9?
5. Kolom tabel database untuk menyimpan hasil prediksi.

## 7. Endpoint `POST /api/v1/narasi`

Auth dan bentuk error sama seperti `/forecast`.

Request: `cabang`, `tanggal`, `hasil[]` (1–100 item). Respons `/forecast` boleh dikirim utuh; field lain diabaikan.

Contoh respons 200 (hasil uji lokal, 1 menu):

```json
{
  "ringkasan": "Stok terbanyak untuk ayam dengan perkiraan pakai 20 dan saran stok 25. Menu sering habis adalah ayam.",
  "rekomendasi": ["Sediakan stok ayam sebanyak 25"],
  "cabang": "Cervino",
  "tanggal": "2026-12-11",
  "sumber": "gemini",
  "model": "gemini-3.5-flash-lite"
}
```

- `sumber` = `"template"` (dengan `model: null`) jika Gemini tidak tersedia atau jawabannya ditolak; tetap HTTP 200.
- Timeout panggilan Gemini memakai `GEMINI_TIMEOUT` (default 20 detik); teks bisa berbeda antar panggilan, jadi simpan hasilnya di database.
- `cabang` wajib, maksimal 50 karakter; `ringkasan` 1–800 karakter dan `rekomendasi` 1–5 string.
- Implementasi kompatibilitas tetap memakai jalur REST sendiri agar perilaku kontrak tim tidak berubah saat sinkronisasi.

## 8. Endpoint `POST /api/v1/forecast/narrative`

Endpoint tambahan ini tidak mengganti `/api/v1/narasi`. Keduanya memakai auth dan envelope error yang sama, tetapi request dan response tidak identik.

Request:
- `tanggal` dan `hasil[]` wajib (minimal 1 item, tanpa batas maksimum eksplisit).
- `cabang` default `"Cervino"`; `target_layanan` default `0.8` (0.8 atau 0.9); `fallback` default `false`.
- `gaya_bahasa`: `ringkas`/`operasional`/`eksekutif`, default `operasional`.
- `catatan_tambahan`: string maksimal 500 karakter atau null.
- Field tambahan ditolak. Jangan kirim respons forecast utuh: petakan field yang diterima; hapus `versi_model`, `alasan_fallback`, dan `narasi`.

Response bertingkat:
- `cabang`, `tanggal`, `target_layanan`, `gaya_bahasa`.
- `statistik`: `total_komoditas`, `total_prediksi`, `total_saran_stok`, `jumlah_sering_habis`, `jumlah_pakai_baseline`, `top_komoditas` (dihitung deterministik).
- `narasi` (NarasiStok): `ringkasan`, `prioritas_restock[]` (`komoditas`, `prediksi`, `saran_stok`, `alasan`), `peringatan_stok[]`, `rekomendasi_operasional[]`, `sumber_narasi`, `model_ai`, `catatan_fallback`.
- `sumber_narasi` = `gemini` atau `template_fallback`; fallback tetap HTTP 200 dengan `model_ai: null`.

Endpoint narrative, intent, dan chat memakai GeminiService bersama dengan `GEMINI_TIMEOUT_SECONDS` (default 30 detik). `/api/v1/narasi` tetap memakai `GEMINI_TIMEOUT` (default 20 detik); kedua variabel independen, bukan alias. Keduanya memakai `GEMINI_API_KEY` dan `GEMINI_MODEL`, default model `gemini-3.5-flash-lite` bila env tidak diset.

Validasi narasi tidak menjamin seluruh teks bebas halusinasi: endpoint kompatibilitas memeriksa token angka, sedangkan narrative memeriksa nama/angka pada prioritas restock. Lihat [Integrasi Express](EXPRESS_INTEGRATION.md) untuk intent, chat, RAG, dan batas otorisasi backend.
