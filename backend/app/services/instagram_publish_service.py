"""Persistent local Reel scheduler. Remote mutations are recorded before sending."""
import io
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageOps
from app.config import BACKEND_ROOT, settings
from app.database import DB_PATH, project_repo
from app.services.instagram_oauth_service import instagram_oauth

logger = logging.getLogger(__name__)
TERMINAL = {'PUBLISHED', 'PUBLISHED_UNCONFIRMED', 'NEEDS_ATTENTION', 'MISSED', 'CANCELLED'}


class InstagramMedia:
    def upload(self, source, public_id, resource_type):
        import cloudinary.uploader
        import cloudinary.api
        from cloudinary.exceptions import NotFound
        options = dict(cloud_name=settings.cloudinary_cloud_name, api_key=settings.cloudinary_api_key,
            api_secret=settings.cloudinary_api_secret, secure=True, timeout=300)
        try:
            result = cloudinary.api.resource(public_id, resource_type=resource_type, **options)
        except NotFound:
            upload = cloudinary.uploader.upload_large if resource_type == 'video' else cloudinary.uploader.upload
            result = upload(str(source), resource_type=resource_type, public_id=public_id,
                overwrite=False, unique_filename=False, **options)
        if result.get('public_id') != public_id or result.get('bytes') != source.stat().st_size:
            raise ValueError('Instagram media upload verification failed.')
        url = result.get('secure_url', '')
        if not url.startswith('https://res.cloudinary.com/'):
            raise ValueError('Instagram needs a public HTTPS media URL.')
        return url


class InstagramPublishService:
    def __init__(self, db_path=None, root=None, repository=None, oauth=None, remote=None, clock=None):
        self.db_path = Path(db_path or DB_PATH)
        self.root = Path(root or settings.instagram_private_dir / 'uploads')
        self.repository = repository or project_repo
        self.oauth = oauth or instagram_oauth
        self.remote = remote or InstagramMedia()
        self.clock = clock or time.time
        self.lock = threading.RLock()
        self.thread = None
        with self.connection() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS instagram_jobs (project_id INTEGER PRIMARY KEY, data TEXT NOT NULL)')

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def load(self, pid):
        with self.connection() as conn:
            row = conn.execute('SELECT data FROM instagram_jobs WHERE project_id=?', (pid,)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, job):
        job['updated_at'] = self.clock()
        with self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            current = conn.execute('SELECT data FROM instagram_jobs WHERE project_id=?', (job['project_id'],)).fetchone()
            if not current:
                return
            stored = json.loads(current[0])
            if stored['state'] == 'CANCELLED' or stored['asset_key'] != job['asset_key']:
                return
            conn.execute('UPDATE instagram_jobs SET data=? WHERE project_id=?', (json.dumps(job), job['project_id']))

    @staticmethod
    def public(job):
        if job is None:
            return None
        return {key: val for key, val in job.items() if key not in ('video_path', 'cover_path', 'video_url', 'cover_url', 'asset_key')}

    def project(self, pid):
        project = self.repository.get_by_id(pid)
        if not project:
            raise ValueError('Project not found.')
        return project

    @staticmethod
    def path(raw):
        path = Path(raw)
        return path if path.is_absolute() else BACKEND_ROOT / path

    def cover_path(self, pid):
        custom = self.root / 'covers' / f'{pid}.jpg'
        if custom.is_file():
            return custom
        raw = self.project(pid).get('thumbnail_path')
        if not raw or not self.path(raw).is_file():
            raise ValueError('Generate a project thumbnail or upload an Instagram cover first.')
        return self.path(raw)

    @staticmethod
    def write_cover(source, target):
        with Image.open(source) as image:
            if image.width * image.height > 40_000_000:
                raise ValueError('Cover image is too large.')
            image = ImageOps.exif_transpose(image).convert('RGB')
            image = ImageOps.fit(image, (1080, 1920), method=Image.Resampling.LANCZOS)
            image.save(target, 'JPEG', quality=92)

    def set_cover(self, pid, contents):
        self.project(pid)
        if len(contents) > 10 * 1024 * 1024:
            raise ValueError('Cover must be an image smaller than 10 MB.')
        with self.lock:
            job = self.load(pid)
            if job and job['state'] != 'CANCELLED':
                raise ValueError('Cancel the queued Reel before changing its cover. Published covers cannot be edited here.')
            directory = self.root / 'covers'
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / f'{pid}.jpg'
            temporary = target.with_suffix('.tmp')
            self.write_cover(io.BytesIO(contents), temporary)
            temporary.replace(target)

    def enqueue(self, pid, caption, publish_at=None, share_to_feed=True):
        previous = self.load(pid)
        if previous and previous['state'] != 'CANCELLED':
            return self.public(previous)
        if len(caption) > 2200:
            raise ValueError('Instagram caption must be at most 2200 characters.')
        due = self.clock()
        if publish_at:
            try:
                parsed = datetime.fromisoformat(publish_at.replace('Z', '+00:00'))
            except ValueError:
                raise ValueError('Invalid Instagram schedule date.') from None
            if parsed.tzinfo is None:
                raise ValueError('Schedule must include a timezone.')
            due = parsed.timestamp()
            if due <= self.clock():
                raise ValueError('Choose a future schedule time.')
        credentials = self.oauth.credentials()
        if not self.oauth.account()['media_configured']:
            raise ValueError('Configure Cloudinary to serve the video and cover to Instagram.')
        project = self.project(pid)
        raw = project.get('final_video_path')
        if project.get('status') != 'COMPLETED' or not raw or not self.path(raw).is_file():
            raise ValueError('Complete the final video export first.')
        source = self.path(raw)
        if source.stat().st_size > 1_000_000_000:
            raise ValueError('Instagram video must be smaller than 1 GB.')
        self.validate_video(source)
        with self.lock, self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            previous = conn.execute('SELECT data FROM instagram_jobs WHERE project_id=?', (pid,)).fetchone()
            if previous and json.loads(previous[0])['state'] != 'CANCELLED':
                return self.public(json.loads(previous[0]))
            asset_key = f'movie-suggestion/instagram/{pid}/{uuid.uuid4().hex}'
            directory = self.root / str(pid) / asset_key.rsplit('/', 1)[1]
            directory.mkdir(parents=True, exist_ok=True)
            video, cover = directory / 'video.mp4', directory / 'cover.jpg'
            self.write_cover(self.cover_path(pid), cover)
            shutil.copyfile(source, video)
            job = {'project_id': pid, 'state': 'QUEUED', 'caption': caption,
                'publish_at': datetime.fromtimestamp(due, timezone.utc).isoformat(), 'due': due,
                'scheduled': bool(publish_at), 'share_to_feed': share_to_feed,
                'user_id': credentials['user_id'], 'username': credentials['username'],
                'video_path': str(video), 'cover_path': str(cover), 'asset_key': asset_key,
                'created_at': self.clock(), 'updated_at': self.clock(), 'next_check': 0,
                'cover_state': 'SELECTED', 'error': ''}
            conn.execute('INSERT INTO instagram_jobs VALUES (?,?) ON CONFLICT(project_id) DO UPDATE SET data=excluded.data', (pid, json.dumps(job)))
            return self.public(job)

    @staticmethod
    def validate_video(source):
        result = subprocess.run([settings.ffprobe_binary, '-v', 'error', '-show_format', '-show_streams',
            '-of', 'json', str(source)], capture_output=True, text=True, timeout=30, check=True)
        info = json.loads(result.stdout)
        if not any(stream.get('codec_type') == 'video' for stream in info.get('streams', [])):
            raise ValueError('Export has no video stream.')
        duration = float(info.get('format', {}).get('duration', 0))
        if not 3 <= duration <= 900:
            raise ValueError('Instagram Reel must be between 3 seconds and 15 minutes.')

    @staticmethod
    def prepare_video(source):
        target = source.with_name('instagram.mp4')
        if target.is_file():
            return target
        temporary = source.with_name('instagram.preparing.mp4')
        try:
            subprocess.run([settings.ffmpeg_binary, '-y', '-i', str(source), '-map', '0:v:0', '-map', '0:a:0?',
                '-vf', 'scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1',
                '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', '30',
                '-maxrate', '20M', '-bufsize', '40M', '-c:a', 'aac', '-ar', '48000', '-b:a', '128k',
                '-movflags', '+faststart', '-threads', '2', str(temporary)],
                capture_output=True, timeout=1800, check=True)
        except (subprocess.SubprocessError, OSError):
            raise ValueError('Instagram video conversion failed. Check FFmpeg and available disk space.') from None
        if temporary.stat().st_size > 1_000_000_000:
            raise ValueError('Converted Instagram video exceeds 1 GB.')
        temporary.replace(target)
        return target

    def cancel(self, pid):
        with self.lock, self.connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT data FROM instagram_jobs WHERE project_id=?', (pid,)).fetchone()
            if not row:
                raise ValueError('No Instagram job found.')
            job = json.loads(row[0])
            if job['state'] not in ('QUEUED', 'MISSED', 'CANCELLED'):
                raise ValueError('Publishing preparation has started. This job cannot be cancelled safely here.')
            job.update(state='CANCELLED', updated_at=self.clock())
            conn.execute('UPDATE instagram_jobs SET data=? WHERE project_id=?', (json.dumps(job), pid))
            return self.public(job)

    def tick(self, pid):
        with self.lock:
            job = self.load(pid)
            if not job or job['state'] in TERMINAL or job.get('next_check', 0) > self.clock():
                return
            try:
                # A restart after a mutation may mean the response was lost. Never send it again.
                if job['state'] in ('CREATING', 'PUBLISHING'):
                    if job['state'] == 'PUBLISHING' and self.oauth.api('GET', job['container_id'], fields='status_code').get('status_code') == 'PUBLISHED':
                        job.update(state='PUBLISHED_UNCONFIRMED', error='Instagram confirms publication; media ID was lost. Verify the Reel on your profile.', cover_state='SUBMITTED')
                    else:
                        job.update(state='NEEDS_ATTENTION', error='Instagram response was uncertain. Verify the profile before any manual repost.')
                    self.save(job)
                    return
                if job['scheduled'] and self.clock() > job['due'] + 900:
                    job.update(state='MISSED', error='Scheduled time missed by more than 15 minutes. Cancel and choose a new time.')
                    self.save(job)
                    return
                if self.clock() < job['due'] - 600:
                    return
                credentials = self.oauth.credentials()
                if credentials['user_id'] != job['user_id']:
                    raise ValueError('Reconnect the original Instagram account for this Reel.')
                if job['state'] in ('QUEUED', 'PREPARING'):
                    if job['state'] == 'QUEUED':
                        with self.connection() as conn:
                            conn.execute('BEGIN IMMEDIATE')
                            current = conn.execute('SELECT data FROM instagram_jobs WHERE project_id=?', (pid,)).fetchone()
                            if not current or json.loads(current[0])['state'] != 'QUEUED' or json.loads(current[0])['asset_key'] != job['asset_key']:
                                return
                            job['state'] = 'PREPARING'
                            conn.execute('UPDATE instagram_jobs SET data=? WHERE project_id=?', (json.dumps(job), pid))
                    job.update(state='PREPARING', error='')
                    self.save(job)
                    if not job.get('video_url'):
                        source = self.prepare_video(Path(job['video_path']))
                        job['video_url'] = self.remote.upload(source, job['asset_key'] + '/video', 'video')
                        self.save(job)
                    if not job.get('cover_url'):
                        job['cover_url'] = self.remote.upload(Path(job['cover_path']), job['asset_key'] + '/cover', 'image')
                        self.save(job)
                    if job['scheduled'] and self.clock() > job['due'] + 900:
                        job.update(state='MISSED', error='Preparation exceeded the schedule grace period. Cancel and choose a new time.')
                        self.save(job)
                        return
                    job['state'] = 'CREATING'
                    self.save(job)
                    container = self.oauth.api('POST', job['user_id'] + '/media', media_type='REELS',
                        video_url=job['video_url'], cover_url=job['cover_url'], caption=job['caption'],
                        share_to_feed=str(job['share_to_feed']).lower())
                    job.update(container_id=container['id'], state='PROCESSING', cover_state='SUBMITTED', error='')
                    self.save(job)
                if job['state'] == 'PROCESSING':
                    status = self.oauth.api('GET', job['container_id'], fields='status_code,status')
                    code = status.get('status_code')
                    if code in ('ERROR', 'EXPIRED'):
                        job.update(state='NEEDS_ATTENTION', error='Instagram container ' + code + '. Check media requirements and permissions.')
                    elif code == 'PUBLISHED':
                        job.update(state='PUBLISHED_UNCONFIRMED', error='Container already published. Verify the Reel on Instagram.')
                    elif code == 'FINISHED' and self.clock() >= job['due']:
                        job['state'] = 'PUBLISHING'
                        self.save(job)
                        published = self.oauth.api('POST', job['user_id'] + '/media_publish', creation_id=job['container_id'])
                        job.update(state='PUBLISHED', media_id=published['id'], published_at=self.clock(), error='')
                        self.save(job)
                    else:
                        job['next_check'] = self.clock() + 15
                    self.save(job)
            except Exception as exc:
                # Keep mutation markers for reconciliation on the next tick.
                job['error'] = str(exc) if isinstance(exc, ValueError) else 'Instagram request interrupted. Backend will recheck safely.'
                job['next_check'] = self.clock() + 60
                self.save(job)

    def start_worker(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self.worker, name='instagram-publishing', daemon=True)
        self.thread.start()

    def worker(self):
        # One publisher across backend processes/reloads. Crash releases the OS lock.
        with Path(str(self.db_path) + '.instagram.lock').open('a+b') as handle:
            if handle.tell() == 0:
                handle.write(b'0'); handle.flush()
            while True:
                try:
                    handle.seek(0)
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    threading.Event().wait(10)
            while True:
                try:
                    with self.connection() as conn:
                        ids = [row[0] for row in conn.execute('SELECT project_id FROM instagram_jobs')]
                    for pid in ids:
                        self.tick(pid)
                except Exception:
                    logger.warning('Instagram queue will retry; no new publish request sent.')
                threading.Event().wait(10)


instagram_publisher = InstagramPublishService()
