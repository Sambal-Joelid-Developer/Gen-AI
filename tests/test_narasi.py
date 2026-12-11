from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app import narasi as N
from app.main import app

BODY = {"cabang": "Cervino", "tanggal": "2026-12-11", "versi_model": "x",
        "hasil": [{"komoditas": "ayam", "prediksi": 20.4, "saran_stok": 25,
                   "sering_habis": True, "sumber": "model"}]}
H = {"X-API-Key": "tes"}


def post(monkeypatch, headers=H, gemini_key=None):
    monkeypatch.setenv("API_KEY", "tes")
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    if gemini_key:
        monkeypatch.setenv("GEMINI_API_KEY", gemini_key)
    else:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return TestClient(app).post("/api/v1/narasi", json=BODY, headers=headers)


def test_wajib_api_key(monkeypatch):
    assert post(monkeypatch, headers={}).status_code == 401


def test_template_tanpa_key_gemini(monkeypatch):
    r = post(monkeypatch)
    assert r.status_code == 200 and r.json()["sumber"] == "template"
    assert "ayam (25)" in r.json()["rekomendasi"][0]


def test_gemini_gagal_pakai_template(monkeypatch):
    def gagal(*_):
        raise TimeoutError()
    monkeypatch.setattr(N, "_gemini", gagal)
    assert post(monkeypatch, gemini_key="palsu").json()["sumber"] == "template"


def test_kontrak_datar_dan_forecast_utuh(monkeypatch):
    monkeypatch.setenv("API_KEY", "tes")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    body = {**BODY, "target_layanan": 0.8, "fallback": False,
            "alasan_fallback": None, "narasi": None}
    r = TestClient(app).post("/api/v1/narasi", json=body, headers=H)
    assert r.status_code == 200
    assert set(r.json()) == {"cabang", "tanggal", "ringkasan", "rekomendasi", "sumber", "model"}
    assert r.json()["model"] is None
    assert r.json()["cabang"] == BODY["cabang"]
    assert r.json()["tanggal"] == BODY["tanggal"]


@pytest.mark.parametrize("field,value", [("hasil", []), ("hasil", BODY["hasil"] * 101),
                                        ("cabang", "x" * 51), ("tanggal", "bukan-tanggal")])
def test_validasi_kontrak_lama(monkeypatch, field, value):
    monkeypatch.setenv("API_KEY", "tes")
    body = {**BODY, field: value}
    r = TestClient(app).post("/api/v1/narasi", json=body, headers=H)
    assert r.status_code == 422
    assert r.json()["error"]["kode"] == "REQUEST_TIDAK_VALID"


def test_batas_100_item_diterima(monkeypatch):
    monkeypatch.setenv("API_KEY", "tes")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = TestClient(app).post("/api/v1/narasi", json={**BODY, "hasil": BODY["hasil"] * 100}, headers=H)
    assert r.status_code == 200


def test_multi_key_dan_auth_belum_dikonfigurasi(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("API_KEYS", "express:team-key,qa:qa-key")
    client = TestClient(app)
    for key in ("team-key", "qa-key"):
        assert client.post("/api/v1/narasi", json=BODY, headers={"X-API-Key": key}).status_code == 200
    assert client.post("/api/v1/narasi", json=BODY, headers=H).status_code == 401
    monkeypatch.delenv("API_KEYS")
    r = client.post("/api/v1/narasi", json=BODY, headers=H)
    assert r.status_code == 503
    assert r.json()["error"]["kode"] == "AUTH_BELUM_DIKONFIGURASI"


def test_gemini_sukses_tetap_kontrak_lama(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "model-uji")
    monkeypatch.setattr(N, "_gemini", lambda *_: N.Narasi(
        ringkasan="Siapkan ayam.", rekomendasi=["Siapkan stok ayam 25."]))
    r = post(monkeypatch, gemini_key="palsu")
    assert r.status_code == 200
    assert r.json()["sumber"] == "gemini"
    assert r.json()["model"] == "model-uji"


def test_narrative_tetap_bertingkat_dan_ketat(monkeypatch):
    monkeypatch.setenv("API_KEY", "tes")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client = TestClient(app)
    body = deepcopy(BODY)
    body.pop("versi_model")
    r = client.post("/api/v1/forecast/narrative", json=body, headers=H)
    assert r.status_code == 200
    assert "statistik" in r.json() and "narasi" in r.json()
    assert r.json()["narasi"]["sumber_narasi"] == "template_fallback"
    r = client.post("/api/v1/forecast/narrative", json=BODY, headers=H)
    assert r.status_code == 422
