"""Test shortcut intent untuk mengurangi panggilan Gemini pada pola jelas."""
from unittest.mock import Mock, patch

import pytest

from app.services.intent_service import IntentService


@pytest.fixture
def service():
    with patch("app.services.intent_service.GeminiService") as mock_class:
        mock_gemini = Mock()
        mock_gemini.is_configured = True
        mock_gemini.generate_json.return_value = {
            "intent": "tanya_menu",
            "confidence": 0.75,
            "entitas": {"komoditas": [], "pesanan": [], "cabang": None, "tanggal": None},
            "butuh_handoff_admin": False
        }
        mock_class.return_value = mock_gemini
        yield IntentService(mock_gemini)


@pytest.mark.parametrize("pesan,expected_intent", [
    ("Halo", "sapaan"),
    ("Selamat pagi", "sapaan"),
    ("Hai, terima kasih", "sapaan"),
    ("Halo selamat siang", "sapaan"),
    ("Hi", "sapaan"),
])
def test_shortcut_sapaan(service, pesan, expected_intent):
    """Shortcut aktif untuk sapaan murni."""
    result = service.classify(pesan, izinkan_shortcut=True)
    assert result["intent"] == expected_intent
    assert result["confidence"] >= 0.85


@pytest.mark.parametrize("pesan,komoditas", [
    ("Mau pesan 2 ayam dan 1 nasi", ["ayam", "nasi"]),
    ("Pesan 3 lele", ["lele"]),
    ("Beli ayam 2 porsi", ["ayam"]),
])
def test_shortcut_pemesanan(service, pesan, komoditas):
    """Shortcut aktif untuk pemesanan tegas."""
    result = service.classify(pesan, izinkan_shortcut=True)
    assert result["intent"] == "pemesanan"
    assert result["confidence"] >= 0.85
    assert set(result["entitas"]["komoditas"]) == set(komoditas)
    assert all(item["jumlah"] > 0 for item in result["entitas"]["pesanan"])


@pytest.mark.parametrize("pesan,komoditas", [
    ("Prediksi stok ayam besok", ["ayam"]),
    ("Berapa restock untuk nasi dan lele", ["nasi", "lele"]),
    ("Forecast ayam hari ini", ["ayam"]),
])
def test_shortcut_prediksi(service, pesan, komoditas):
    """Shortcut aktif untuk permintaan prediksi eksplisit."""
    result = service.classify(pesan, izinkan_shortcut=True)
    assert result["intent"] == "tanya_stok_prediksi"
    assert result["confidence"] >= 0.85
    assert set(result["entitas"]["komoditas"]) == set(komoditas)


@pytest.mark.parametrize("pesan", [
    "Mau pesan ayam tapi kalau habis ganti lele",
    "Ayam ada tidak? Kalau tidak ada nasi juga boleh",
    "Pesan ayam atau nasi",
    "Halo, mau tanya harga ayam dulu",
    "Ayam berapa harganya?",
    "Ada menu apa?",
])
def test_no_shortcut_ambiguous(service, pesan):
    """Shortcut tidak aktif untuk pesan ambigu."""
    with patch.object(service.gemini, "generate_json") as mock_gemini:
        mock_gemini.return_value = {
            "intent": "tanya_menu",
            "confidence": 0.75,
            "entitas": {"komoditas": [], "pesanan": [], "cabang": None, "tanggal": None},
            "butuh_handoff_admin": False
        }
        result = service.classify(pesan, izinkan_shortcut=True)
        # Harus memanggil Gemini karena ambigu
        assert mock_gemini.called


def test_shortcut_disabled(service):
    """Shortcut dinonaktifkan saat izinkan_shortcut=False."""
    with patch.object(service.gemini, "generate_json") as mock_gemini:
        mock_gemini.return_value = {
            "intent": "sapaan",
            "confidence": 0.65,
            "entitas": {"komoditas": [], "pesanan": [], "cabang": None, "tanggal": None},
            "butuh_handoff_admin": False
        }
        result = service.classify("Halo", izinkan_shortcut=False)
        # Harus memanggil Gemini walau pola jelas
        assert mock_gemini.called
        assert result["confidence"] == 0.65


def test_handoff_bypasses_shortcut(service):
    """Handoff keras tetap melewati klasifikasi Gemini."""
    result = service.classify("Komplain! Makanan dingin dan telat 2 jam!", izinkan_shortcut=True)
    assert result["intent"] == "keluhan_atau_handoff"
    assert result["butuh_handoff_admin"] is True
