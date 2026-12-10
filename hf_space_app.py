"""Hugging Face Spaces entry point mounting the FastAPI backend and ZeroGPU hook."""
try:
    import spaces
except ImportError:
    spaces = None

import inspect
import os
import subprocess
import sys
from pathlib import Path

os.environ["GRADIO_SSR_MODE"] = "false"

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)


def _configure_linux_fonts():
    if os.name == "nt":
        return
    conf_dir = Path.home() / ".config" / "fontconfig"
    conf_file = conf_dir / "fonts.conf"
    if conf_file.is_file():
        return
    try:
        conf_dir.mkdir(parents=True, exist_ok=True)
        conf_file.write_text(
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
            "<fontconfig>\n"
            "  <alias><family>Nirmala UI</family><prefer><family>Noto Sans Devanagari</family><family>Noto Sans</family></prefer></alias>\n"
            "  <alias><family>Arial</family><prefer><family>Liberation Sans</family><family>Noto Sans</family></prefer></alias>\n"
            "</fontconfig>\n",
            encoding="utf-8",
        )
        subprocess.run(["fc-cache", "-f"], check=False, capture_output=True)
    except Exception:
        pass


_configure_linux_fonts()

import gradio as gr
import uvicorn
from app.main import app as fastapi_app


if spaces is not None:
    @spaces.GPU(duration=30)
    def _gpu_status():
        return "Movie Studio Backend is online."
else:
    def _gpu_status():
        return "Movie Studio Backend is online."

with gr.Blocks(title="Movie Studio Backend") as status_ui:
    gr.Markdown(
        "# 🎬 Movie Studio Backend\n\n"
        "FastAPI + FFmpeg + yt-dlp backend is **online**.\n\n"
        "- Health check: `/api/health`\n"
        "- Use your **Vercel frontend** URL to access the full studio."
    )
    out = gr.Textbox(label="Status", value="Online")
    btn = gr.Button("Check Status")
    btn.click(fn=_gpu_status, outputs=out)

mount_kwargs = {"path": "/gradio"}
if "ssr_mode" in inspect.signature(gr.mount_gradio_app).parameters:
    mount_kwargs["ssr_mode"] = False
app = gr.mount_gradio_app(fastapi_app, status_ui, **mount_kwargs)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "7860")))
