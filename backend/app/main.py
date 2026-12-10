import os
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.services.hf_sync_service import hf_sync_service

# Restore persisted SQLite DB and OAuth tokens before opening DB/services
hf_sync_service.restore_on_startup()

from app.database import init_db
from app.routes.youtube_security import has_valid_studio_key
from app.routes.suggestion_routes import router as suggestion_router
from app.routes.project_routes import router as project_router
from app.routes.script_routes import router as script_router
from app.routes.voice_routes import router as voice_router
from app.routes.trailer_routes import router as trailer_router
from app.routes.scene_routes import router as scene_router
from app.routes.thumbnail_routes import router as thumbnail_router
from app.routes.video_routes import router as video_router
from app.routes.bgm_routes import router as bgm_router
from app.routes.youtube_upload_routes import router as youtube_upload_router
from app.routes.youtube_oauth_routes import router as youtube_oauth_router
from app.routes.cinematic_routes import router as cinematic_router
from app.routes.processing_queue_routes import router as queue_router
from app.services.processing_queue_service import processing_queue
from app.routes.instagram_routes import router as instagram_router
from app.routes.comedy_routes import router as comedy_router
from app.routes.fan_theory_routes import router as fan_theory_router
from app.routes.visual_edition_routes import router as visual_edition_router
from app.routes.vedaverse_bridge_routes import router as vedaverse_bridge_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# Initialize DB
init_db()

app = FastAPI(
    title=settings.app_name,
    description="Backend API for AI Movie Suggestion and Group Shorts Video Studio",
    version="1.0.0",
)

# CORS Middleware - allows access from web browsers, mobile phones, and Vercel
raw_origins = os.getenv("CORS_ORIGINS", "*").strip()
if raw_origins == "*" and settings.allowed_origins:
    allow_origins = settings.allowed_origins
elif raw_origins != "*":
    allow_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
else:
    allow_origins = ["*"]

_AUTH_EXEMPT_PATHS = {
    "/",
    "/api/health",
    "/api/auth/status",
    "/api/auth/verify",
    "/api/youtube/oauth/callback",
    "/api/instagram/oauth/callback",
    "/docs",
    "/openapi.json",
    "/redoc",
}


@app.middleware("http")
async def studio_access_middleware(request: Request, call_next):
    path = request.url.path
    is_protected_prefix = path.startswith("/api/") or path.startswith("/storage/") or path == "/storage"
    if (
        settings.studio_access_key
        and request.method != "OPTIONS"
        and is_protected_prefix
        and path not in _AUTH_EXEMPT_PATHS
        and not has_valid_studio_key(request)
    ):
        return JSONResponse(status_code=401, content={"detail": "Studio access key required."})
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Routes
app.include_router(suggestion_router, prefix="/api")
app.include_router(project_router, prefix="/api")
app.include_router(script_router, prefix="/api")
app.include_router(voice_router, prefix="/api")
app.include_router(trailer_router, prefix="/api")
app.include_router(scene_router, prefix="/api")
app.include_router(thumbnail_router, prefix="/api")
app.include_router(video_router, prefix="/api")
app.include_router(bgm_router, prefix="/api")
app.include_router(youtube_upload_router, prefix="/api")
app.include_router(youtube_oauth_router, prefix="/api")
app.include_router(cinematic_router, prefix="/api")
app.include_router(queue_router, prefix="/api")
app.include_router(instagram_router, prefix="/api")
app.include_router(comedy_router, prefix="/api")
app.include_router(fan_theory_router, prefix="/api")
app.include_router(visual_edition_router, prefix="/api")
app.include_router(vedaverse_bridge_router, prefix="/api")


@app.on_event('startup')
def start_processing_queue():
    from app.services.visual_edition_service import visual_editions
    visual_editions.recover_interrupted()
    from app.services.fan_theory_service import fan_theory_service
    fan_theory_service.start_worker()
    from app.services.comedy_shorts_service import comedy_shorts_service
    comedy_shorts_service.recover_interrupted()
    processing_queue.start_worker()
    from app.services.publishing_automation_service import publishing_automation
    publishing_automation.start_worker()
    from app.services.media_archive_service import media_archive_service
    media_archive_service.start_worker()
    from app.services.instagram_publish_service import instagram_publisher
    instagram_publisher.start_worker()
    hf_sync_service.start_worker()


@app.on_event('shutdown')
def flush_hf_backup():
    hf_sync_service.sync_now()


from app.routes.publishing_automation_routes import router as publishing_automation_router
app.include_router(publishing_automation_router, prefix='/api')

# Static files for local media access
app.mount("/storage", StaticFiles(directory=str(settings.storage_path)), name="storage")


@app.get("/")
def root():
    return {
        "status": "online",
        "app": settings.app_name,
        "docs": "/docs",
        "endpoints": [
            "/api/suggestions/categories",
            "/api/suggestions/suggest",
            "/api/suggestions/search",
            "/api/projects",
        ],
    }


@app.get("/api/health")
def health():
    return {"status": "healthy", "database": "connected"}


@app.get("/api/auth/status")
def auth_status():
    return {
        "auth_required": bool(settings.studio_access_key),
        "hf_sync_configured": hf_sync_service.configured,
    }


@app.post("/api/auth/verify")
def auth_verify(request: Request):
    if settings.studio_access_key and not has_valid_studio_key(request):
        return JSONResponse(status_code=401, content={"valid": False, "detail": "Invalid studio access key."})
    return {"valid": True}


@app.post("/api/system/sync-backup")
def sync_backup():
    return hf_sync_service.sync_now()
