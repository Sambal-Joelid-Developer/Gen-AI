"""Uji API end-to-end. Butuh models/ (meta.json + joblib) dan data master (CERVINO_DATA_DIR)."""
import os
from pathlib import Path
import numpy as np, pandas as pd, pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
MODELS = Path(os.environ.get("CERVINO_MODEL_DIR", ROOT / "models"))
DATA = Path(os.environ.get("CERVINO_DATA_DIR", Path(__file__).parent / "data"))
pytestmark = pytest.mark.skipif(not (MODELS / "meta.json").exists(), reason="models/ belum ada")

os.environ["CERVINO_MODEL_DIR"] = str(MODELS)
from app import main as M            # noqa: E402
from app import features as F        # noqa: E402


@pytest.fixture(autouse=True)
def _auth_default(monkeypatch):
    monkeypatch.setenv("ALLOW_NO_AUTH", "1")
    monkeypatch.delenv("API_KEY", raising=False)


@pytest.fixture(scope="module")
def client():
    with TestClient(M.app) as c:
        yield c

@pytest.fixture(scope="module")
def data():
    long = pd.read_csv(DATA / "master_cervino_long.csv", parse_dates=["date"])
    wide = pd.read_csv(DATA / "master_cervino_wide.csv", parse_dates=["date"])
    fe = pd.read_csv(DATA / "fe_cervino_long.csv", parse_dates=["date"])
    if "outlier_cap" in long: long = long.rename(columns={"outlier_cap": "is_spike"})
    if "n_pel_imputed" not in wide: wide["n_pel_imputed"] = wide["is_synthetic"]
    return long, wide, fe

def payload(data, H, **extra):
    long, wide, fe = data
    H = pd.Timestamp(H)
    l = long[long["date"] < H]; w = wide[wide["date"] < H]
    harga = fe[fe["date"] == H].set_index("item")["harga"].to_dict() if (fe["date"] == H).any() else None
    body = {"cabang": "Cervino", "tanggal": str(H.date()),
            "riwayat_komoditas": [{"tanggal": str(r.date.date()), "komoditas": r.item, "pemakaian": float(r.pemakaian),
                                   "harga": float(r.harga), "is_synthetic": int(r.is_synthetic), "is_spike": int(r.is_spike)}
                                  for r in l.itertuples()],
            "riwayat_harian": [{"tanggal": str(r.date.date()),
                                "pelanggan_online": None if r.n_pel_imputed == 1 or pd.isna(r.n_pelanggan_online) else float(r.n_pelanggan_online)}
                               for r in w.itertuples()]}
    if harga: body["harga"] = harga
    body.update(extra)
    return body

H = "2026-10-31"

def test_health(client):
    r = client.get("/health"); j = r.json()
    assert r.status_code == 200 and j["status"] == "ok" and j["jumlah_fitur"] == 41 and len(j["komponen"]) == 3

def test_forecast_sama_dengan_model_pada_fitur_vlaura(client, data):
    long, wide, fe = data
    r = client.post("/api/v1/forecast", json=payload(data, H)); assert r.status_code == 200, r.text
    j = r.json(); assert not j["fallback"] and len(j["hasil"]) == 30 and j["versi_model"] == "v2"
    p = M.STATE["predictor"]
    exp = p.predict(fe[fe["date"] == H].sort_values("item_id"), 0.8).set_index("item")
    got = pd.DataFrame(j["hasil"]).set_index("komoditas")
    pd.testing.assert_series_equal(got["prediksi"], exp["prediksi"], check_names=False, atol=1e-9)
    assert (got["saran_stok"] == exp["saran_stok"]).all()

def test_saran_valid_dan_q90_lebih_besar(client, data):
    a = pd.DataFrame(client.post("/api/v1/forecast", json=payload(data, H)).json()["hasil"]).set_index("komoditas")
    b = pd.DataFrame(client.post("/api/v1/forecast", json=payload(data, H, target_layanan=0.9)).json()["hasil"]).set_index("komoditas")
    assert (a["saran_stok"] >= np.ceil(a["prediksi"])).all() and (a["prediksi"] >= 0).all()
    assert b["saran_stok"].sum() > a["saran_stok"].sum()

def test_komoditas_dikeluarkan_memakai_median28(client, data):
    fe = data[2]
    got = pd.DataFrame(client.post("/api/v1/forecast", json=payload(data, H)).json()["hasil"]).set_index("komoditas")
    for it in ("the_tawar", "badak"):
        assert got.loc[it, "sumber"] == "baseline"
        assert got.loc[it, "prediksi"] == pytest.approx(round(float(fe[(fe.date == H) & (fe.item == it)].roll_med_28.iloc[0]), 2))
    assert (got.drop(["the_tawar", "badak"])["sumber"] == "model").all()

def test_tanggal_setelah_data_terakhir(client, data):
    r = client.post("/api/v1/forecast", json=payload(data, "2026-11-01"))
    assert r.status_code == 200 and not r.json()["fallback"]

def test_cabang_lain_422(client, data):
    r = client.post("/api/v1/forecast", json=payload(data, H, cabang="Tebet"))
    assert r.status_code == 422 and r.json()["error"]["kode"] == "DATA_KURANG"

def test_menu_kurang_422(client, data):
    b = payload(data, H); b["riwayat_komoditas"] = [x for x in b["riwayat_komoditas"] if x["komoditas"] != "tahu"]
    r = client.post("/api/v1/forecast", json=b)
    assert r.status_code == 422 and r.json()["error"]["menu_kurang"] == ["tahu"]

def test_riwayat_kurang_dari_28_hari_422(client, data):
    b = payload(data, H); b["riwayat_komoditas"] = [x for x in b["riwayat_komoditas"] if x["tanggal"] >= "2026-10-15"]
    assert client.post("/api/v1/forecast", json=b).status_code == 422

def test_request_tidak_valid(client, data):
    r = client.post("/api/v1/forecast", json=payload(data, H, target_layanan=0.5))
    assert r.status_code == 422 and r.json()["error"]["kode"] == "REQUEST_TIDAK_VALID"
    assert client.post("/api/v1/forecast", json={"cabang": "Cervino"}).status_code == 422

def test_fallback_bila_model_error(client, data, monkeypatch):
    fe = data[2]
    def boom(*a, **k): raise RuntimeError("model rusak")
    monkeypatch.setattr(M.STATE["predictor"], "predict", boom)
    r = client.post("/api/v1/forecast", json=payload(data, H)); j = r.json()
    assert r.status_code == 200 and j["fallback"] and "model rusak" in j["alasan_fallback"]
    got = pd.DataFrame(j["hasil"]).set_index("komoditas")
    assert (got["sumber"] == "baseline").all()
    exp = fe[fe.date == H].set_index("item")["roll_mean_28"].round(2)
    pd.testing.assert_series_equal(got["prediksi"], exp.reindex(got.index), check_names=False, atol=1e-9)

def test_sering_habis(client, data):
    j = client.post("/api/v1/forecast", json=payload(data, H, hari_habis_14={"tahu": 5, "ayam": 1})).json()
    g = {x["komoditas"]: x["sering_habis"] for x in j["hasil"]}
    assert g["tahu"] is True and g["ayam"] is False and g["lele"] is None

def test_pelanggan_online_kosong_tetap_jalan(client, data):
    b = payload(data, H); b["riwayat_harian"] = []
    r = client.post("/api/v1/forecast", json=b)
    assert r.status_code == 200 and not r.json()["fallback"]

def test_auth_tanpa_header_401(client, data, monkeypatch):
    monkeypatch.setenv("API_KEY", "kunci-uji-cervino")
    r = client.post("/api/v1/forecast", json=payload(data, H))
    assert r.status_code == 401
    assert r.json() == {"error": {"kode": "TIDAK_BERWENANG", "pesan": "API key tidak valid."}}


def test_auth_header_salah_401(client, data, monkeypatch):
    monkeypatch.setenv("API_KEY", "kunci-uji-cervino")
    r = client.post("/api/v1/forecast", json=payload(data, H), headers={"X-API-Key": "salah"})
    assert r.status_code == 401
    assert r.json()["error"]["kode"] == "TIDAK_BERWENANG"


def test_auth_header_benar_200(client, data, monkeypatch):
    monkeypatch.setenv("API_KEY", "kunci-uji-cervino")
    r = client.post("/api/v1/forecast", json=payload(data, H), headers={"X-API-Key": "kunci-uji-cervino"})
    assert r.status_code == 200 and not r.json()["fallback"]


def test_auth_belum_dikonfigurasi_503(client, data, monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    r = client.post("/api/v1/forecast", json=payload(data, H))
    assert r.status_code == 503
    assert r.json()["error"]["kode"] == "AUTH_BELUM_DIKONFIGURASI"


def test_health_tanpa_header_tetap_200(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "kunci-uji-cervino")
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_auth_header_non_ascii_401(client, data, monkeypatch):
    monkeypatch.setenv("API_KEY", "kunci-uji-cervino")
    r = client.post(
        "/api/v1/forecast",
        json=payload(data, H),
        headers=[(b"x-api-key", "é-kunci".encode("latin-1"))],
    )
    assert r.status_code == 401
    assert r.json()["error"]["kode"] == "TIDAK_BERWENANG"


def test_model_tidak_dimuat_tetap_melayani(data, monkeypatch, tmp_path):
    monkeypatch.setattr(M, "MODEL_DIR", tmp_path)
    with TestClient(M.app) as c:
        assert c.get("/health").status_code == 503
        j = c.post("/api/v1/forecast", json=payload(data, H)).json()
        assert j["fallback"] and (pd.DataFrame(j["hasil"])["sumber"] == "baseline").all()
    M.STATE["predictor"], M.STATE["error"] = None, None
