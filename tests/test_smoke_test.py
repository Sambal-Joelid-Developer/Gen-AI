"""Uji sembilan check smoke lewat aplikasi lokal, tanpa jaringan atau Gemini."""
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import main as M
from scripts import smoke_test


class SmokeResponse:
    def __init__(self, response):
        self.code = response.status_code
        self.content = response.content

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self):
        return self.content


@pytest.mark.parametrize("reject_narasi", [False, True])
def test_nine_checks_and_sources(monkeypatch, capsys, reject_narasi):
    monkeypatch.setenv("API_KEY", "smoke-key")
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.delenv("ALLOW_NO_AUTH", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    paths = []
    with TestClient(M.app) as client:
        monkeypatch.setitem(M.STATE, "predictor", Mock(versi="test", komponen_nama=[], fitur=[]))

        def urlopen(req, timeout):
            path = req.full_url.removeprefix("http://testserver")
            paths.append(path)
            headers = dict(req.header_items())
            if reject_narasi and path == "/api/v1/narasi":
                headers["X-api-key"] = "wrong-key"
            response = client.request(req.get_method(), path, content=req.data, headers=headers)
            return SmokeResponse(response)

        monkeypatch.setattr(smoke_test.urllib.request, "urlopen", urlopen)
        result = smoke_test.main(["--url", "http://testserver", "--api-key", "smoke-key"])

    output = capsys.readouterr().out
    assert len(paths) == 9
    assert paths.count("/api/v1/narasi") == 1
    assert paths.count("/api/v1/forecast/narrative") == 1
    assert result == (1 if reject_narasi else 0)
    assert output.count("[PASS]") == (8 if reject_narasi else 9)
    assert "[PASS] intent: HTTP 200 (source=rule_based)" in output
    assert "[PASS] chat: HTTP 200 (source=" in output
    assert "[PASS] forecast/narrative: HTTP 200 (source=template_fallback)" in output
    if reject_narasi:
        assert "[FAIL] narasi: HTTP 401" in output
    else:
        assert "[PASS] narasi: HTTP 200 (source=template)" in output
