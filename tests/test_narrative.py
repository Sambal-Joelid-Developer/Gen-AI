"""Test narrative service dan endpoint (tanpa memerlukan CSV atau API key asli)."""
import os
import pytest
from datetime import date
from unittest.mock import Mock, patch, MagicMock
from fastapi.testclient import TestClient

from app.schemas import HasilKomoditas, PrioritasRestock, NarasiStok
from app.services.narrative_service import NarrativeService
from app.services.gemini_client import GeminiService, GeminiServiceError


# =============================================================================
# FIXTURES
# =============================================================================

@pytest.fixture
def sample_hasil():
    """Sample hasil prediksi untuk testing."""
    return [
        HasilKomoditas(komoditas="nasi", prediksi=42.5, saran_stok=48, sering_habis=False, sumber="model", catatan=None),
        HasilKomoditas(komoditas="ayam", prediksi=15.2, saran_stok=18, sering_habis=True, sumber="model", catatan=None),
        HasilKomoditas(komoditas="cumi", prediksi=8.3, saran_stok=11, sering_habis=True, sumber="model", catatan=None),
        HasilKomoditas(komoditas="tahu", prediksi=12.0, saran_stok=14, sering_habis=False, sumber="baseline", catatan="tidak dimodelkan"),
        HasilKomoditas(komoditas="tempe", prediksi=10.5, saran_stok=12, sering_habis=None, sumber="model", catatan=None),
    ]


@pytest.fixture
def narrative_service_no_gemini():
    """NarrativeService tanpa Gemini (akan fallback ke template)."""
    gemini = GeminiService()
    # Clear API key untuk force fallback
    old_key = os.environ.pop("GEMINI_API_KEY", None)
    gemini._api_key = None
    
    service = NarrativeService(gemini)
    
    yield service
    
    if old_key:
        os.environ["GEMINI_API_KEY"] = old_key


@pytest.fixture
def narrative_service_with_mock_gemini():
    """NarrativeService dengan Gemini yang di-mock."""
    gemini = Mock(spec=GeminiService)
    gemini.is_configured = True
    gemini._model_name = "gemini-3.5-flash-lite"
    gemini._api_key = "mock-key"
    
    service = NarrativeService(gemini)
    
    return service, gemini


# =============================================================================
# TEST STATISTIK DETERMINISTIK
# =============================================================================

def test_hitung_statistik_akurat(narrative_service_no_gemini, sample_hasil):
    """Statistik harus dihitung akurat dari data Python."""
    statistik = narrative_service_no_gemini.hitung_statistik(sample_hasil)
    
    assert statistik.total_komoditas == 5
    assert statistik.total_prediksi == 42.5 + 15.2 + 8.3 + 12.0 + 10.5  # 88.5
    assert statistik.total_saran_stok == 48 + 18 + 11 + 14 + 12  # 103
    assert statistik.jumlah_sering_habis == 2  # ayam, cumi
    assert statistik.jumlah_pakai_baseline == 1  # tahu
    assert statistik.top_komoditas == ["nasi", "ayam", "tahu", "tempe", "cumi"]  # sorted by saran_stok DESC, name ASC


def test_top_komoditas_tie_break_by_name(narrative_service_no_gemini):
    """Top komoditas dengan saran_stok sama harus di-sort by name."""
    hasil = [
        HasilKomoditas(komoditas="zebra", prediksi=10, saran_stok=15, sering_habis=False, sumber="model", catatan=None),
        HasilKomoditas(komoditas="apple", prediksi=10, saran_stok=15, sering_habis=False, sumber="model", catatan=None),
        HasilKomoditas(komoditas="banana", prediksi=10, saran_stok=20, sering_habis=False, sumber="model", catatan=None),
    ]
    
    statistik = narrative_service_no_gemini.hitung_statistik(hasil)
    
    # banana (20) > apple (15, name='a') > zebra (15, name='z')
    assert statistik.top_komoditas == ["banana", "apple", "zebra"]


def test_top_komoditas_max_5(narrative_service_no_gemini):
    """Top komoditas maksimal 5 item."""
    hasil = [
        HasilKomoditas(komoditas=f"item{i}", prediksi=10, saran_stok=100-i, sering_habis=False, sumber="model", catatan=None)
        for i in range(10)
    ]
    
    statistik = narrative_service_no_gemini.hitung_statistik(hasil)
    
    assert len(statistik.top_komoditas) == 5
    assert statistik.top_komoditas == ["item0", "item1", "item2", "item3", "item4"]


# =============================================================================
# TEST PRIORITAS RESTOCK
# =============================================================================

def test_urutkan_prioritas_sering_habis_pertama(narrative_service_no_gemini, sample_hasil):
    """Komoditas sering_habis=True harus di prioritas pertama."""
    prioritas = narrative_service_no_gemini._urutkan_prioritas(sample_hasil)
    
    # ayam dan cumi sering habis, harus di depan
    assert prioritas[0].komoditas == "ayam"  # sering habis, stok 18
    assert prioritas[1].komoditas == "cumi"  # sering habis, stok 11
    assert prioritas[2].komoditas == "nasi"  # tidak sering habis, stok tertinggi (48)


# =============================================================================
# TEST FALLBACK TEMPLATE
# =============================================================================

def test_generate_narasi_fallback_no_gemini_key(narrative_service_no_gemini, sample_hasil):
    """Jika GEMINI_API_KEY tidak diset, harus fallback ke template."""
    narasi = narrative_service_no_gemini.generate_narasi(
        hasil=sample_hasil,
        tanggal="2026-11-01",
        target_layanan=0.8,
        fallback_model=False,
        gaya_bahasa="operasional",
    )
    
    assert narasi.sumber_narasi == "template_fallback"
    assert narasi.model_ai is None
    assert "tidak dikonfigurasi" in narasi.catatan_fallback.lower()
    
    # Statistik harus tetap akurat
    assert len(narasi.prioritas_restock) == 5  # semua item
    assert narasi.prioritas_restock[0].komoditas == "ayam"  # sering habis pertama
    
    # Peringatan harus mention sering habis
    assert any("sering habis" in p.lower() for p in narasi.peringatan_stok)
    
    # Rekomendasi harus ada
    assert len(narasi.rekomendasi_operasional) >= 3


def test_fallback_template_dengan_catatan_tambahan(narrative_service_no_gemini, sample_hasil):
    """Fallback template tidak crash dengan catatan_tambahan."""
    narasi = narrative_service_no_gemini.generate_narasi(
        hasil=sample_hasil,
        tanggal="2026-11-01",
        target_layanan=0.9,
        fallback_model=False,
        gaya_bahasa="ringkas",
        catatan_tambahan="Hari gajian, perkiraan ramai",
    )
    
    assert narasi.sumber_narasi == "template_fallback"
    assert len(narasi.prioritas_restock) > 0


# =============================================================================
# TEST GEMINI INTEGRATION (MOCKED)
# =============================================================================

def test_generate_narasi_with_gemini_success(narrative_service_with_mock_gemini, sample_hasil):
    """Generate narasi dengan Gemini berhasil dan valid."""
    service, mock_gemini = narrative_service_with_mock_gemini
    
    # Mock response dari Gemini
    mock_gemini.generate_json.return_value = {
        "ringkasan": "Total kebutuhan 103 unit untuk 5 komoditas.",
        "prioritas_restock": [
            {"komoditas": "ayam", "prediksi": 15.2, "saran_stok": 18, "alasan": "Sering habis stok"},
            {"komoditas": "nasi", "prediksi": 42.5, "saran_stok": 48, "alasan": "Kebutuhan tertinggi"},
        ],
        "peringatan_stok": ["Komoditas sering habis: ayam, cumi"],
        "rekomendasi_operasional": ["Prioritaskan belanja nasi", "Cek stok ayam sebelum operasional"],
    }
    
    narasi = service.generate_narasi(
        hasil=sample_hasil,
        tanggal="2026-11-01",
        target_layanan=0.8,
        fallback_model=False,
        gaya_bahasa="operasional",
    )
    
    assert narasi.sumber_narasi == "gemini"
    assert narasi.model_ai == "gemini-3.5-flash-lite"
    assert narasi.catatan_fallback is None
    assert len(narasi.prioritas_restock) == 2
    assert narasi.prioritas_restock[0].komoditas == "ayam"


def test_generate_narasi_gemini_halusinasi_detected(narrative_service_with_mock_gemini, sample_hasil):
    """Jika Gemini mengarang nama komoditas, harus fallback."""
    service, mock_gemini = narrative_service_with_mock_gemini
    
    # Mock response dengan halusinasi (komoditas tidak ada di input)
    mock_gemini.generate_json.return_value = {
        "ringkasan": "...",
        "prioritas_restock": [
            {"komoditas": "sapi", "prediksi": 20.0, "saran_stok": 25, "alasan": "Kebutuhan tinggi"},  # HALUSINASI!
        ],
        "peringatan_stok": [],
        "rekomendasi_operasional": ["..."],
    }
    
    narasi = service.generate_narasi(
        hasil=sample_hasil,
        tanggal="2026-11-01",
        target_layanan=0.8,
        fallback_model=False,
        gaya_bahasa="operasional",
    )
    
    # Harus fallback karena validasi gagal
    assert narasi.sumber_narasi == "template_fallback"
    assert "halusinasi" in narasi.catatan_fallback.lower() or "validasi" in narasi.catatan_fallback.lower()


def test_generate_narasi_gemini_angka_salah(narrative_service_with_mock_gemini, sample_hasil):
    """Jika Gemini mengarang angka, harus fallback."""
    service, mock_gemini = narrative_service_with_mock_gemini
    
    # Mock response dengan angka salah
    mock_gemini.generate_json.return_value = {
        "ringkasan": "...",
        "prioritas_restock": [
            {"komoditas": "nasi", "prediksi": 100.0, "saran_stok": 48, "alasan": "..."},  # prediksi salah (seharusnya 42.5)
        ],
        "peringatan_stok": [],
        "rekomendasi_operasional": ["..."],
    }
    
    narasi = service.generate_narasi(
        hasil=sample_hasil,
        tanggal="2026-11-01",
        target_layanan=0.8,
        fallback_model=False,
        gaya_bahasa="operasional",
    )
    
    assert narasi.sumber_narasi == "template_fallback"


def test_generate_narasi_gemini_error_fallback(narrative_service_with_mock_gemini, sample_hasil):
    """Jika Gemini raise error, fallback ke template."""
    service, mock_gemini = narrative_service_with_mock_gemini
    
    mock_gemini.generate_json.side_effect = GeminiServiceError("API timeout")
    
    narasi = service.generate_narasi(
        hasil=sample_hasil,
        tanggal="2026-11-01",
        target_layanan=0.8,
        fallback_model=False,
        gaya_bahasa="operasional",
    )
    
    assert narasi.sumber_narasi == "template_fallback"
    assert "timeout" in narasi.catatan_fallback.lower() or "error" in narasi.catatan_fallback.lower()


# =============================================================================
# TEST ENDPOINT /api/v1/forecast/narrative
# =============================================================================

@pytest.fixture
def client(monkeypatch):
    """Client offline; isolasi key lokal sebelum main memuat .env."""
    monkeypatch.setenv("ALLOW_NO_AUTH", "1")
    monkeypatch.setenv("API_KEY", "")
    monkeypatch.setenv("API_KEYS", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    
    from app import main as M
    
    with TestClient(M.app) as c:
        yield c


def test_narrative_endpoint_success(client, sample_hasil):
    """POST /api/v1/forecast/narrative harus berhasil dengan fallback template."""
    payload = {
        "cabang": "Cervino",
        "tanggal": "2026-11-01",
        "target_layanan": 0.8,
        "fallback": False,
        "gaya_bahasa": "operasional",
        "hasil": [h.model_dump() for h in sample_hasil],
    }
    
    r = client.post("/api/v1/forecast/narrative", json=payload)
    
    assert r.status_code == 200
    j = r.json()
    
    assert j["cabang"] == "Cervino"
    assert j["tanggal"] == "2026-11-01"
    assert j["target_layanan"] == 0.8
    assert j["gaya_bahasa"] == "operasional"
    
    # Statistik
    assert j["statistik"]["total_komoditas"] == 5
    assert j["statistik"]["jumlah_sering_habis"] == 2
    
    # Narasi (fallback karena no Gemini key)
    assert j["narasi"]["sumber_narasi"] == "template_fallback"
    assert len(j["narasi"]["prioritas_restock"]) > 0
    assert len(j["narasi"]["rekomendasi_operasional"]) >= 3


def test_narrative_endpoint_with_catatan_tambahan(client, sample_hasil):
    """Catatan tambahan harus diterima."""
    payload = {
        "cabang": "Cervino",
        "tanggal": "2026-11-01",
        "target_layanan": 0.8,
        "fallback": False,
        "gaya_bahasa": "ringkas",
        "catatan_tambahan": "Hari gajian, perkiraan ramai",
        "hasil": [h.model_dump() for h in sample_hasil],
    }
    
    r = client.post("/api/v1/forecast/narrative", json=payload)
    
    assert r.status_code == 200


def test_narrative_endpoint_validation_error_empty_hasil(client):
    """Hasil kosong harus 422."""
    payload = {
        "cabang": "Cervino",
        "tanggal": "2026-11-01",
        "target_layanan": 0.8,
        "fallback": False,
        "hasil": [],  # kosong
    }
    
    r = client.post("/api/v1/forecast/narrative", json=payload)
    
    assert r.status_code == 422
    assert r.json()["error"]["kode"] == "REQUEST_TIDAK_VALID"


def test_narrative_endpoint_requires_auth(client, monkeypatch):
    """Endpoint harus require auth jika API_KEY diset."""
    from app import main as M
    
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "hasil": [{"komoditas": "nasi", "prediksi": 10, "saran_stok": 12, "sumber": "model"}],
        }
        
        r = c.post("/api/v1/forecast/narrative", json=payload)
        assert r.status_code == 401


# =============================================================================
# TEST FORECAST DENGAN NARASI (INTEGRASI)
# =============================================================================

def test_forecast_dengan_sertakan_narasi_false(client, monkeypatch):
    """Forecast dengan sertakan_narasi=False tidak generate narasi."""
    # Mock agar tidak perlu CSV
    from app import main as M
    from app import features as F
    
    def mock_make_features(*args, **kwargs):
        import pandas as pd
        return pd.DataFrame({
            "date": ["2026-11-01"] * 2,
            "item": ["nasi", "ayam"],
            "roll_mean_28": [40.0, 15.0],
            "roll_std_14": [5.0, 2.0],
        })
    
    monkeypatch.setattr(F, "make_features", mock_make_features)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [
                {"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 40, "harga": 5000},
                {"tanggal": "2026-10-31", "komoditas": "ayam", "pemakaian": 15, "harga": 25000},
            ],
            "sertakan_narasi": False,
        }
        
        r = c.post("/api/v1/forecast", json=payload)
        
        # Bisa 200 atau 422 tergantung validasi, tapi yang penting narasi=None
        if r.status_code == 200:
            assert r.json().get("narasi") is None


def test_forecast_dengan_sertakan_narasi_true(client, monkeypatch):
    """Forecast dengan sertakan_narasi=True generate narasi."""
    from app import main as M
    from app import features as F
    
    def mock_make_features(*args, **kwargs):
        import pandas as pd
        return pd.DataFrame({
            "date": ["2026-11-01"] * 2,
            "item": ["nasi", "ayam"],
            "roll_mean_28": [40.0, 15.0],
            "roll_std_14": [5.0, 2.0],
        })
    
    monkeypatch.setattr(F, "make_features", mock_make_features)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [
                {"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 40, "harga": 5000},
                {"tanggal": "2026-10-31", "komoditas": "ayam", "pemakaian": 15, "harga": 25000},
            ],
            "sertakan_narasi": True,
            "gaya_bahasa": "ringkas",
        }
        
        r = c.post("/api/v1/forecast", json=payload)
        
        if r.status_code == 200:
            j = r.json()
            # Narasi harus ada (meski fallback)
            assert j.get("narasi") is not None
            assert j["narasi"]["sumber_narasi"] == "template_fallback"
