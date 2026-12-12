"""Test chatbot: RAG, intent classification, dan chat orchestration."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.services.gemini_client import GeminiService, GeminiServiceError
from app.services.rag_service import RAGService
from app.services.intent_service import IntentService
from app.services.chatbot_service import ChatbotService
from app.schemas import HasilKomoditas


# ===== FIXTURES =====

@pytest.fixture
def knowledge_dir(tmp_path):
    """Create temporary knowledge directory dengan 3 JSON files."""
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    
    # menu_katalog.json (mini version)
    menu = [
        {
            "id": "menu_ayam",
            "judul": "Ayam Goreng",
            "kategori": "lauk",
            "konten": "Ayam goreng atau ayam sambal khas Sambal Joelid. Menu andalan utama.",
            "kata_kunci": ["ayam", "ayam goreng", "lauk"]
        },
        {
            "id": "menu_nasi",
            "judul": "Nasi Putih",
            "kategori": "pelengkap",
            "konten": "Nasi putih pulen sebagai makanan pokok.",
            "kata_kunci": ["nasi", "nasi putih"]
        },
        {
            "id": "menu_cumi",
            "judul": "Cumi Goreng",
            "kategori": "lauk",
            "konten": "Cumi-cumi goreng atau sambal. Sering habis stok karena populer.",
            "kata_kunci": ["cumi", "cumi-cumi", "seafood"]
        }
    ]
    (knowledge / "menu_katalog.json").write_text(json.dumps(menu, ensure_ascii=False, indent=2), encoding="utf-8")
    
    # outlet_faq.json
    faq = [
        {
            "id": "faq_lokasi",
            "judul": "Lokasi Outlet Cervino",
            "kategori": "outlet_info",
            "konten": "Sambal Joelid cabang Cervino berlokasi di [alamat].",
            "kata_kunci": ["lokasi", "alamat", "dimana"]
        },
        {
            "id": "faq_jam",
            "judul": "Jam Operasional",
            "kategori": "outlet_info",
            "konten": "Buka setiap hari 10:00 - 21:00.",
            "kata_kunci": ["jam buka", "jam tutup", "operasional"]
        }
    ]
    (knowledge / "outlet_faq.json").write_text(json.dumps(faq, ensure_ascii=False, indent=2), encoding="utf-8")
    
    # sop_stok_operasional.json
    sop = [
        {
            "id": "sop_sistem",
            "judul": "Cara Kerja Sistem Prediksi",
            "kategori": "ml_system",
            "konten": "Sistem prediksi menggunakan ensemble model LightGBM, Random Forest, dan Extra Trees.",
            "kata_kunci": ["prediksi", "model", "cara kerja"]
        }
    ]
    (knowledge / "sop_stok_operasional.json").write_text(json.dumps(sop, ensure_ascii=False, indent=2), encoding="utf-8")
    
    return str(knowledge)


@pytest.fixture
def rag_service(knowledge_dir):
    """RAG service dengan knowledge mini."""
    return RAGService(knowledge_dir)


@pytest.fixture
def mock_gemini():
    """Mock Gemini service."""
    mock = MagicMock(spec=GeminiService)
    mock.is_configured = False
    mock._model_name = "gemini-test"
    return mock


@pytest.fixture
def intent_service(mock_gemini):
    """Intent service dengan mock Gemini."""
    return IntentService(mock_gemini)


@pytest.fixture
def chatbot_service(mock_gemini, intent_service, rag_service):
    """Chatbot service lengkap."""
    return ChatbotService(mock_gemini, intent_service, rag_service)


# ===== TEST RAG SERVICE =====

def test_rag_service_load_documents(rag_service):
    """Test RAG service memuat dokumen dari knowledge dir."""
    assert rag_service.ready is True
    assert len(rag_service.documents) == 6  # 3 menu + 2 faq + 1 sop
    
    # Cek sumber file
    status = rag_service.status()
    assert status["ready"] is True
    assert status["jumlah_dokumen"] == 6
    assert "menu_katalog.json" in status["sumber_file"]
    assert "outlet_faq.json" in status["sumber_file"]


def test_rag_retrieve_menu(rag_service):
    """Test retrieve dokumen menu."""
    results = rag_service.retrieve("ayam goreng", top_k=3)
    
    assert len(results) > 0
    assert results[0]["id"] == "menu_ayam"
    assert results[0]["kategori"] == "lauk"
    assert "ayam" in results[0]["cuplikan"].lower()


def test_rag_retrieve_faq(rag_service):
    """Test retrieve FAQ outlet."""
    results = rag_service.retrieve("jam buka", top_k=2)
    
    assert len(results) > 0
    # Harus menemukan FAQ jam operasional
    ids = [r["id"] for r in results]
    assert "faq_jam" in ids


def test_rag_retrieve_with_filter_kategori(rag_service):
    """Test retrieve dengan filter kategori."""
    results = rag_service.retrieve("ayam", top_k=5, kategori="lauk")
    
    # Semua hasil harus kategori lauk
    for r in results:
        assert r["kategori"] == "lauk"


def test_rag_retrieve_empty_query(rag_service):
    """Test retrieve dengan query kosong."""
    results = rag_service.retrieve("", top_k=5)
    assert len(results) == 0


def test_rag_retrieve_with_min_score(rag_service):
    """Test retrieve dengan min_score threshold."""
    results = rag_service.retrieve("xyz_random_nonexistent", top_k=5, min_score=0.5)
    
    # Query tidak relevan, tidak ada hasil dengan skor >= 0.5
    assert len(results) == 0


def test_rag_retrieve_with_dokumen_tambahan(rag_service):
    """Test retrieve dengan dokumen live dari Express."""
    dokumen_live = [
        {
            "id": "live_promo",
            "judul": "Promo Hari Ini",
            "kategori": "live",
            "konten": "Diskon 20% untuk ayam goreng hari ini!"
        }
    ]
    
    results = rag_service.retrieve("ayam", top_k=5, dokumen_tambahan=dokumen_live)
    
    # Dokumen live harus di posisi pertama dengan skor 1.0
    assert results[0]["id"] == "live_promo"
    assert results[0]["skor"] == 1.0
    assert results[0]["sumber_file"] == "express_live"


def test_rag_service_not_ready_no_dir():
    """Test RAG service ketika knowledge dir tidak ada."""
    rag = RAGService("/path/yang/tidak/ada")
    assert rag.ready is False
    
    # Retrieve harus return empty
    results = rag.retrieve("test query")
    assert len(results) == 0


# ===== TEST INTENT SERVICE =====

def test_intent_sapaan(intent_service):
    """Test klasifikasi intent sapaan."""
    result = intent_service.classify("Halo, selamat pagi!")
    
    assert result["intent"] == "sapaan"
    assert result["confidence"] >= 0.3
    assert result["sumber_klasifikasi"] == "rule_based"
    assert result["butuh_handoff_admin"] is False


def test_intent_tanya_menu(intent_service):
    """Test klasifikasi intent tanya menu."""
    result = intent_service.classify("Menu apa saja yang tersedia?")
    
    assert result["intent"] == "tanya_menu"
    assert result["butuh_handoff_admin"] is False


def test_intent_pemesanan(intent_service):
    """Test klasifikasi intent pemesanan."""
    result = intent_service.classify("Mau pesan 2 ayam goreng dan 1 nasi")
    
    assert result["intent"] == "pemesanan"
    assert result["confidence"] >= 0.3
    
    # Harus ekstrak komoditas
    assert "ayam" in result["entitas"]["komoditas"]
    assert "nasi" in result["entitas"]["komoditas"]
    
    # Harus ekstrak pesanan dengan jumlah
    pesanan = result["entitas"]["pesanan"]
    assert len(pesanan) == 2
    assert any(p["komoditas"] == "ayam" and p["jumlah"] == 2 for p in pesanan)


def test_intent_tanya_stok_prediksi(intent_service):
    """Test klasifikasi intent tanya stok prediksi."""
    result = intent_service.classify("Berapa prediksi stok ayam besok?")
    
    assert result["intent"] == "tanya_stok_prediksi"
    assert "ayam" in result["entitas"]["komoditas"]


def test_intent_tanya_info_outlet(intent_service):
    """Test klasifikasi intent info outlet."""
    result = intent_service.classify("Lokasi outletnya dimana ya?")
    
    assert result["intent"] == "tanya_info_outlet"


def test_intent_keluhan_trigger_handoff(intent_service):
    """Test keluhan dengan trigger handoff keras."""
    result = intent_service.classify("Pesanan salah, minta refund!")
    
    assert result["intent"] == "keluhan_atau_handoff"
    assert result["butuh_handoff_admin"] is True
    assert result["alasan_handoff"] is not None
    assert "refund" in result["alasan_handoff"].lower()


def test_intent_extract_komoditas_fuzzy(intent_service):
    """Test ekstraksi komoditas dengan fuzzy matching."""
    result = intent_service.classify("Ada telur sama tempe?")
    
    # 'telur' harus match dengan 'telor' (alias)
    entitas = result["entitas"]["komoditas"]
    assert "telor" in entitas
    assert "tempe" in entitas


def test_intent_with_riwayat(intent_service):
    """Test klasifikasi dengan riwayat chat."""
    riwayat = [
        {"role": "user", "content": "Halo"},
        {"role": "assistant", "content": "Selamat datang!"},
        {"role": "user", "content": "Menu apa yang tersedia?"}
    ]
    
    result = intent_service.classify("Oke, pesan 2 dong", riwayat)
    
    # Context dari riwayat harus membantu klasifikasi
    assert result["intent"] in ["pemesanan", "tanya_menu"]


# ===== TEST CHATBOT SERVICE =====

def test_chatbot_sapaan(chatbot_service):
    """Test chatbot untuk sapaan."""
    req = {
        "pesan": "Halo, selamat pagi!",
        "mode": "pelanggan",
        "cabang": "Cervino",
        "riwayat_chat": [],
    }
    
    result = chatbot_service.chat(req)
    
    assert result["intent"] == "sapaan"
    assert result["butuh_handoff_admin"] is False
    assert result["sumber_jawaban"] in ["gemini_rag", "rag_fallback", "rule_based"]
    assert len(result["jawaban"]) > 0


def test_chatbot_tanya_menu_dengan_katalog(chatbot_service):
    """Test chatbot tanya menu dengan konteks katalog live."""
    req = {
        "pesan": "Menu apa saja yang tersedia?",
        "mode": "pelanggan",
        "cabang": "Cervino",
        "riwayat_chat": [],
        "konteks_katalog": [
            {"komoditas": "ayam", "harga": 25000, "tersedia": True},
            {"komoditas": "nasi", "harga": 5000, "tersedia": True},
            {"komoditas": "cumi", "harga": 30000, "tersedia": False}
        ],
    }
    
    result = chatbot_service.chat(req)
    
    assert result["intent"] == "tanya_menu"
    assert "ayam" in result["jawaban"].lower() or "25" in result["jawaban"]
    assert len(result["sumber_rag"]) > 0  # Harus retrieve dari knowledge base


def test_chatbot_tanya_stok_dengan_konteks_stok(chatbot_service):
    """Test chatbot tanya stok dengan konteks prediksi."""
    stok_items = [
        HasilKomoditas(
            komoditas="ayam",
            prediksi=50.5,
            saran_stok=55,
            sumber="model",
            sering_habis=False,
            catatan=None
        ),
        HasilKomoditas(
            komoditas="cumi",
            prediksi=20.2,
            saran_stok=25,
            sumber="model",
            sering_habis=True,
            catatan=None
        )
    ]
    
    req = {
        "pesan": "Prediksi stok ayam dan cumi untuk besok?",
        "mode": "operasional",
        "cabang": "Cervino",
        "riwayat_chat": [],
        "konteks_stok": stok_items,
    }
    
    result = chatbot_service.chat(req)
    
    assert result["intent"] == "tanya_stok_prediksi"
    # Jawaban harus menyebut angka prediksi
    assert "ayam" in result["jawaban"].lower()
    assert "cumi" in result["jawaban"].lower()


def test_chatbot_keluhan_auto_handoff(chatbot_service):
    """Test chatbot untuk keluhan dengan auto handoff."""
    req = {
        "pesan": "Pesanan saya salah, minta refund!",
        "mode": "pelanggan",
        "cabang": "Cervino",
        "riwayat_chat": [],
    }
    
    result = chatbot_service.chat(req)
    
    assert result["intent"] == "keluhan_atau_handoff"
    assert result["butuh_handoff_admin"] is True
    assert result["alasan_handoff"] is not None


def test_chatbot_fallback_tanpa_konteks(chatbot_service, monkeypatch):
    """Test chatbot fallback jika tidak ada konteks yang berguna."""
    monkeypatch.setattr(chatbot_service.rag_service, "retrieve", lambda *args, **kwargs: [])
    req = {
        "pesan": "Apa saja menu breakfast?",
        "mode": "pelanggan",
        "cabang": "Cervino",
        "riwayat_chat": [],
    }
    
    result = chatbot_service.chat(req)
    
    # Karena tidak ada konteks relevan, harus auto handoff
    assert result["butuh_handoff_admin"] is True


def test_chatbot_dengan_riwayat(chatbot_service):
    """Test chatbot dengan riwayat percakapan."""
    riwayat = [
        {"role": "user", "content": "Halo"},
        {"role": "assistant", "content": "Selamat datang! Ada yang bisa dibantu?"},
        {"role": "user", "content": "Menu apa yang enak?"},
        {"role": "assistant", "content": "Kami rekomendasikan Ayam Goreng dan Cumi Goreng."}
    ]
    
    req = {
        "pesan": "Oke, pesan yang ayam 2 porsi",
        "mode": "pelanggan",
        "cabang": "Cervino",
        "riwayat_chat": riwayat,
        "konteks_katalog": [{"komoditas": "ayam", "harga": 25000, "tersedia": True}],
    }
    
    result = chatbot_service.chat(req)
    
    # Intent harus pemesanan berkat konteks
    assert result["intent"] == "pemesanan"
    assert "ayam" in result["entitas"]["komoditas"]


def test_chatbot_mode_operasional(chatbot_service):
    """Test chatbot dalam mode operasional (untuk staf)."""
    req = {
        "pesan": "Bagaimana cara kerja model prediksi?",
        "mode": "operasional",
        "cabang": "Cervino",
        "riwayat_chat": [],
    }
    
    result = chatbot_service.chat(req)
    
    # Harus retrieve dokumen SOP
    assert len(result["sumber_rag"]) > 0
    # Intent bisa tanya_stok_prediksi atau tanya_info_outlet
    assert result["intent"] in ["tanya_stok_prediksi", "tanya_info_outlet", "di_luar_cakupan"]


# ===== TEST ERROR HANDLING =====

def test_chatbot_gemini_error_fallback(chatbot_service, mock_gemini):
    """Test chatbot fallback saat Gemini error."""
    # Mock Gemini configured tapi error
    mock_gemini.is_configured = True
    mock_gemini.generate_text.side_effect = GeminiServiceError("API error")
    
    req = {
        "pesan": "Halo",
        "mode": "pelanggan",
        "cabang": "Cervino",
        "riwayat_chat": [],
    }
    
    result = chatbot_service.chat(req)
    
    # Harus fallback ke rule-based
    assert result["sumber_jawaban"] in ["rag_fallback", "rule_based"]
    assert result["catatan_fallback"] is not None
    assert "GeminiServiceError" in result["catatan_fallback"]


def test_intent_gemini_error_fallback(intent_service, mock_gemini):
    """Test intent classification fallback saat Gemini error."""
    mock_gemini.is_configured = True
    mock_gemini.generate_json.side_effect = GeminiServiceError("Quota exceeded")
    
    result = intent_service.classify("Halo, mau pesan ayam")
    
    # Harus fallback ke rule-based
    assert result["sumber_klasifikasi"] == "rule_based"
    assert result["intent"] in ["sapaan", "pemesanan"]


# ===== TEST VALIDATION & EDGE CASES =====

def test_chatbot_pesan_kosong_via_pydantic():
    """Test validation pesan kosong (akan ditangkap Pydantic di FastAPI)."""
    # Ini hanya dokumentasi bahwa validation dilakukan di schema level
    from app.schemas import ChatRequest
    from pydantic import ValidationError
    
    with pytest.raises(ValidationError):
        ChatRequest(pesan="", mode="pelanggan", cabang="Cervino")


def test_rag_reload(rag_service):
    """Test RAG service reload."""
    initial_count = len(rag_service.documents)
    
    rag_service.reload()
    
    # Seharusnya jumlah dokumen sama
    assert len(rag_service.documents) == initial_count
    assert rag_service.ready is True


def test_intent_extract_quantities_variations(intent_service):
    """Test ekstraksi kuantitas dengan berbagai format."""
    test_cases = [
        ("Pesan 3 ayam dan 2 nasi", {"ayam": 3, "nasi": 2}),
        ("Mau ayam 5 porsi", {"ayam": 5}),
        ("1 cumi", {"cumi": 1}),
    ]
    
    for pesan, expected in test_cases:
        result = intent_service.classify(pesan)
        pesanan = {p["komoditas"]: p["jumlah"] for p in result["entitas"]["pesanan"]}
        
        for komoditas, jumlah in expected.items():
            assert komoditas in pesanan
            assert pesanan[komoditas] == jumlah
