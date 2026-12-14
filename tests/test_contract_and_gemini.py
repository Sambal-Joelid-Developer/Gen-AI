"""Kontrak OpenAPI dan SDK Gemini: seluruh panggilan AI di-mock."""
import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from google.genai import types

from app import main as M
from app.schemas import ChatRequest, ForecastRequest, IntentRequest, NarrativeRequest
from app.narasi import NarasiRequest
from app.services.gemini_client import GeminiService, GeminiServiceError


PROTECTED = {
    "/api/v1/narasi": "post",
    "/api/v1/forecast": "post", "/api/v1/forecast/narrative": "post",
    "/api/v1/intent": "post", "/api/v1/chat": "post", "/api/v1/rag/status": "get",
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEY", "offline-key")
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(M.app) as client:
        yield client


def test_openapi_contract(client):
    schema = client.get("/openapi.json").json()
    assert set(PROTECTED) | {"/health"} <= set(schema["paths"])
    assert {t["name"] for t in schema["tags"]} == {"Health", "Forecast", "Narrative", "Chatbot"}
    assert schema["servers"] == [
        {"url": "https://hafourenai-sambal-joelid-ai.hf.space", "description": "Production (Hugging Face Spaces)"},
        {"url": "http://localhost:7860", "description": "Local Development"},
    ]
    assert schema["components"]["securitySchemes"] == {
        "APIKeyHeader": {"type": "apiKey", "in": "header", "name": "X-API-Key"}
    }
    for path, method in PROTECTED.items():
        operation = schema["paths"][path][method]
        assert operation["security"] == [{"APIKeyHeader": []}]
        assert 3 <= len(operation["summary"].split()) <= 6
        assert "X-API-Key" in operation["description"]
        assert "500" in operation["responses"]
        for status in (("401", "422", "503") if method == "post" else ("401", "503")):
            assert operation["responses"][status]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
    assert "422" not in schema["paths"]["/api/v1/rag/status"]["get"]["responses"]
    assert not schema["paths"]["/health"]["get"].get("security")


def test_static_openapi_matches_runtime(client):
    snapshot = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
    assert json.loads(snapshot.read_text(encoding="utf-8")) == client.get("/openapi.json").json()


def test_swagger_configuration(client):
    html = client.get("/docs").text
    for setting in ('"persistAuthorization": true', '"displayRequestDuration": true',
                    '"docExpansion": "list"', '"defaultModelsExpandDepth": 1'):
        assert setting in html


@pytest.mark.parametrize("model,path", [
    (ForecastRequest, "/api/v1/forecast"), (NarasiRequest, "/api/v1/narasi"),
    (NarrativeRequest, "/api/v1/forecast/narrative"),
    (IntentRequest, "/api/v1/intent"), (ChatRequest, "/api/v1/chat"),
])
def test_examples_execute(client, model, path):
    payload = model.model_config["json_schema_extra"]["example"]
    model(**payload)
    response = client.post(path, json=payload, headers={"X-API-Key": "offline-key"})
    assert response.status_code == 200, response.text


def test_live_stock_dictionary(client):
    response = client.post("/api/v1/chat", headers={"X-API-Key": "offline-key"}, json={
        "pesan": "Prediksi stok ayam?", "mode": "operasional",
        "konteks_stok": [{"komoditas": "ayam", "prediksi": 12, "saran_stok": 15, "sumber": "model"}],
    })
    assert response.status_code == 200, response.text
    assert "15" in response.json()["jawaban"]
    assert "bukan stok aktual" in response.json()["jawaban"]


def test_live_catalog_precedes_static_rag(client):
    response = client.post("/api/v1/chat", headers={"X-API-Key": "offline-key"}, json={
        "pesan": "Harga ayam?",
        "konteks_katalog": [{"komoditas": "ayam", "harga": 27000, "tersedia": False}],
    })
    assert response.status_code == 200
    assert "27,000" in response.json()["jawaban"]
    assert "habis" in response.json()["jawaban"]


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-test-key")
    monkeypatch.delenv("GEMINI_TIMEOUT_SECONDS", raising=False)
    with patch("app.services.gemini_client.genai.Client") as factory:
        yield factory


@pytest.mark.parametrize("method,text", [("generate_text", " jawaban "),
                                         ("generate_json", '```json\n{"ok":true}\n```')])
def test_sdk_call_contract(sdk, method, text):
    sdk.return_value.models.generate_content.return_value = Mock(text=text)
    result = getattr(GeminiService(), method)("system", "user")
    assert result == ("jawaban" if method == "generate_text" else {"ok": True})
    options = sdk.call_args.kwargs["http_options"]
    assert isinstance(options, types.HttpOptions)
    assert options.timeout == 30000
    kwargs = sdk.return_value.models.generate_content.call_args.kwargs
    assert set(kwargs) == {"model", "contents", "config"}
    assert isinstance(kwargs["config"], types.GenerateContentConfig)
    assert kwargs["config"].system_instruction == "system"
    if method == "generate_json":
        assert kwargs["config"].response_mime_type == "application/json"


@pytest.mark.parametrize("value,expected", [("2.5", 2500), ("0", 30000), ("nan", 30000), ("oops", 30000)])
def test_timeout_environment(sdk, monkeypatch, value, expected):
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", value)
    GeminiService()._get_client()
    assert sdk.call_args.kwargs["http_options"].timeout == expected


@pytest.mark.parametrize("text", ['[]', '```json\n[]\n```', 'not json', ''])
def test_invalid_json_falls_back(sdk, text):
    sdk.return_value.models.generate_content.return_value = Mock(text=text)
    with pytest.raises(GeminiServiceError):
        GeminiService().generate_json("system", "user")


@pytest.mark.parametrize("initialization", [True, False])
def test_secret_redaction(sdk, caplog, initialization):
    error = RuntimeError("request key=secret-test-key failed")
    if initialization:
        sdk.side_effect = error
    else:
        sdk.return_value.models.generate_content.side_effect = error
    with pytest.raises(GeminiServiceError) as caught:
        GeminiService().generate_text("system", "user")
    assert "secret-test-key" not in str(caught.value) + caplog.text
    assert "***" in str(caught.value) + caplog.text
