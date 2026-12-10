"""Push backend/.env secrets and YouTube client_secret to Hugging Face Space Secrets without manual copy-paste."""
import getpass
import os
from pathlib import Path

from dotenv import dotenv_values
from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / "backend" / ".env"
YT_SECRET_PATH = ROOT / "backend" / ".youtube_private" / "client_secret.json"
DEFAULT_SPACE = "chandra1100/movie-studio-backend"

SKIP_KEYS = {"PORT", "HOST", "STORAGE_DIR", "FFMPEG_BINARY", "FFPROBE_BINARY", "DATABASE_URL"}
KEY_ALIASES = {"OpenRouter": "OPENROUTER_API_KEYS", "OPENROUTER": "OPENROUTER_API_KEYS"}
PUBLIC_VAR_KEYS = {
    "CORS_ORIGINS",
    "TMDB_REGION",
    "GEMINI_MODEL",
    "SARVAM_MODEL",
    "SARVAM_SPEAKER",
    "CARTESIA_MODEL",
    "CARTESIA_VERSION",
    "TTS_PROVIDER",
    "TTS_FALLBACK_PROVIDER",
    "CLOUDINARY_VIDEO_FOLDER",
}


def main():
    space_id = (os.getenv("HF_SPACE_REPO") or DEFAULT_SPACE).strip()
    token = (os.getenv("HF_TOKEN") or "").strip() or getpass.getpass("Hugging Face Write Token (hf_...): ").strip()
    if not token:
        raise SystemExit("HF_TOKEN is required.")

    studio_key = (os.getenv("STUDIO_ACCESS_KEY") or "").strip() or getpass.getpass(
        "Create a STUDIO_ACCESS_KEY password (used to unlock Vercel UI): "
    ).strip()
    if not studio_key:
        raise SystemExit("STUDIO_ACCESS_KEY is required.")

    backup_repo = (os.getenv("HF_PERSISTENCE_REPO") or "").strip()
    if not backup_repo:
        backup_repo = input("Private HF Dataset for DB backup (e.g. chandra1100/movie-studio-backup, or Enter to skip): ").strip()

    env_values = dotenv_values(ENV_PATH) if ENV_PATH.is_file() else {}
    api = HfApi(token=token)

    variables = {"CORS_ORIGINS": "*"}
    secrets = {"STUDIO_ACCESS_KEY": studio_key}

    if backup_repo:
        secrets["HF_PERSISTENCE_REPO"] = backup_repo
        secrets["HF_TOKEN"] = token

    if YT_SECRET_PATH.is_file():
        secrets["YOUTUBE_CLIENT_SECRET_JSON"] = YT_SECRET_PATH.read_text(encoding="utf-8").strip()
        space_slug = space_id.replace("/", "-")
        secrets["YOUTUBE_OAUTH_REDIRECT_URI"] = f"https://{space_slug}.hf.space/api/youtube/oauth/callback"

    for raw_key, raw_val in env_values.items():
        if not raw_val or not str(raw_val).strip():
            continue
        key = KEY_ALIASES.get(raw_key, raw_key)
        if key in SKIP_KEYS:
            continue
        val = str(raw_val).strip()
        if key in PUBLIC_VAR_KEYS:
            variables[key] = val
        else:
            secrets[key] = val

    print(f"Syncing {len(variables)} variables and {len(secrets)} secrets to {space_id} ...")
    for key, val in variables.items():
        api.add_space_variable(repo_id=space_id, key=key, value=val)
        print(f"  [VAR] {key}")
    for key, val in secrets.items():
        api.add_space_secret(repo_id=space_id, key=key, value=val)
        print(f"  [SECRET] {key}")

    print("Done! Space will restart automatically with your secrets.")
    space_slug = space_id.replace("/", "-")
    print(f"Check health after build: https://{space_slug}.hf.space/api/health")


if __name__ == "__main__":
    main()
