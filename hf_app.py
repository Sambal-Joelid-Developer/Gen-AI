"""Entrypoint FastAPI untuk Hugging Face Spaces dengan SDK Gradio."""
import os

import uvicorn

def build_app():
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

    mounted_app = gr.mount_gradio_app(app, demo, path="/ui")
    return mounted_app


app = build_app()


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 7860)),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
