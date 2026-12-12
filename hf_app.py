"""Entrypoint FastAPI untuk Hugging Face Spaces dengan SDK Gradio."""
import inspect
import logging
import os

import uvicorn

def build_app():
    os.environ["GRADIO_SSR_MODE"] = "false"
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"

    from app.main import app

    try:
        import spaces
    except ImportError:
        spaces = None

    status_message = "Sambal Joelid AI Service aktif. Cek /health untuk status model dan layanan."
    if spaces is not None:
        @spaces.GPU
        def zerogpu_status_check() -> str:
            return status_message
    else:
        def zerogpu_status_check() -> str:
            return status_message

    try:
        import gradio as gr
    except ImportError:
        gr = None

    if gr is None:
        return app

    with gr.Blocks(title="Sambal Joelid AI Service") as demo:
        gr.Markdown(
            "# Sambal Joelid AI Service\n"
            "Prediksi stok, narasi bisnis, dan chatbot.\n\n"
            "[Swagger UI](/docs) · [ReDoc](/redoc) · [Health Check](/health)\n\n"
            "Endpoint API berjalan tanpa GPU. Tombol ini memanggil fungsi status ZeroGPU."
        )
        out = gr.Textbox(label="Status Runtime", interactive=False)
        btn = gr.Button("Cek Status Runtime")
        btn.click(fn=zerogpu_status_check, outputs=out)

    mount_kwargs = {"path": "/ui"}
    if "ssr_mode" in inspect.signature(gr.mount_gradio_app).parameters:
        mount_kwargs["ssr_mode"] = False
    mounted_app = gr.mount_gradio_app(app, demo, **mount_kwargs)
    return mounted_app


app = build_app()


def run_server():
    port = int(os.environ.get("PORT", 7860))
    try:
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=port,
            proxy_headers=True,
            forwarded_allow_ips="*",
        )
    except SystemExit as error:
        if error.code:
            log = logging.getLogger("hf_app")
            log.error(
                "Uvicorn startup gagal pada port %s (pid=%s). "
                "Jika address already in use, periksa listener lain/SSR atau proses ganda.",
                port, os.getpid(),
            )
            # Hanya env allowlist dengan nilai terbatas; jangan log env/argv proses.
            for name in ("PORT", "GRADIO_SERVER_PORT", "GRADIO_SSR_MODE"):
                value = os.environ.get(name)
                if value is None:
                    safe_value = "<unset>"
                elif name.endswith("PORT"):
                    safe_value = value if value.isascii() and value.isdecimal() and len(value) <= 5 else "<invalid>"
                else:
                    safe_value = value if value in {"false", "False", "true", "True"} else "<invalid>"
                log.error("Startup diagnostic %s=%s", name, safe_value)
        raise


if __name__ == "__main__":
    run_server()
