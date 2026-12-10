import os
import re
from pathlib import Path
from dotenv import load_dotenv, dotenv_values

BACKEND_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = BACKEND_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH)


def parse_gemini_keys(values, prefix='GEMINI'):
    """Accept a single key, comma/newline lists, and numbered key entries."""
    names = [prefix + '_API_KEYS', prefix + '_API_KEY']
    names += sorted((name for name in values if re.fullmatch(re.escape(prefix) + r'_API_KEY_?\d+', name)),
                    key=lambda name: int(re.search(r'\d+$', name).group()))
    keys = []
    for name in names:
        for raw in re.split(r'[,;\s]+', values.get(name) or ''):
            key = raw.strip().strip('\"\'')
            if key and key not in keys:
                keys.append(key)
    return keys


def provider_api_keys(provider):
    prefix = provider.upper()
    if prefix not in ('TAVILY', 'GROQ', 'PERPLEXITY', 'OPENROUTER'):
        raise ValueError('Unsupported API provider.')
    values = dotenv_values(ENV_PATH) if ENV_PATH.is_file() else {}
    names = [name for name in values if re.fullmatch(re.escape(prefix) + r'_API_KEYS?|'+re.escape(prefix)+r'_API_KEY_?\d+', name)]
    if prefix == 'OPENROUTER':
        alias = values.get('OpenRouter') or values.get('OPENROUTER')
        if alias:
            values = {**values, 'OPENROUTER_API_KEY': values.get('OPENROUTER_API_KEY') or alias}
            names.append('OPENROUTER_API_KEY')
    return parse_gemini_keys(values if names else os.environ, prefix)


def gemini_configuration():
    """Read keys afresh so editing .env does not require a backend restart."""
    values = dotenv_values(ENV_PATH) if ENV_PATH.is_file() else {}
    names = [name for name in values if re.fullmatch(r'GEMINI_API_KEYS?|GEMINI_API_KEY_?\d+', name)]
    source = values if names else os.environ
    return {'keys': parse_gemini_keys(source),
            'model': (values.get('GEMINI_MODEL') or os.getenv('GEMINI_MODEL') or 'gemini-3.5-flash-lite').strip()}


def voice_configuration():
    values = dotenv_values(ENV_PATH) if ENV_PATH.is_file() else {}
    def get(key, default=''):
        return (values.get(key, os.getenv(key, default)) or '').strip()
    return {
        'tts_provider': get('TTS_PROVIDER', 'cartesia').lower(),
        'tts_fallback_provider': get('TTS_FALLBACK_PROVIDER', 'sarvam').lower(),
        'cartesia_api_key': get('CARTESIA_API_KEY') or get('cartesiakey'),
        'cartesia_voice_id': get('CARTESIA_VOICE_ID'),
        'cartesia_model': get('CARTESIA_MODEL', 'sonic-3.6'),
        'cartesia_version': get('CARTESIA_VERSION', '2026-08-14'),
        'sarvam_api_key': get('SARVAM_API_KEY') or get('sarvam_ai_key'),
        'sarvam_model': get('SARVAM_MODEL', 'bulbul:v4-flash'),
        'sarvam_speaker': get('SARVAM_SPEAKER', 'vipul_hi_social'),
    }


class Settings:
    def __init__(self):
        # App
        self.app_name = os.getenv("APP_NAME", "Movie Suggestion & Group Shorts Automation").strip()
        self.app_env = os.getenv("APP_ENV", "development").strip()
        self.debug = os.getenv("DEBUG", "true").lower() in ("true", "1", "yes")
        self.host = os.getenv("HOST", "0.0.0.0").strip()
        self.port = int(os.getenv("PORT", "8000"))
        self.studio_access_key = os.getenv("STUDIO_ACCESS_KEY", "").strip()
        raw_allowed = os.getenv("ALLOWED_ORIGINS", "") or os.getenv("CORS_ORIGINS", "")
        self.allowed_origins = [
            o.strip().rstrip("/")
            for o in raw_allowed.split(",")
            if o.strip() and o.strip() != "*"
        ]

        # Hugging Face Dataset persistence (optional)
        self.hf_persistence_repo = os.getenv("HF_PERSISTENCE_REPO", "").strip()
        self.hf_token = (os.getenv("HF_TOKEN", "") or os.getenv("HUGGINGFACE_HUB_TOKEN", "")).strip()
        self.hf_sync_interval = max(30, int(os.getenv("HF_SYNC_INTERVAL", "120")))
        self.youtube_client_secret_json = os.getenv("YOUTUBE_CLIENT_SECRET_JSON", "").strip()

        # TMDB API
        self.tmdb_bearer_token = os.getenv("TMDB_BEARER_TOKEN", "").strip()
        self.tmdb_api_key = os.getenv("TMDB_API_KEY", "").strip()
        self.tmdb_region = os.getenv("TMDB_REGION", "IN").strip()

        # Gemini AI
        self.gemini_api_keys = gemini_configuration()['keys']
        self.gemini_api_key = next(iter(self.gemini_api_keys), '')
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

        # Read local voice settings afresh, including in Uvicorn reload children.
        for name, value in voice_configuration().items():
            setattr(self, name, value)

        # Database
        self.database_url = os.getenv("DATABASE_URL", "").strip()
        self.cloudinary_cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
        self.cloudinary_api_key = os.getenv("CLOUDINARY_API_KEY", "").strip()
        self.cloudinary_api_secret = os.getenv("CLOUDINARY_API_SECRET", "").strip()
        self.cloudinary_video_folder = os.getenv("CLOUDINARY_VIDEO_FOLDER", "movie-suggestion/reviews").strip()
        self.youtube_private_dir = Path(os.getenv("YOUTUBE_PRIVATE_DIR", str(BACKEND_ROOT / ".youtube_private")))
        self.youtube_redirect_uri = os.getenv("YOUTUBE_OAUTH_REDIRECT_URI", "").strip()
        self.instagram_app_id = os.getenv("INSTAGRAM_APP_ID", "").strip()
        self.instagram_app_secret = os.getenv("INSTAGRAM_APP_SECRET", "").strip()
        self.instagram_redirect_uri = os.getenv("INSTAGRAM_REDIRECT_URI", "").strip()
        self.instagram_api_version = os.getenv("INSTAGRAM_API_VERSION", "v25.0").strip()
        self.instagram_username = os.getenv("INSTAGRAM_USERNAME", "reelybee11").strip().lstrip('@')
        self.instagram_private_dir = BACKEND_ROOT / '.instagram_private'

        # Media & Directories
        self.storage_dir = os.getenv("STORAGE_DIR", "storage").strip()
        self.ffmpeg_binary = os.getenv("FFMPEG_BINARY", "ffmpeg").strip()
        self.ffprobe_binary = os.getenv("FFPROBE_BINARY", "ffprobe").strip()

        # 9:16 Shorts Video Layout & Appearance
        self.shorts_width = int(os.getenv("SHORTS_WIDTH", "1080"))
        self.shorts_height = int(os.getenv("SHORTS_HEIGHT", "1920"))
        self.shorts_fps = int(os.getenv("SHORTS_FPS", "30"))
        self.shorts_foreground_width_no_crop = int(os.getenv("SHORTS_FOREGROUND_WIDTH_NO_CROP", "1020"))
        self.shorts_foreground_width_with_crop = int(os.getenv("SHORTS_FOREGROUND_WIDTH_WITH_CROP", "1220"))
        self.shorts_foreground_zoom_base = float(os.getenv("SHORTS_FOREGROUND_ZOOM_BASE", "1.50"))
        self.shorts_foreground_zoom_with_crop = float(os.getenv("SHORTS_FOREGROUND_ZOOM_WITH_CROP", "1.70"))
        self.shorts_foreground_brightness = float(os.getenv("SHORTS_FOREGROUND_BRIGHTNESS", "0.06"))
        self.shorts_foreground_contrast = float(os.getenv("SHORTS_FOREGROUND_CONTRAST", "1.08"))
        self.shorts_foreground_saturation = float(os.getenv("SHORTS_FOREGROUND_SATURATION", "1.08"))
        self.shorts_background_blur = int(os.getenv("SHORTS_BACKGROUND_BLUR", "24"))
        self.shorts_background_darkness = float(os.getenv("SHORTS_BACKGROUND_DARKNESS", "-0.08"))

    @property
    def storage_path(self) -> Path:
        p = BACKEND_ROOT / self.storage_dir
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def audio_dir(self) -> Path:
        p = self.storage_path / "audio"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def source_videos_dir(self) -> Path:
        p = self.storage_path / "source_videos"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def thumbnails_dir(self) -> Path:
        p = self.storage_path / "thumbnails"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def final_videos_dir(self) -> Path:
        p = self.storage_path / "final_videos"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
