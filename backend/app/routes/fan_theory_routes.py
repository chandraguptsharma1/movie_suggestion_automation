from fastapi import APIRouter, Depends, HTTPException
from app.routes.youtube_security import require_local_request
from app.services.fan_theory_service import TheoryAutomation, fan_theory_service as service

router = APIRouter(prefix='/fan-theories', tags=['Fan Theories'], dependencies=[Depends(require_local_request)])


@router.get('')
def overview():
    return service.overview()


@router.post('/automations')
def create(config: TheoryAutomation):
    return service.save(config)


@router.put('/automations/{aid}')
def update(aid: int, config: TheoryAutomation):
    try:
        return service.save(config, aid)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post('/automations/{aid}/scan')
def scan(aid: int):
    try:
        service.scan_now(aid)
        return {'queued': True}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post('/jobs/{jid}/retry')
def retry(jid: int):
    try:
        service.retry(jid)
        return {'queued': True}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
