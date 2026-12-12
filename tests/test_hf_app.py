"""Kompatibilitas entrypoint HF tanpa memasang Gradio, spaces, atau CUDA."""
from pathlib import Path
import builtins
import inspect
import os
import runpy
import sys
from unittest.mock import MagicMock, Mock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app as api_app


ENTRYPOINT = Path(__file__).resolve().parents[1] / "hf_app.py"


@pytest.fixture(autouse=True)
def restore_environment():
    with patch.dict(os.environ):
        yield


def test_build_app_disables_ssr_before_optional_imports(monkeypatch):
    monkeypatch.setenv("GRADIO_SSR_MODE", "True")
    monkeypatch.setenv("GRADIO_ANALYTICS_ENABLED", "True")
    original_import = builtins.__import__

    def checked_import(name, *args, **kwargs):
        if name in {"spaces", "gradio"}:
            assert os.environ["GRADIO_SSR_MODE"] == "false"
            assert os.environ["GRADIO_ANALYTICS_ENABLED"] == "False"
        return original_import(name, *args, **kwargs)

    with patch.dict(sys.modules, {"spaces": None, "gradio": None}):
        monkeypatch.setattr(builtins, "__import__", checked_import)
        runpy.run_path(str(ENTRYPOINT))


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


@pytest.mark.parametrize("supports_ssr", [True, False])
def test_build_app_registers_gpu_event_and_mount(supports_ssr):
    spaces = Mock()
    decorated_status = Mock(return_value="status ZeroGPU")
    spaces.GPU.return_value = decorated_status
    gr = MagicMock()
    mounted_app = gr.mount_gradio_app.return_value

    if supports_ssr:
        def mount_signature(app, demo, path, ssr_mode=None):
            pass
    else:
        def mount_signature(app, demo, path):
            pass

    gr.mount_gradio_app.__signature__ = inspect.signature(mount_signature)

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
    mount_kwargs = {"path": "/ui"}
    if supports_ssr:
        mount_kwargs["ssr_mode"] = False
    gr.mount_gradio_app.assert_called_once_with(
        api_app, gr.Blocks.return_value.__enter__.return_value, **mount_kwargs,
    )
    gr.Blocks.return_value.__enter__.return_value.launch.assert_not_called()
    assert app is mounted_app
    markdown = gr.Markdown.call_args.args[0]
    for path in ("/docs", "/redoc", "/health"):
        assert path in markdown


@pytest.mark.parametrize("exit_code", [0, 1])
def test_startup_exit_preserved_with_safe_diagnostics(monkeypatch, caplog, exit_code):
    monkeypatch.setenv("PORT", "7860")
    monkeypatch.setenv("GRADIO_SERVER_PORT", "sensitive-invalid-value")
    monkeypatch.setenv("API_KEY", "sensitive-test-key")
    monkeypatch.setenv("GRADIO_SSR_MODE", "True")
    with patch.dict(sys.modules, {"spaces": None, "gradio": None}):
        with patch("uvicorn.run", side_effect=SystemExit(exit_code)) as run:
            with pytest.raises(SystemExit) as error:
                runpy.run_path(str(ENTRYPOINT), run_name="__main__")

    assert error.value.code == exit_code
    run.assert_called_once_with(
        api_app, host="0.0.0.0", port=7860,
        proxy_headers=True, forwarded_allow_ips="*",
    )
    if exit_code:
        assert "PORT=7860" in caplog.text
        assert "GRADIO_SSR_MODE=false" in caplog.text
        assert "GRADIO_SERVER_PORT=<invalid>" in caplog.text
    else:
        assert "Startup diagnostic" not in caplog.text
    assert "sensitive-test-key" not in caplog.text
    assert "sensitive-invalid-value" not in caplog.text
