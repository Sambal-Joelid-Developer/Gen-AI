"""Test foundation: auth, CORS, Swagger, Gemini (tanpa memerlukan CSV atau API key eksternal)."""
import os
import pytest
from unittest.mock import Mock, patch
from fastapi.testclient import TestClient


# Setup env sebelum import app
@pytest.fixture(autouse=True, scope="module")
def setup_env(monkeypatch_module):
    """Setup env global untuk module test ini."""
    monkeypatch_module.setenv("ALLOW_NO_AUTH", "1")
    monkeypatch_module.delenv("API_KEY", raising=False)
    monkeypatch_module.delenv("API_KEYS", raising=False)
    monkeypatch_module.delenv("GEMINI_API_KEY", raising=False)


@pytest.fixture(scope="module")
def monkeypatch_module():
    """Module-scoped monkeypatch."""
    from _pytest.monkeypatch import MonkeyPatch
    m = MonkeyPatch()
    yield m
    m.undo()


@pytest.fixture(scope="module")
def client():
    """Test client dengan model yang mungkin tidak tersedia."""
    # Import setelah env diset
    from app import main as M
    
    with TestClient(M.app) as c:
        yield c


# =============================================================================
# TEST ROOT & DOCUMENTATION
# =============================================================================

def test_root_redirects_to_docs(client):
    """Root endpoint harus redirect ke /docs."""
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/docs"


def test_docs_accessible(client):
    """Swagger UI harus dapat diakses."""
    r = client.get("/docs")
    assert r.status_code == 200
    assert b"Swagger UI" in r.content or b"swagger" in r.content.lower()


def test_openapi_json_accessible(client):
    """OpenAPI schema harus dapat diakses."""
    r = client.get("/openapi.json")
    assert r.status_code == 200
    j = r.json()
    assert j["info"]["title"] == "Sambal Joelid AI Service"
    assert j["info"]["version"] == "2.0.0"
    assert "paths" in j
    assert "/health" in j["paths"]
    assert "/api/v1/forecast" in j["paths"]


def test_openapi_has_tags(client):
    """OpenAPI schema harus memiliki tags yang didefinisikan."""
    r = client.get("/openapi.json")
    j = r.json()
    tags = {t["name"] for t in j.get("tags", [])}
    assert "Health" in tags
    assert "Forecast" in tags
    assert "Narrative" in tags
    assert "Chatbot" in tags


def test_openapi_has_security_scheme(client):
    """OpenAPI schema harus mendefinisikan security scheme untuk X-API-Key."""
    r = client.get("/openapi.json")
    j = r.json()
    assert "components" in j
    assert "securitySchemes" in j["components"]
    assert "APIKeyHeader" in j["components"]["securitySchemes"]
    scheme = j["components"]["securitySchemes"]["APIKeyHeader"]
    assert scheme["type"] == "apiKey"
    assert scheme["in"] == "header"
    assert scheme["name"] == "X-API-Key"


# =============================================================================
# TEST HEALTH ENDPOINT
# =============================================================================

def test_health_public_no_auth_required(client, monkeypatch):
    """Health endpoint harus dapat diakses tanpa API key."""
    monkeypatch.setenv("API_KEY", "some-secret-key")
    # Restart app dengan API_KEY diset
    from app import main as M
    with TestClient(M.app) as c:
        r = c.get("/health")
        assert r.status_code in [200, 503]  # 503 jika model tidak dimuat


def test_health_response_structure_when_ok(client):
    """Health response harus memiliki struktur yang benar ketika OK."""
    r = client.get("/health")
    j = r.json()
    
    # Field wajib
    assert "status" in j
    assert "versi_model" in j
    assert "komponen" in j
    assert "jumlah_fitur" in j
    assert "layanan_ai" in j
    
    if r.status_code == 200:
        assert j["status"] == "ok"
        assert isinstance(j["komponen"], list)
        assert isinstance(j["jumlah_fitur"], int)
    elif r.status_code == 503:
        assert j["status"] == "model_tidak_dimuat"
        assert "error" in j


def test_health_layanan_ai_field(client):
    """Health response harus memiliki field layanan_ai dengan status Gemini."""
    r = client.get("/health")
    j = r.json()
    assert "layanan_ai" in j
    assert isinstance(j["layanan_ai"], dict)
    assert "gemini" in j["layanan_ai"]
    assert isinstance(j["layanan_ai"]["gemini"], bool)


# =============================================================================
# TEST AUTH - SINGLE KEY (API_KEY)
# =============================================================================

def test_auth_single_key_valid(client, monkeypatch):
    """Single key valid harus diterima."""
    from app import main as M
    
    monkeypatch.setenv("API_KEY", "test-key-123")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        # Minimal payload untuk forecast
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        r = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": "test-key-123"})
        # Bisa 422 (data kurang) atau 200 (dengan fallback), tapi bukan 401
        assert r.status_code != 401


def test_auth_single_key_invalid(client, monkeypatch):
    """Single key tidak valid harus ditolak dengan 401."""
    from app import main as M
    
    monkeypatch.setenv("API_KEY", "test-key-123")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        r = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": "wrong-key"})
        assert r.status_code == 401
        assert r.json()["error"]["kode"] == "TIDAK_BERWENANG"


def test_auth_single_key_missing_header(client, monkeypatch):
    """Request tanpa header X-API-Key harus ditolak dengan 401."""
    from app import main as M
    
    monkeypatch.setenv("API_KEY", "test-key-123")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        r = c.post("/api/v1/forecast", json=payload)
        assert r.status_code == 401


# =============================================================================
# TEST AUTH - MULTI KEY (API_KEYS)
# =============================================================================

def test_auth_multi_keys_without_label(client, monkeypatch):
    """Multi keys tanpa label harus diterima."""
    from app import main as M
    
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setenv("API_KEYS", "key1,key2,key3")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        # Test key1
        r1 = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": "key1"})
        assert r1.status_code != 401
        
        # Test key2
        r2 = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": "key2"})
        assert r2.status_code != 401
        
        # Test invalid key
        r3 = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": "invalid"})
        assert r3.status_code == 401


def test_auth_multi_keys_with_label(client, monkeypatch):
    """Multi keys dengan label harus diterima."""
    from app import main as M
    
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setenv("API_KEYS", "express:key-express,qa:key-qa,dev:key-dev")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        # Test labeled keys
        for key in ["key-express", "key-qa", "key-dev"]:
            r = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": key})
            assert r.status_code != 401, f"Key {key} should be valid"
        
        # Test label as key (should fail)
        r = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": "express"})
        assert r.status_code == 401


def test_auth_combined_api_key_and_api_keys(client, monkeypatch):
    """API_KEY dan API_KEYS harus dapat bekerja bersamaan."""
    from app import main as M
    
    monkeypatch.setenv("API_KEY", "single-key")
    monkeypatch.setenv("API_KEYS", "multi-key-1,multi-key-2")
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        # Semua key harus valid
        for key in ["single-key", "multi-key-1", "multi-key-2"]:
            r = c.post("/api/v1/forecast", json=payload, headers={"X-API-Key": key})
            assert r.status_code != 401, f"Key {key} should be valid"


def test_auth_no_key_configured_503(client, monkeypatch):
    """Jika tidak ada key dikonfigurasi dan ALLOW_NO_AUTH tidak diset, harus 503."""
    from app import main as M
    
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        r = c.post("/api/v1/forecast", json=payload)
        assert r.status_code == 503
        assert r.json()["error"]["kode"] == "AUTH_BELUM_DIKONFIGURASI"


def test_auth_allow_no_auth_bypass(client, monkeypatch):
    """ALLOW_NO_AUTH=1 harus bypass autentikasi."""
    from app import main as M
    
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.setenv("ALLOW_NO_AUTH", "1")
    
    with TestClient(M.app) as c:
        payload = {
            "cabang": "Cervino",
            "tanggal": "2026-11-01",
            "riwayat_komoditas": [{"tanggal": "2026-10-31", "komoditas": "nasi", "pemakaian": 10, "harga": 5000}]
        }
        r = c.post("/api/v1/forecast", json=payload)
        # Bisa 422 atau 200, tapi bukan 401 atau 503
        assert r.status_code not in [401, 503]


# =============================================================================
# TEST CORS
# =============================================================================

def test_cors_headers_present(client):
    """Response harus memiliki CORS headers."""
    r = client.get("/health", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" in r.headers


def test_cors_preflight(client):
    """Preflight OPTIONS request harus berhasil."""
    r = client.options("/api/v1/forecast", headers={
        "Origin": "https://example.com",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "X-API-Key"
    })
    assert r.status_code == 200
    assert "access-control-allow-origin" in r.headers
    assert "access-control-allow-methods" in r.headers


# =============================================================================
# TEST GEMINI SERVICE
# =============================================================================

def test_gemini_service_not_configured_by_default():
    """GeminiService harus mendeteksi key tidak diset."""
    from app.services.gemini_client import GeminiService
    
    # Clear env
    old_key = os.environ.pop("GEMINI_API_KEY", None)
    
    try:
        service = GeminiService()
        assert service.is_configured is False
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key


def test_gemini_service_configured_with_key():
    """GeminiService harus mendeteksi key yang diset."""
    from app.services.gemini_client import GeminiService
    
    old_key = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = "test-gemini-key"
    
    try:
        service = GeminiService()
        assert service.is_configured is True
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key
        else:
            os.environ.pop("GEMINI_API_KEY", None)


def test_gemini_service_raises_on_generate_without_key():
    """GeminiService harus raise error jika generate dipanggil tanpa key."""
    from app.services.gemini_client import GeminiService, GeminiServiceError
    
    old_key = os.environ.pop("GEMINI_API_KEY", None)
    
    try:
        service = GeminiService()
        with pytest.raises(GeminiServiceError, match="belum dikonfigurasi"):
            service.generate_text("system", "user")
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key


@patch("app.services.gemini_client.genai")
def test_gemini_service_generate_text_success(mock_genai):
    """GeminiService.generate_text harus mengembalikan text dari API."""
    from app.services.gemini_client import GeminiService
    
    # Mock response
    mock_response = Mock()
    mock_response.text = "Generated text response"
    mock_client = Mock()
    mock_client.models.generate_content.return_value = mock_response
    mock_genai.Client.return_value = mock_client
    
    old_key = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = "test-key"
    
    try:
        service = GeminiService()
        result = service.generate_text("system prompt", "user prompt")
        assert result == "Generated text response"
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key
        else:
            os.environ.pop("GEMINI_API_KEY", None)


@patch("app.services.gemini_client.genai")
def test_gemini_service_generate_json_success(mock_genai):
    """GeminiService.generate_json harus mengembalikan dict dari API."""
    from app.services.gemini_client import GeminiService
    
    # Mock response
    mock_response = Mock()
    mock_response.text = '{"key": "value", "number": 42}'
    mock_client = Mock()
    mock_client.models.generate_content.return_value = mock_response
    mock_genai.Client.return_value = mock_client
    
    old_key = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = "test-key"
    
    try:
        service = GeminiService()
        result = service.generate_json("system prompt", "user prompt")
        assert isinstance(result, dict)
        assert result["key"] == "value"
        assert result["number"] == 42
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key
        else:
            os.environ.pop("GEMINI_API_KEY", None)


@patch("app.services.gemini_client.genai")
def test_gemini_service_generate_json_non_object_fails(mock_genai):
    """GeminiService.generate_json harus raise error jika response bukan object."""
    from app.services.gemini_client import GeminiService, GeminiServiceError
    
    # Mock response dengan array
    mock_response = Mock()
    mock_response.text = '[1, 2, 3]'
    mock_client = Mock()
    mock_client.models.generate_content.return_value = mock_response
    mock_genai.Client.return_value = mock_client
    
    old_key = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = "test-key"
    
    try:
        service = GeminiService()
        with pytest.raises(GeminiServiceError, match="bukan object"):
            service.generate_json("system prompt", "user prompt")
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key
        else:
            os.environ.pop("GEMINI_API_KEY", None)
