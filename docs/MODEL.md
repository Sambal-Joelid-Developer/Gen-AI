# Model Prediksi Stok Cervino (v2)

**Ringkasan: akurasi model setara dengan baseline rata-rata 28 hari; belum terbukti lebih baik secara statistik.**

## 1. Cakupan

| Item | Isi |
|---|---|
| Cabang | Cervino |
| Target | pemakaian stok harian per komoditas, 1 hari ke depan |
| Komoditas | 28 dimodelkan; `the_tawar` dan `badak` memakai median 28 hari |
| Dilatih | 2026-12-03 |
| Model | ensemble LightGBM (tuning) + Random Forest + ExtraTrees + median 28 hari, bobot sama |
| Label latih | pemakaian dengan lonjakan di-cap secara kausal; evaluasi terhadap nilai asli |
| Data uji | Oktober 2026, hanya data asli |

## 2. Pemilihan model

Validasi silang berbasis tanggal pada data latih Juni–September.

| Kandidat | MAE CV |
|---|---|
| Ensemble LightGBM tuning+RF+ET+median28 | 4,786 |
| Ensemble RF+ET+median28 | 4,793 |
| ExtraTrees | 4,793 |
| Baseline rata-rata 28 hari | 4,802 |
| Baseline median 28 hari | 4,826 |
| LightGBM tuning | 4,866 |
| LightGBM | 4,964 |
| Random Forest | 5,042 |

Selisih ensemble terpilih terhadap baseline rata-rata 28 hari hanya 0,016. Model tunggal LightGBM dan Random Forest lebih buruk daripada baseline.

## 3. Hasil uji Oktober

| Skenario | n | MAE model | MAE baseline | WAPE model | WAPE baseline | Bias model |
|---|---|---|---|---|---|---|
| Semua uji asli | 839 | 5,085 | 5,187 | 25,9% | 26,4% | -0,334 |
| Tanpa 17 okt | 811 | 4,739 | 4,855 | 24,7% | 25,3% | 0,101 |
| Ketat | 604 | 4,677 | 4,822 | 24,0% | 24,7% | -0,049 |

Interval bootstrap 95% untuk selisih MAE harian: [-0,032; 0,251]. Interval mencakup 0, sehingga keunggulan model tidak dapat disimpulkan.

## 4. Saran stok (uji Oktober)

Cakupan = proporsi kasus ketika stok yang disarankan mencukupi pemakaian.

| Metode | Cakupan | Kekurangan rata-rata | Kelebihan rata-rata |
|---|---|---|---|
| prediksi titik (median 28 hari) | 56,3% | 2,70 | 2,49 |
| aturan: median28 + 0,84*std14 | 80,8% | 1,13 | 6,24 |
| aturan: median28 + 1,28*std14 | 88,8% | 0,80 | 8,70 |
| LightGBM kuantil 80% | 80,5% | 1,22 | 5,41 |
| LightGBM kuantil 90% | 91,2% | 0,81 | 8,29 |

Pada data uji, model kuantil menghasilkan kelebihan stok lebih kecil daripada aturan median + z × std, dengan cakupan yang sebanding (80%) atau sedikit lebih tinggi (90%).

Di API, `saran_stok` = pembulatan ke atas dari nilai terbesar antara kuantil dan prediksi, sehingga angkanya bisa sedikit berbeda dari tabel ini.

## 5. Fitur (41)

| Kelompok | Jumlah | Fitur |
|---|---|---|
| kalender | 11 | `dayofweek`, `is_weekend`, `day_of_month`, `week_of_month`, `is_awal_bulan`, `is_akhir_bulan`, `dow_sin`, `dow_cos`, `t_index`, `is_libur_nasional`, `is_h_min1_libur` |
| lag | 7 | `lag_1`, `lag_2`, `lag_3`, `lag_7`, `lag_14`, `lag_21`, `lag_28` |
| rolling | 10 | `roll_mean_7`, `roll_std_7`, `roll_mean_14`, `roll_std_14`, `roll_mean_28`, `roll_med_7`, `roll_max_7`, `roll_med_28`, `same_dow_mean_4w`, `zero_share_14` |
| konteks | 6 | `tot_lag_1`, `tot_lag_7`, `tot_roll_7`, `tot_roll_28`, `npel_lag_1`, `npel_roll_7` |
| penanda | 5 | `lag1_synthetic`, `lag7_synthetic`, `win7_has_synthetic`, `win28_syn_share`, `win7_has_spike` |
| item | 2 | `item_id`, `harga` |

## 6. Eksperimen

### E1–E3 (uji Oktober, MAE)

E1 = baseline, E2 = latih data asli, E3 = latih data asli + sintetis. Model dengan unsur acak dirata-rata dari 5 seed. A = semua uji asli, B = tanpa 17 Okt, C = ketat.

| Model | A | B | C | WAPE (A) |
|---|---|---|---|---|
| ExtraTrees E2 | 5,09 | 4,75 | 4,68 | 25,9% |
| ExtraTrees E3 | 5,09 | 4,75 | 4,67 | 25,9% |
| LightGBM E3 | 5,14 | 4,79 | 4,69 | 26,2% |
| LightGBM E2 | 5,16 | 4,80 | 4,70 | 26,3% |
| Random Forest E3 | 5,19 | 4,84 | 4,76 | 26,5% |
| Random Forest E2 | 5,19 | 4,83 | 4,76 | 26,4% |
| Rata-rata 28 hari (E1) | 5,19 | 4,86 | 4,82 | 26,4% |
| Median 28 hari (E1) | 5,19 | 4,86 | 4,84 | 26,4% |
| Rata-rata 7 hari (E1) | 5,42 | 5,08 | 5,06 | 27,6% |
| Rata-rata hari sama 4 minggu (E1) | 5,65 | 5,34 | 5,26 | 28,8% |
| PoissonRegressor E2 | 6,46 | 6,18 | 5,98 | 32,9% |
| PoissonRegressor E3 | 6,54 | 6,26 | 6,04 | 33,3% |
| Naif lag-7 (E1) | 7,00 | 6,70 | 6,67 | 35,7% |
| Naif lag-1 (E1) | 7,23 | 6,86 | 6,72 | 36,8% |

Selisih E2 dan E3 sangat kecil dan arahnya tidak konsisten: manfaat data sintetis belum terbukti.

### Ablation fitur (LightGBM, E2, skenario A)

| Konfigurasi | MAE | Selisih |
|---|---|---|
| Semua fitur | 5,162 | 0 |
| Tanpa konteks | 5,278 | +0,116 |
| Tanpa item | 5,243 | +0,080 |
| Tanpa lag | 5,178 | +0,016 |
| Tanpa penanda | 5,174 | +0,012 |
| Tanpa rolling | 5,171 | +0,009 |
| Tanpa kalender | 5,152 | -0,010 |

Selisih positif berarti kelompok itu membantu. Yang paling berpengaruh: konteks dan item.

### Tuning LightGBM

Pencarian acak (objektif Poisson) dengan validasi silang berbasis tanggal, hanya data latih.

`n_estimators=300`, `learning_rate=0.03`, `num_leaves=31`, `min_child_samples=60`, `subsample=0.6`, `colsample_bytree=0.5`, `reg_lambda=10`

MAE CV pencarian: 4,830. Di uji Oktober (skenario A): default 5,162, setelah tuning 5,128.

Percobaan lanjutan (objektif L1/Huber, target residual, bobot NNLS) tidak menghasilkan varian yang unggul jelas.

### MAE per tier (ensemble aktif, skenario A)

| Tier | n | MAE model | MAE baseline | Bias model |
|---|---|---|---|---|
| A | 210 | 10,157 | 10,477 | -1,960 |
| B | 329 | 4,318 | 4,363 | 0,139 |
| C | 300 | 2,375 | 2,389 | 0,286 |

Pada tier A model cenderung memprediksi terlalu rendah, sehingga `saran_stok` (kuantil) lebih aman dipakai daripada `prediksi`.

## 7. Keterbatasan

- Model dipilih dari banyak kandidat dan dievaluasi berulang pada data uji yang sama, sehingga hasil uji bisa terlalu optimistis.
- Pengaruh data sintetis belum terbukti.
- Model final dilatih ulang dengan semua data asli, sehingga tidak punya data uji baru.
- Hanya berlaku untuk Cabang Cervino dan data yang tersedia hanya beberapa bulan.

## 8. Cara memuat

Gunakan scikit-learn **1.6.1** (wajib sama dengan saat latih). Konfigurasi ada di `models/meta.json`.