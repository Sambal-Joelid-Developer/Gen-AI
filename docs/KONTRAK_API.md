# Kontrak API Prediksi Stok (draf, 11 Des 2026; sesuai `app/schemas.py`, `app/main.py`, `app/auth.py`)

Pemilik: Haikal (AI-1). Konsumen: backend Express (Danar). Sumber kebenaran: `app/schemas.py` dan `docs/openapi.json`.

## 1. Dasar

| Item | Nilai |
|---|---|
| Base URL | menyusul (setelah deploy) |
| Format | JSON |
| Auth | header `X-API-Key` (dikirim lewat kanal privat, simpan di env backend) |
| `GET /health` | tanpa auth |
| `POST /api/v1/forecast` | wajib auth |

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

`the_tawar` dan `badak` tidak dimodelkan; nilainya dari median 28 hari.

Nama menu dan cabang tidak peka huruf besar/kecil; `hasil[].komoditas` selalu huruf kecil.

## 4. Error

Semua error memakai bentuk ini:

```json
{"error": {"kode": "TIDAK_BERWENANG", "pesan": "API key tidak valid."}}
```

| HTTP | `error.kode` | Arti | Tindakan backend |
|---|---|---|---|
| 401 | `TIDAK_BERWENANG` | key salah/tidak ada | cek env, jangan retry |
| 422 | `DATA_KURANG` | cabang lain, menu kurang, riwayat berlubang atau < 28 hari; bisa ada field rinci tambahan (mis. `cabang_didukung`) | perbaiki data, jangan retry |
| 422 | `REQUEST_TIDAK_VALID` | format salah; `rincian[]` = `{lokasi, pesan}`, maks 20 | perbaiki request |
| 503 | `AUTH_BELUM_DIKONFIGURASI` | `API_KEY` belum diisi di server | hubungi Haikal/Aldi |

Catatan: skema error 422 bawaan di `openapi.json` tidak sesuai bentuk di atas; ikuti dokumen ini.

### `GET /health`

- 200: `{"status": "ok", "versi_model": "v2", "komponen": [...], "jumlah_fitur": 41, "layanan_ai": {"gemini": true}}`
- 503: `status` = `"model_tidak_dimuat"`, berisi `error` dan field yang sama dengan 200 (kosong/0). Pada kondisi ini `/forecast` tetap membalas 200 dengan `fallback: true`.

## 5. Integrasi

- Timeout 60–90 detik (cold start), retry maksimal 2 kali hanya untuk timeout/502/504.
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
- Server menunggu Gemini sekitar 20 detik; teks bisa berbeda antar panggilan, jadi simpan hasilnya di database.