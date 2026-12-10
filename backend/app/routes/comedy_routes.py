from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path
from app.database import project_repo
from app.services.comedy_shorts_service import ComedyPlan, comedy_shorts_service as service, doomsday_preset

router = APIRouter(prefix='/comedy-shorts', tags=['Comedy Shorts'])


@router.get('/preset')
def preset():
    return doomsday_preset().model_dump()


@router.get('')
def list_comedy():
    return [p for p in project_repo.list_all(limit=1000) if (p.get('script_data_json') or {}).get('mode') == 'dual_comedy']


@router.post('')
def create(plan: ComedyPlan):
    try:
        return service.create(plan)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get('/{pid}')
def get(pid: int):
    try:
        return service.get(pid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put('/{pid}')
def save(pid: int, plan: ComedyPlan):
    get(pid)
    try:
        return service.save(pid, plan)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post('/{pid}/render')
def render(pid: int):
    get(pid)
    try:
        return service.start(pid)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get('/{pid}/video')
def video(pid: int):
    project = get(pid)
    path = project.get('final_video_path')
    if project['status'] != 'COMEDY_READY' or not path or not Path(path).is_file():
        raise HTTPException(404, 'Video is not ready yet.')
    return FileResponse(path, media_type='video/mp4', filename=f'comedy_short_{pid}.mp4')
