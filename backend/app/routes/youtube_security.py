import hmac
from urllib.parse import urlsplit
from fastapi import HTTPException, Request

from app.config import settings


def extract_studio_key(request: Request) -> str:
    header_key = (request.headers.get("x-studio-key") or "").strip()
    if header_key:
        return header_key
    auth = (request.headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (request.query_params.get("studio_key") or "").strip()


def has_valid_studio_key(request: Request) -> bool:
    expected = settings.studio_access_key
    if not expected:
        return False
    provided = extract_studio_key(request)
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


def is_trusted_origin(origin: str) -> bool:
    if not origin:
        return False
    parsed = urlsplit(origin.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if parsed.hostname in ("localhost", "127.0.0.1"):
        return True
    normalized = f"{parsed.scheme}://{parsed.netloc}".rstrip("/").lower()
    return any(allowed.lower() == normalized for allowed in settings.allowed_origins)


def require_local_request(request: Request):
    """Authorize local requests or remote requests authenticated with STUDIO_ACCESS_KEY."""
    if settings.studio_access_key:
        if not has_valid_studio_key(request):
            raise HTTPException(status_code=401, detail="Studio access key required.")
        origin = request.headers.get("origin")
        if origin and settings.allowed_origins and not is_trusted_origin(origin):
            raise HTTPException(status_code=403, detail="Untrusted request origin.")
        return

    if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Use YouTube upload from the local application.")
    origin = request.headers.get("origin")
    if origin and not is_trusted_origin(origin):
        raise HTTPException(status_code=403, detail="Untrusted YouTube request origin.")
