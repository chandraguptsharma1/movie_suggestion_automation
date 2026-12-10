import json
import logging
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from app.routes.youtube_security import require_local_request
from app.services.instagram_oauth_service import instagram_oauth as oauth
from app.services.instagram_publish_service import instagram_publisher as publisher

router = APIRouter(prefix='/instagram', tags=['Instagram'])
local = [Depends(require_local_request)]


class RedactCallback(logging.Filter):
    def filter(self, record):
        if isinstance(record.args, tuple) and len(record.args) == 5:
            args = list(record.args)
            if '/instagram/oauth/callback?' in str(args[2]):
                args[2] = str(args[2]).split('?', 1)[0]
                record.args = tuple(args)
        return True


logging.getLogger('uvicorn.access').addFilter(RedactCallback())


def call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=502, detail='Instagram operation could not finish. Check connection and backend setup.') from None


@router.get('/account', dependencies=local)
def account():
    return oauth.account()


@router.post('/oauth/start', dependencies=local)
def start(request: Request):
    return call(oauth.begin, request.headers.get('origin') or 'http://localhost:3001')


@router.get('/oauth/callback', response_class=HTMLResponse)
def callback(code: str = '', state: str = '', error: str = ''):
    headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'}
    try:
        origin = oauth.complete(code if not error else '', state)
        safe_origin = json.dumps(origin).replace('<', '\\u003c')
        return HTMLResponse('<p>Instagram connected. You can close this window.</p><script>'
            f'if(window.opener) window.opener.postMessage({{type:"instagram-connected"}}, {safe_origin});'
            'window.close();</script>', headers=headers)
    except Exception:
        return HTMLResponse('<p>Instagram connection failed. Check the selected account, Meta app settings and callback URL, then reconnect from the app.</p>', status_code=400, headers=headers)


@router.post('/oauth/disconnect', dependencies=local)
def disconnect():
    oauth.disconnect()
    return {'success': True}


class ReelRequest(BaseModel):
    caption: str = Field(default='', max_length=2200)
    publish_at: str | None = None
    share_to_feed: bool = True


@router.get('/{project_id}', dependencies=local)
def status(project_id: int):
    call(publisher.project, project_id)
    return {'job': publisher.public(publisher.load(project_id))}


@router.post('/{project_id}', dependencies=local)
def enqueue(project_id: int, payload: ReelRequest):
    return call(publisher.enqueue, project_id, **payload.model_dump())


@router.post('/{project_id}/cancel', dependencies=local)
def cancel(project_id: int):
    return call(publisher.cancel, project_id)


@router.get('/{project_id}/cover', dependencies=local)
def cover(project_id: int):
    job = publisher.load(project_id)
    path = job['cover_path'] if job and job['state'] != 'CANCELLED' else call(publisher.cover_path, project_id)
    return FileResponse(path, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})


@router.post('/{project_id}/cover', dependencies=local)
def upload_cover(project_id: int, file: UploadFile = File(...)):
    contents = file.file.read(10 * 1024 * 1024 + 1)
    call(publisher.set_cover, project_id, contents)
    return {'success': True}
