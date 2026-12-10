from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.routes.youtube_security import require_local_request
from app.services.visual_edition_service import visual_editions

router = APIRouter(prefix='/fan-theories/visual-editions', tags=['Visual Editions'], dependencies=[Depends(require_local_request)])


class CreateVisualEdition(BaseModel):
    source_project_id: int = Field(gt=0)
    artwork_count: int = Field(default=2, ge=0, le=2)
    editing_style: Literal['cinematic', 'chapter_evidence'] = 'chapter_evidence'


@router.get('')
def list_editions():
    return visual_editions.list()


@router.post('')
def create_edition(payload: CreateVisualEdition):
    try:
        return visual_editions.create(payload.source_project_id, payload.artwork_count,
                                      editing_style=payload.editing_style)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post('/{pid}/retry')
def retry_edition(pid: int):
    try:
        visual_editions.start(pid)
        return {'project_id': pid}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post('/{pid}/refresh-render')
def refresh_edition(pid: int):
    try:
        visual_editions.start(pid, rerender=True)
        return {'project_id': pid}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
