"""Kompatibilitas entrypoint HF tanpa memasang Gradio, spaces, atau CUDA."""
from pathlib import Path
import runpy
import sys
from unittest.mock import MagicMock, Mock, patch

from fastapi.testclient import TestClient

from app.main import app as api_app


ENTRYPOINT = Path(__file__).resolve().parents[1] / "hf_app.py"


def test_build_app_without_optional_modules(monkeypatch):
    monkeypatch.setenv("API_KEY", "hf-offline-key")
    monkeypatch.delenv("API_KEYS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with patch.dict(sys.modules, {"spaces": None, "gradio": None}):
        entrypoint = runpy.run_path(str(ENTRYPOINT))
        app = entrypoint["build_app"]()

    assert app is api_app
    assert entrypoint["app"] is api_app
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200
        health = client.get("/health")
        assert health.status_code in (200, 503)
        assert "status" in health.json()
        assert client.get("/", follow_redirects=False).headers["location"] == "/docs"
        assert client.get("/redoc").status_code == 200
        assert client.get("/openapi.json").status_code == 200


def test_build_app_registers_gpu_event_and_mount():
    spaces = Mock()
    decorated_status = Mock(return_value="status ZeroGPU")
    spaces.GPU.return_value = decorated_status
    gr = MagicMock()
    mounted_app = gr.mount_gradio_app.return_value

    with patch.dict(sys.modules, {"spaces": spaces, "gradio": gr}):
        entrypoint = runpy.run_path(str(ENTRYPOINT))
        spaces.reset_mock()
        gr.reset_mock()
        app = entrypoint["build_app"]()

    spaces.GPU.assert_called_once()
    status_fn = spaces.GPU.call_args.args[0]
    assert status_fn.__name__ == "zerogpu_status_check"
    assert "Sambal Joelid AI Service" in status_fn()
    gr.Blocks.assert_called_once_with(title="Sambal Joelid AI Service")
    gr.Button.assert_called_once_with("Cek Status Runtime")
    gr.Button.return_value.click.assert_called_once_with(
        fn=decorated_status, outputs=gr.Textbox.return_value,
    )
    gr.mount_gradio_app.assert_called_once_with(
        api_app, gr.Blocks.return_value.__enter__.return_value, path="/ui",
    )
    assert app is mounted_app
    markdown = gr.Markdown.call_args.args[0]
    for path in ("/docs", "/redoc", "/health"):
        assert path in markdown
