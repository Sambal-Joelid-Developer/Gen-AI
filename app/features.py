"""features.py: satu sumber pembuat fitur untuk PELATIHAN (batch) dan LAYANAN (satu tanggal).

Fungsi inti disalin 1:1 dari 2_feature_engineering.ipynb (Vlaura). Perubahan hanya:
  - tanpa Colab/Drive/pip; konstanta jadi argumen/konstanta modul,
  - item_id dari pemetaan tetap 30 menu (urut abjad), bukan dihitung dari data yang ada,
  - make_features(): jalur layanan, memakai fungsi batch yang sama.
Kontrak: riwayat harus berisi 30 menu x tanggal berurutan TANPA celah sampai H-1.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LAGS = [1, 2, 3, 7, 14, 21, 28]
ROLL_WINDOWS = [7, 14, 28]
SPIKE_CAP_K = 5.0
SPIKE_CAP_MIN_ACTIVE = 14
T0 = pd.Timestamp("2026-05-01")          # awal data latih (t_index = hari sejak T0)
MIN_HISTORY_DAYS = 28

ITEMS = ["aqua", "ati", "ayam", "badak", "bandeng", "belah", "ceker", "cumi", "jambal", "jengkol",
         "jeruk", "jukut", "kangkung", "kol", "kulit", "lele", "n_jeruk", "nasi", "nila", "peda",
         "pete", "sepat", "tahu", "telor", "tempe", "terong", "the_manis", "the_tawar", "toge", "usus"]
ITEM_ID = {name: i for i, name in enumerate(ITEMS)}   # sama dengan cat.codes data latih (30 menu, abjad)

FEATS = (["dayofweek", "is_weekend", "day_of_month", "week_of_month", "is_awal_bulan", "is_akhir_bulan",
          "dow_sin", "dow_cos", "t_index", "is_libur_nasional", "is_h_min1_libur"]
         + [f"lag_{k}" for k in LAGS]
         + ["roll_mean_7", "roll_std_7", "roll_mean_14", "roll_std_14", "roll_mean_28",
            "roll_med_7", "roll_max_7", "roll_med_28", "same_dow_mean_4w", "zero_share_14"]
         + ["tot_lag_1", "tot_lag_7", "tot_roll_7", "tot_roll_28", "npel_lag_1", "npel_roll_7"]
         + ["lag1_synthetic", "lag7_synthetic", "win7_has_synthetic", "win28_syn_share", "win7_has_spike"]
         + ["item_id", "harga"])


class DataKurang(ValueError):
    """Riwayat tidak memenuhi kontrak -> API: 422 DATA_KURANG. `.detail` berisi rincian."""
    def __init__(self, pesan, **detail):
        super().__init__(pesan)
        self.detail = {"kode": "DATA_KURANG", "pesan": pesan, **detail}


# ----------------------------- kalender -----------------------------
def load_holidays(years):
    import holidays
    return holidays.country_holidays("ID", years=sorted(set(int(y) for y in years)))


def calendar_features(dates, hol, t0=T0):
    d = pd.Series(pd.DatetimeIndex(dates))
    out = pd.DataFrame({"date": d, "dayofweek": d.dt.dayofweek})
    out["is_weekend"] = (out["dayofweek"] >= 5).astype(int)
    out["day_of_month"] = d.dt.day
    out["week_of_month"] = (d.dt.day - 1) // 7 + 1
    out["is_awal_bulan"] = (d.dt.day <= 3).astype(int)
    out["is_akhir_bulan"] = (d.dt.day >= d.dt.days_in_month - 2).astype(int)
    out["dow_sin"] = np.sin(2 * np.pi * out["dayofweek"] / 7)
    out["dow_cos"] = np.cos(2 * np.pi * out["dayofweek"] / 7)
    out["t_index"] = (d - t0).dt.days
    out["is_libur_nasional"] = d.dt.date.map(lambda x: int(x in hol))
    out["is_h_min1_libur"] = d.dt.date.map(lambda x: int(x + pd.Timedelta(days=1) in hol))
    return out


# ----------------------------- deret -----------------------------
def roll(s, w, how, min_periods):
    """Rolling atas nilai HARI SEBELUMNYA (shift 1): tidak pernah melihat hari ini."""
    return getattr(s.shift(1).rolling(w, min_periods=min_periods), how)()


def cap_spikes(y, k=SPIKE_CAP_K, min_active=SPIKE_CAP_MIN_ACTIVE):
    """Kausal: batas hari t = Q3 + k*IQR dari hari aktif (>0) SEBELUM t (seluruh riwayat yang diberikan)."""
    vals = y.to_numpy(float)
    out = vals.copy()
    for i in range(len(vals)):
        prev = out[:i][out[:i] > 0]
        if len(prev) >= min_active:
            q1, q3 = np.percentile(prev, [25, 75])
            if q3 > q1:
                out[i] = min(vals[i], q3 + k * (q3 - q1))
    return pd.Series(out, index=y.index)


def add_feature_series(long):
    L = long.sort_values(["item", "date"]).copy()
    L["pemakaian_fitur"] = L.groupby("item", sort=False)["pemakaian"].transform(cap_spikes)
    return L


def series_features(y, syn, spike=None, sparse=False):
    F = pd.DataFrame(index=y.index)
    for k in LAGS:
        F[f"lag_{k}"] = y.shift(k)
    for w in ROLL_WINDOWS:
        mp = max(3, w // 2)
        F[f"roll_mean_{w}"] = roll(y, w, "mean", mp)
        if w <= 14:
            F[f"roll_std_{w}"] = roll(y, w, "std", mp)
    F["roll_med_7"], F["roll_max_7"] = roll(y, 7, "median", 3), roll(y, 7, "max", 3)
    F["roll_med_28"] = roll(y, 28, "median", 14)
    same_dow = F[["lag_7", "lag_14", "lag_21", "lag_28"]]
    F["same_dow_mean_4w"] = same_dow.mean(axis=1).where(same_dow.notna().sum(axis=1) >= 2)
    if sparse:
        prev = y.shift(1)
        F["zero_share_14"] = (prev == 0).astype(float).where(prev.notna()).rolling(14, min_periods=3).mean()
    F["lag1_synthetic"], F["lag7_synthetic"] = syn.shift(1), syn.shift(7)
    F["win7_has_synthetic"], F["win28_syn_share"] = roll(syn, 7, "max", 1), roll(syn, 28, "mean", 1)
    if spike is not None:
        F["win7_has_spike"] = roll(spike, 7, "max", 1)
    flags = [c for c in F if c.startswith(("lag1_", "lag7_", "win"))]
    F[flags] = F[flags].fillna(0)
    return F


def context_features(long, wide):
    tot = long.groupby("date")["pemakaian_fitur"].sum().sort_index()
    w_ = wide.set_index("date").sort_index()
    npel = w_["n_pelanggan_online"].where(w_["n_pel_imputed"] == 0)
    return pd.DataFrame({"tot_lag_1": tot.shift(1), "tot_lag_7": tot.shift(7),
                         "tot_roll_7": roll(tot, 7, "mean", 3), "tot_roll_28": roll(tot, 28, "mean", 7),
                         "npel_lag_1": npel.shift(1), "npel_roll_7": roll(npel, 7, "mean", 2)})


def build_item_features(long, wide, hol):
    """Jalur BATCH (pelatihan). long: date,item,pemakaian,harga,is_synthetic,is_spike; wide: date,n_pelanggan_online,n_pel_imputed."""
    L = add_feature_series(long).reset_index(drop=True)
    parts = []
    for item, g in L.groupby("item", sort=True):
        g = g.set_index("date")
        F = series_features(g["pemakaian_fitur"], g["is_synthetic"], g["is_spike"], sparse=True)
        F["item"], F["harga"] = item, g["harga"]
        parts.append(F.reset_index())
    F = pd.concat(parts, ignore_index=True)
    F["item_id"] = F["item"].map(ITEM_ID)
    F = F.merge(context_features(L, wide).reset_index(), on="date", how="left")
    return F.merge(calendar_features(F["date"].unique(), hol), on="date", how="left")


# ----------------------------- layanan -----------------------------
def _validasi(L, W, H):
    miss_items = sorted(set(ITEMS) - set(L["item"]))
    extra = sorted(set(L["item"]) - set(ITEMS))
    if miss_items or extra:
        raise DataKurang("Riwayat harus memuat 30 menu.", menu_kurang=miss_items, menu_tidak_dikenal=extra)
    if L.empty:
        raise DataKurang("Riwayat kosong.")
    if L.duplicated(["date", "item"]).any():
        raise DataKurang("Ada duplikat (tanggal, menu).")
    d0 = L["date"].min()
    n_days = (H - d0).days
    if n_days < MIN_HISTORY_DAYS:
        raise DataKurang(f"Riwayat minimal {MIN_HISTORY_DAYS} hari sebelum tanggal prediksi.", hari_tersedia=int(n_days))
    full = pd.date_range(d0, H - pd.Timedelta(days=1))
    grid = pd.MultiIndex.from_product([full, ITEMS], names=["date", "item"])
    have = pd.MultiIndex.from_frame(L[["date", "item"]])
    hilang = grid.difference(have)
    if len(hilang):
        tgl = sorted({str(t.date()) for t, _ in hilang})
        raise DataKurang("Riwayat berlubang: tanggal harus berurutan dan lengkap untuk 30 menu.",
                         tanggal_bermasalah=tgl[:10], jumlah_sel_hilang=int(len(hilang)))
    if L["pemakaian"].isna().any():
        raise DataKurang("Ada nilai pemakaian kosong pada riwayat.")
    if (L["pemakaian"] < 0).any():
        raise DataKurang("Ada pemakaian negatif pada riwayat.")
    if L["harga"].isna().any():
        raise DataKurang("Ada harga kosong pada riwayat.")


def make_features(riwayat_long, riwayat_wide, tanggal, harga_target=None, hol=None):
    """Jalur LAYANAN: fitur untuk tanggal `tanggal` (H) dari riwayat sampai H-1. Mengembalikan 30 baris (satu per menu)
    dengan kolom [date, item] + FEATS. Baris dengan tanggal >= H diabaikan (tidak boleh membocorkan target).

    riwayat_long : date,item,pemakaian,harga[,is_synthetic,is_spike]
    riwayat_wide : date,n_pelanggan_online[,n_pel_imputed]  (n_pelanggan_online boleh NaN; tanggal yang hilang -> NaN)
    harga_target : {item: harga pada H}; default = harga terakhir yang diketahui
    """
    H = pd.Timestamp(tanggal).normalize()
    L = riwayat_long.copy()
    L["date"] = pd.to_datetime(L["date"])
    L = L[L["date"] < H].copy()
    for c in ("is_synthetic", "is_spike"):
        if c not in L:
            L[c] = 0
        L[c] = L[c].fillna(0)
    L = L[["date", "item", "pemakaian", "harga", "is_synthetic", "is_spike"]]
    _validasi(L, riwayat_wide, H)

    # baris placeholder H (pemakaian NaN): fitur H dihitung lewat jalur kode yang sama dengan pelatihan
    last_harga = L.sort_values("date").groupby("item")["harga"].last()
    ph = pd.DataFrame({"date": H, "item": ITEMS, "pemakaian": np.nan, "is_synthetic": 0, "is_spike": 0})
    ph["harga"] = [float((harga_target or {}).get(i, last_harga[i])) for i in ITEMS]
    Lall = pd.concat([L, ph], ignore_index=True)

    W = riwayat_wide.copy()
    W["date"] = pd.to_datetime(W["date"])
    if "n_pel_imputed" not in W:
        W["n_pel_imputed"] = W["n_pelanggan_online"].isna().astype(int)
    W = W[W["date"] < H].drop_duplicates("date").set_index("date")[["n_pelanggan_online", "n_pel_imputed"]]
    W = W.reindex(pd.date_range(L["date"].min(), H)).rename_axis("date")
    W["n_pel_imputed"] = W["n_pel_imputed"].fillna(1)      # tanggal tak ada / null -> dianggap imputasi (NaN di fitur)
    W = W.reset_index()

    if hol is None:
        hol = load_holidays([H.year - 1, H.year, H.year + 1])
    F = build_item_features(Lall, W, hol)
    F = F[F["date"] == H].sort_values("item_id").reset_index(drop=True)
    return F[["date", "item"] + FEATS]


def align_to_meta(F, fitur_meta):
    """Urutkan/pilih kolom sesuai meta.json['fitur'] (urutan latih). Gagal jika ada fitur yang tidak tersedia."""
    hilang = [c for c in fitur_meta if c not in F.columns]
    if hilang:
        raise KeyError(f"fitur tidak tersedia: {hilang}")
    return F[list(fitur_meta)]
