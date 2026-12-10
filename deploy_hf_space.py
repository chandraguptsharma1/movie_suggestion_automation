"""Upload backend code & binary assets cleanly to Hugging Face Spaces via Hub API (handles Xet/LFS)."""
import getpass
import os
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent
DEFAULT_REPO = "chandra1100/movie-studio-backend"

IGNORE_PATTERNS = [
    ".git",
    ".git/**",
    ".pytest_cache/**",
    "__pycache__/**",
    "**/__pycache__/**",
    "**/*.pyc",
    "frontend",
    "frontend/**",
    "backend/venv",
    "backend/venv/**",
    "backend/.venv",
    "backend/.venv/**",
    "backend/.pytest_cache/**",
    "backend/tests/**",
    "backend/.env",
    "backend/.env.*",
    ".env",
    ".env.*",
    "backend/.youtube_private/**",
    "backend/.instagram_private/**",
    "backend/storage/**",
    "*.log",
    "*.lock",
]


def main():
    repo_id = (os.getenv("HF_SPACE_REPO") or DEFAULT_REPO).strip()
    token = (os.getenv("HF_TOKEN") or "").strip()
    if not token:
        token = getpass.getpass("Paste your Hugging Face Write Token (hf_...): ").strip()
    if not token:
        raise SystemExit("HF_TOKEN is required.")

    api = HfApi(token=token)
    print(f"Uploading Space files to https://huggingface.co/spaces/{repo_id} ...")
    info = api.upload_folder(
        folder_path=str(ROOT),
        repo_id=repo_id,
        repo_type="space",
        ignore_patterns=IGNORE_PATTERNS,
        delete_patterns=["app.py"],
        commit_message="Deploy Movie Studio Backend to Hugging Face Spaces",
    )
    print(f"Done! Commit: {info.commit_url}")
    print(f"Check Space build logs at: https://huggingface.co/spaces/{repo_id}?logs=build")


if __name__ == "__main__":
    main()
