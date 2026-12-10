"""Bridge endpoint allowing VedaVerse Media Department to dispatch Shorts & topic jobs."""

import logging
import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database import project_repo
from app.models.schemas import CreateProjectRequest, MovieItem
from app.routes.project_routes import create_project
from app.services.processing_queue_service import processing_queue
from app.services.script_service import script_service
from app.services.tmdb_service import tmdb_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["VedaVerse Bridge"])


class VedaVerseRenderRequest(BaseModel):
    movie_title: str = Field(min_length=1, max_length=300)
    tmdb_id: Optional[int] = None
    year: Optional[str] = None
    overview: Optional[str] = ""
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    vote_average: Optional[float] = None
    trailer_url: Optional[str] = None
    shorts_topics: List[str] = Field(default_factory=list)
    long_topics: List[str] = Field(default_factory=list)
    script_outline: List[str] = Field(default_factory=list)
    auto_queue: bool = True


def _clean_search_title(raw_title: str) -> str:
    cleaned = re.split(r"\s+[—–-]\s+", raw_title.strip(), maxsplit=1)[0]
    cleaned = re.sub(r"\b(official|teaser|trailer|breakdown|lore|release window)\b", "", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip(" :-–—") or raw_title.strip()


def _resolve_movie(payload: VedaVerseRenderRequest) -> Dict[str, Any]:
    candidates: List[Dict[str, Any]] = []
    if payload.tmdb_id:
        trailers = tmdb_service.fetch_videos(payload.tmdb_id, "movie")
        movie = {
            "tmdb_id": payload.tmdb_id,
            "title": payload.movie_title.strip(),
            "year": payload.year or "",
            "overview": payload.overview or "",
            "poster_url": payload.poster_url,
            "backdrop_url": payload.backdrop_url,
            "vote_average": payload.vote_average or 7.5,
            "media_type": "movie",
            "trailers": trailers,
            "trailers_count": len(trailers),
        }
        return movie

    for query in dict.fromkeys([payload.movie_title.strip(), _clean_search_title(payload.movie_title)]):
        if not query:
            continue
        candidates = tmdb_service.search_multi(query, media_type="movie")
        if candidates:
            break

    if candidates:
        best = dict(candidates[0])
        if best.get("tmdb_id") and not best.get("trailers"):
            trailers = tmdb_service.fetch_videos(int(best["tmdb_id"]), best.get("media_type") or "movie")
            best["trailers"] = trailers
            best["trailers_count"] = len(trailers)
        return best

    fallback_trailers = []
    if payload.trailer_url and "youtube.com/watch" in payload.trailer_url:
        fallback_trailers.append({"url": payload.trailer_url, "name": "Trailer", "type": "Trailer", "official": True})

    return {
        "tmdb_id": payload.tmdb_id,
        "title": _clean_search_title(payload.movie_title),
        "year": payload.year or "2026",
        "overview": payload.overview or f"Latest trending cinematic release: {payload.movie_title}.",
        "poster_url": payload.poster_url,
        "backdrop_url": payload.backdrop_url,
        "vote_average": payload.vote_average or 8.0,
        "media_type": "movie",
        "trailers": fallback_trailers,
        "trailers_count": len(fallback_trailers),
    }


@router.post("/render")
def render_from_vedaverse(payload: VedaVerseRenderRequest) -> Dict[str, Any]:
    """Create a Movie Suggestion project, Shorts script, and queue 9:16 Shorts generation."""
    movie = _resolve_movie(payload)
    topic_notes_parts = []
    if payload.shorts_topics:
        topic_notes_parts.append("Shorts Topics:\n- " + "\n- ".join(payload.shorts_topics))
    if payload.long_topics:
        topic_notes_parts.append("Long Topics:\n- " + "\n- ".join(payload.long_topics))
    if payload.script_outline:
        topic_notes_parts.append("Outline:\n- " + "\n- ".join(payload.script_outline))
    notes = "\n\n".join(topic_notes_parts)

    created = create_project(
        CreateProjectRequest(
            title=f"Shorts: {movie['title']}",
            movies=[MovieItem(**movie)],
            notes=notes,
        )
    )
    proj_id = created["id"]

    script_data: Dict[str, Any] = {}
    script_text = ""
    try:
        script_data = script_service.generate_shorts_script(
            project_title=created.get("title") or movie["title"],
            movies=created.get("movies_json") or [movie],
            audience_reviews={},
            creator_notes=notes,
        )
        script_text = script_data.get("full_script") or ""
        project_repo.update(
            proj_id,
            {
                "script_text": script_text,
                "script_data_json": script_data,
                "status": "SCRIPT_READY",
                "progress_percent": 50,
            },
        )
    except Exception as exc:
        logger.warning("Bridge script generation failed for project %s: %s", proj_id, exc)

    queue_job = None
    if payload.auto_queue:
        try:
            queue_job = processing_queue.enqueue(movie, project_id=proj_id)
        except Exception as exc:
            logger.warning("Bridge queue enqueue failed for project %s: %s", proj_id, exc)

    return {
        "status": "queued" if queue_job else ("script_ready" if script_text else "created"),
        "project_id": proj_id,
        "job_code": created.get("job_code"),
        "title": created.get("title"),
        "movie": movie,
        "shorts_topics": payload.shorts_topics,
        "script_text": script_text,
        "script_data": script_data,
        "queue_job": queue_job,
    }
