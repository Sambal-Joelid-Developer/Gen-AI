from fastapi.testclient import TestClient

from app import narasi as N
from app.main import app

BODY = {"cabang": "Cervino", "tanggal": "2026-12-11", "versi_model": "x",
        "hasil": [{"komoditas": "ayam", "prediksi": 20.4, "saran_stok": 25,
                   "sering_habis": True, "sumber": "model"}]}
H = {"X-API-Key": "tes"}


def post(monkeypatch, headers=H, gemini_key=None):
    monkeypatch.setenv("API_KEY", "tes")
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
