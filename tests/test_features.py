"""Uji paritas features.py vs keluaran Vlaura (fe_cervino_long.csv) + uji kontrak layanan.
Data: CERVINO_DATA_DIR (default tests/data) berisi master_cervino_long.csv, master_cervino_wide.csv, fe_cervino_long.csv.
Jalankan: pytest -q tests/test_features.py
"""
import os, sys
from pathlib import Path
import numpy as np, pandas as pd, pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import features as F

DATA = Path(os.environ.get("CERVINO_DATA_DIR", Path(__file__).parent / "data"))
TOL = dict(rtol=1e-9, atol=1e-9)


@pytest.fixture(scope="session")
def long():
    d = pd.read_csv(DATA / "master_cervino_long.csv", parse_dates=["date"])
    return d.rename(columns={"outlier_cap": "is_spike"}) if "outlier_cap" in d else d

@pytest.fixture(scope="session")
def wide():
    w = pd.read_csv(DATA / "master_cervino_wide.csv", parse_dates=["date"])
    if "n_pel_imputed" not in w:
        w["n_pel_imputed"] = w["is_synthetic"]
    return w

@pytest.fixture(scope="session")
def fe():
    return pd.read_csv(DATA / "fe_cervino_long.csv", parse_dates=["date"])

@pytest.fixture(scope="session")
def hol(long):
    return F.load_holidays(sorted(long["date"].dt.year.unique()))

def _hist(long, wide, H, days=None):
    H = pd.Timestamp(H)
    lo = pd.Timestamp("1900-01-01") if days is None else H - pd.Timedelta(days=days)
    l = long[(long["date"] < H) & (long["date"] >= lo)]
    w = wide[(wide["date"] < H) & (wide["date"] >= lo)]
    return l[["date", "item", "pemakaian", "harga", "is_synthetic", "is_spike"]], w[["date", "n_pelanggan_online", "n_pel_imputed"]]

def _harga(fe, H):
    return fe[fe["date"] == H].set_index("item")["harga"].to_dict()

def _cmp(got, exp, cols):
    g = got.set_index("item")[cols].sort_index(); e = exp.set_index("item")[cols].sort_index()
    pd.testing.assert_frame_equal(g, e, check_dtype=False, **TOL)


def test_konstanta_sesuai_data(long, fe):
    assert F.ITEMS == sorted(long["item"].unique()) and len(F.ITEMS) == 30
    m = fe.drop_duplicates("item").set_index("item")["item_id"]
    assert all(F.ITEM_ID[i] == m[i] for i in m.index)
    assert pd.Timestamp(F.T0) == fe["date"].min()
    assert set(F.FEATS) <= set(fe.columns) and len(F.FEATS) == len(set(F.FEATS))

def test_paritas_batch(long, wide, fe, hol):
    out = F.build_item_features(long, wide, hol)
    a = out.set_index(["date", "item"])[F.FEATS].sort_index()
    b = fe.set_index(["date", "item"])[F.FEATS].sort_index()
    pd.testing.assert_frame_equal(a, b, check_dtype=False, **TOL)

SAMPEL = ["2026-05-29", "2026-06-15", "2026-07-04", "2026-08-17", "2026-09-15", "2026-09-30",
          "2026-10-01", "2026-10-16", "2026-10-17", "2026-10-18", "2026-10-24", "2026-10-31"]

@pytest.mark.parametrize("H", SAMPEL)
def test_paritas_layanan_riwayat_penuh(long, wide, fe, hol, H):
    l, w = _hist(long, wide, H)
    got = F.make_features(l, w, H, harga_target=_harga(fe, H), hol=hol)
    assert len(got) == 30 and (got["date"] == pd.Timestamp(H)).all()
    _cmp(got, fe[fe["date"] == H], F.FEATS)

def test_paritas_layanan_semua_tanggal(long, wide, fe, hol):
    """Semua tanggal 29 Mei - 31 Okt, riwayat penuh sejak 1 Mei: harus identik dengan fe_cervino_long.csv."""
    for H in pd.date_range("2026-05-29", fe["date"].max()):
        l, w = _hist(long, wide, H)
        _cmp(F.make_features(l, w, H, harga_target=_harga(fe, H), hol=hol), fe[fe["date"] == H], F.FEATS)

def test_harga_target_default_harga_terakhir(long, wide, fe, hol):
    H = "2026-09-15"
    l, w = _hist(long, wide, H)
    got = F.make_features(l, w, H, hol=hol)
    terakhir = l.sort_values("date").groupby("item")["harga"].last()
    assert (got.set_index("item")["harga"].sort_index() == terakhir.sort_index()).all()

def test_tanggal_target_tidak_bocor(long, wide, hol):
    H = "2026-09-15"
    l, w = _hist(long, wide, H)
    bocor = long[long["date"] >= H][["date", "item", "pemakaian", "harga", "is_synthetic", "is_spike"]].copy()
    bocor["pemakaian"] = bocor["pemakaian"] * 10 + 500
    a = F.make_features(l, w, H, hol=hol)
    b = F.make_features(pd.concat([l, bocor]), w, H, hol=hol)
    pd.testing.assert_frame_equal(a, b, check_dtype=False)

def test_riwayat_28_hari_menyimpang_kecil(long, wide, fe, hol):
    """Riwayat pendek mengubah batas cap lonjakan -> nilai fitur berbasis nilai bisa sedikit berbeda.
    Kolom bebas-cap harus identik; tot_roll_28 harus dekat. Karena itu kontrak meminta riwayat penuh sejak 1 Mei."""
    bebas = ["dayofweek", "is_weekend", "day_of_month", "week_of_month", "is_awal_bulan", "is_akhir_bulan", "dow_sin",
             "dow_cos", "t_index", "is_libur_nasional", "is_h_min1_libur", "npel_lag_1", "npel_roll_7", "lag1_synthetic",
             "lag7_synthetic", "win7_has_synthetic", "win28_syn_share", "win7_has_spike", "item_id", "harga"]
    for H in ["2026-08-17", "2026-09-15", "2026-10-10"]:
        l, w = _hist(long, wide, H, days=28)
        got = F.make_features(l, w, H, harga_target=_harga(fe, H), hol=hol)
        exp = fe[fe["date"] == H]
        _cmp(got, exp, bebas)
        g = got.set_index("item")["tot_roll_28"].iloc[0]; e = exp.set_index("item")["tot_roll_28"].iloc[0]
        assert abs(g - e) / e < 0.02

def test_npel_null_tidak_error(long, wide, hol):
    H = "2026-09-15"
    l, w = _hist(long, wide, H)
    w = w.copy(); w["n_pelanggan_online"] = np.nan
    got = F.make_features(l, w, H, hol=hol)
    assert got["npel_lag_1"].isna().all() and got["npel_roll_7"].isna().all()
    assert got["tot_lag_1"].notna().all()

def test_data_kurang(long, wide, hol):
    H = "2026-09-15"
    l, w = _hist(long, wide, H)
    with pytest.raises(F.DataKurang) as e:
        F.make_features(l[l["item"] != "tahu"], w, H, hol=hol)
    assert e.value.detail["kode"] == "DATA_KURANG" and e.value.detail["menu_kurang"] == ["tahu"]
    with pytest.raises(F.DataKurang):
        F.make_features(l[l["date"] != pd.Timestamp("2026-09-10")], w, H, hol=hol)      # lubang tanggal
    l2, w2 = _hist(long, wide, H, days=20)
    with pytest.raises(F.DataKurang):
        F.make_features(l2, w2, H, hol=hol)                                              # < 28 hari

def test_align_to_meta(long, wide, hol):
    H = "2026-09-15"
    l, w = _hist(long, wide, H)
    got = F.make_features(l, w, H, hol=hol)
    assert list(F.align_to_meta(got, F.FEATS[::-1]).columns) == F.FEATS[::-1]
    with pytest.raises(KeyError):
        F.align_to_meta(got, F.FEATS + ["tidak_ada"])
