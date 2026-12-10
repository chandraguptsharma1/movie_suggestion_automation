"""Durable post-upload backup and conservative, backup-gated resource retention."""
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path

import requests
from app.config import settings
from app.database import DB_PATH, project_repo
from app.services.youtube_upload_service import youtube_upload_service

logger = logging.getLogger(__name__)
BACKUP_DELAY = 600
RETENTION = 2 * 24 * 60 * 60


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


class CloudinaryArchive:
    def __init__(self, config=None, session=None):
        self.config = config or settings
        self.http = session or requests.Session()

    @property
    def configured(self):
        return bool(self.config.cloudinary_cloud_name and self.config.cloudinary_api_key and self.config.cloudinary_api_secret)

    def options(self):
        return dict(cloud_name=self.config.cloudinary_cloud_name, api_key=self.config.cloudinary_api_key,
                    api_secret=self.config.cloudinary_api_secret, secure=True, timeout=300)

    def download(self, record):
        from urllib.parse import urlsplit
        parsed = urlsplit(record['video_url'])
        if parsed.scheme != 'https' or parsed.hostname != 'res.cloudinary.com':
            raise ValueError('Invalid Cloudinary delivery URL; local resources retained.')
        response = self.http.get(record['video_url'], stream=True, timeout=(20, 300))
        if not response.ok:
            response.close()
            raise ValueError('Cloudinary backup is not readable; local resources retained.')
        return response

    def verify(self, record):
        sha, size = hashlib.sha256(), 0
        with self.download(record) as response:
            for chunk in response.iter_content(1024 * 1024):
                sha.update(chunk)
                size += len(chunk)
        if size != record['size_bytes'] or sha.hexdigest() != record['sha256']:
            raise ValueError('Cloudinary video read-back checksum/size mismatch. Local resources retained.')

    def upload(self, record, source):
        import cloudinary.api
        import cloudinary.uploader
        from cloudinary.exceptions import NotFound
        public_id = record['public_id']
        try:
            # Retry after a lost response finds the same asset, rather than making a duplicate.
            result = cloudinary.api.resource(public_id, resource_type='video', **self.options())
        except NotFound:
            result = cloudinary.uploader.upload_large(str(source), resource_type='video',
                public_id=public_id, overwrite=False, unique_filename=False,
                use_filename=False, chunk_size=20 * 1024 * 1024,
                context={'project_id': str(record['project_id']), 'youtube_video_id': record['youtube_video_id']},
                **self.options())
        if result.get('public_id') != public_id or result.get('bytes') != record['size_bytes'] or not result.get('secure_url'):
            raise ValueError('Cloudinary upload identity/size verification failed. Local resources retained.')
        record['video_url'] = result['secure_url']
        record['asset_id'] = result.get('asset_id')
        self.verify(record)


class MediaArchiveService:
    def __init__(self, db_path=None, repository=None, uploader=None, remote=None, storage=None, clock=None):
        self.db_path = Path(db_path or DB_PATH)
        self.repository = repository or project_repo
        self.uploader = uploader or youtube_upload_service
        self.remote = remote or CloudinaryArchive()
        self.storage = Path(storage or settings.storage_path).resolve()
        self.clock = clock or time.time
        self.thread = None
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS media_archives (
                project_id INTEGER PRIMARY KEY, video_id TEXT NOT NULL, uploaded_at REAL NOT NULL,
                next_check REAL NOT NULL DEFAULT 0, state TEXT NOT NULL, record TEXT,
                error TEXT, cleaned_at REAL, updated_at REAL NOT NULL)''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.db_path), timeout=20)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, pid):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute('SELECT * FROM media_archives WHERE project_id=?', (pid,)).fetchone()
        if not row:
            return None
        row = dict(row)
        row['record'] = json.loads(row['record']) if row['record'] else None
        return row

    def update(self, pid, state, error=None, record=None, cleaned_at=None, delay=900):
        with self.connect() as db:
            db.execute('''UPDATE media_archives SET state=?,error=?,record=COALESCE(?,record),
                cleaned_at=COALESCE(?,cleaned_at),next_check=?,updated_at=? WHERE project_id=?''',
                (state, error, json.dumps(record, ensure_ascii=False) if record else None,
                 cleaned_at, self.clock() + delay, self.clock(), pid))
        project = self.repository.get_by_id(pid)
        if project:
            row = self.get(pid)
            self.repository.update(pid, {'archive_json': {
                'state': state, 'video_url': (row['record'] or {}).get('video_url'),
                'uploaded_at': row['uploaded_at'], 'cleanup_due_at': row['uploaded_at'] + RETENTION,
                'cleaned_at': row['cleaned_at'], 'error': error}})

    def enroll(self, pid, job):
        if not job.get('video_id') or job.get('running'):
            return
        with self.connect() as db:
            existing = db.execute('SELECT video_id FROM media_archives WHERE project_id=?', (pid,)).fetchone()
            if existing and existing[0] != job['video_id']:
                raise ValueError('Upload identity changed; automatic cleanup stopped.')
            # Legacy uploads had no completion timestamp. Start a full two-day grace period now.
            stamp = datetime.fromisoformat(job['uploaded_at'].replace('Z', '+00:00')).timestamp() if job.get('uploaded_at') else self.clock()
            db.execute('''INSERT OR IGNORE INTO media_archives
                (project_id,video_id,uploaded_at,next_check,state,updated_at) VALUES(?,?,?,?,'WAITING_BACKUP',?)''',
                (pid, job['video_id'], stamp, stamp + BACKUP_DELAY if job.get('uploaded_at') else self.clock(), self.clock()))
            if not job.get('uploaded_at'):
                db.execute("UPDATE media_archives SET next_check=MIN(next_check, ?) WHERE project_id=? AND state='WAITING_BACKUP'",
                           (self.clock(), pid))

    def tick(self, pid):
        row = self.get(pid)
        if not row or row['state'] == 'CLEANED' or row['next_check'] > self.clock():
            return
        try:
            if not self.remote.configured:
                self.update(pid, 'WAITING_CONFIG', 'Configure Cloudinary credentials in backend/.env. Local files retained.')
                return
            job = self.uploader.status(pid)
            if not job or job.get('running') or job.get('video_id') != row['video_id']:
                raise ValueError('Upload identity/running state could not be verified. Local files retained.')
            project = self.repository.get_by_id(pid)
            if not project or project.get('status') != 'COMPLETED':
                raise ValueError('Project is being processed or is missing. Local files retained.')
            record = row['record']
            if not record:
                # Back up the immutable bytes actually sent to YouTube, never a later re-render.
                source = self.uploader.root / str(pid) / 'upload.mp4'
                if not source.is_file():
                    raise ValueError('Original YouTube upload snapshot missing. Local files retained.')
                sha = digest(source)
                folder = self.remote.config.cloudinary_video_folder.strip('/')
                public_id = f"{folder}/{row['video_id']}/{sha}"
                record = {
                    'youtube_video_id': row['video_id'], 'project_id': pid, 'job_code': project['job_code'],
                    'title': job.get('title') or project['title'], 'provider': 'cloudinary', 'public_id': public_id,
                    'sha256': sha, 'size_bytes': source.stat().st_size,
                    'movie_details': job.get('archive_movie_details') or project.get('movies_json') or [],
                    'review_details': job.get('archive_review_details') or project.get('script_data_json') or {},
                    'youtube_url': 'https://www.youtube.com/watch?v=' + row['video_id'],
                    'uploaded_at': datetime.fromtimestamp(row['uploaded_at'], timezone.utc).isoformat(),
                }
                self.update(pid, 'BACKING_UP', delay=0)
                self.remote.upload(record, source)
                self.update(pid, 'BACKED_UP', record=record, delay=0)
            if self.clock() < row['uploaded_at'] + RETENTION:
                self.update(pid, 'BACKED_UP', delay=max(1, row['uploaded_at'] + RETENTION - self.clock()))
                return
            # A successful upload days ago is insufficient: re-read remote bytes before deletion.
            self.remote.verify(record)
            current_video = Path(project.get('final_video_path') or '')
            if not current_video.is_file() or digest(current_video) != record['sha256']:
                raise ValueError('Current render differs from uploaded backup; local resources retained.')
            self.cleanup(pid)
            self.update(pid, 'CLEANED', cleaned_at=self.clock())
        except Exception as exc:
            message = str(exc) if isinstance(exc, ValueError) else f'Cloudinary backup/cleanup incomplete ({type(exc).__name__}); check server connection, credentials and account limits. Remaining local resources retained.'
            if type(exc).__module__.startswith('cloudinary'):
                message = 'Cloudinary: ' + str(exc)[:500]
                for secret in (self.remote.config.cloudinary_api_key, self.remote.config.cloudinary_api_secret):
                    if secret:
                        message = message.replace(secret, '[redacted]')
                message += ' Local resources retained.'
                if any(term in str(exc).lower() for term in ('getaddrinfo', 'nameresolutionerror', 'failed to resolve')):
                    message = 'Cloudinary network/DNS unavailable. Retrying in 15 minutes; local resources retained.'
            logger.warning('Media archive project %s: %s', pid, message)
            self.update(pid, 'RETRY_PENDING', message)

    def cleanup(self, pid):
        pid = int(pid)
        project = self.repository.get_by_id(pid)
        final_dir = self.storage / 'final_videos' / f'project_{pid}'
        targets = [self.storage / kind / f'project_{pid}' for kind in ('source_videos', 'audio')]
        targets += [final_dir / name for name in ('segments', 'concatenated_scenes.mp4', 'all_sources_concat.mp4')]
        targets += list(final_dir.glob('.render_*.mp4'))
        # Plan/validate all paths before any deletion. Never remove the DB, shared music, final export or thumbnail.
        protected = [Path(project[key]).resolve() for key in ('final_video_path', 'thumbnail_path') if project.get(key)]
        snapshot = self.uploader.root / str(pid) / 'upload.mp4'
        root = self.uploader.root.resolve()
        if snapshot.is_symlink() or not snapshot.resolve().is_relative_to(root):
            raise ValueError('Unsafe upload snapshot path; local resources retained.')
        for target in targets:
            resolved = target.resolve()
            if not resolved.is_relative_to(self.storage) or target.is_symlink() or getattr(target, 'is_junction', lambda: False)() or any(
                    p == resolved or p.is_relative_to(resolved) for p in protected):
                raise ValueError('Unsafe cleanup path; local resources retained.')
            if target.is_dir() and any(p.is_symlink() or getattr(p, 'is_junction', lambda: False)() for p in target.rglob('*')):
                raise ValueError('Cleanup directory contains a link; local resources retained.')
        # Other cinematic/long projects may still use these downloads. Skip shared dependencies.
        with self.connect() as db:
            others = db.execute('SELECT * FROM projects WHERE id != ?', (pid,)).fetchall()
        serialized = json.dumps(others, default=str).replace('\\\\', '/').replace('\\', '/').casefold()
        for target in targets:
            if target.as_posix().casefold() in serialized:
                continue
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        snapshot.unlink(missing_ok=True)

    def start_worker(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._worker, name='media-archive', daemon=True)
        self.thread.start()

    def _worker(self):
        # One worker across server processes; restart resumes the persisted archive records.
        with Path(str(self.db_path) + '.archive.lock').open('a+b') as lock:
            lock.write(b'0'); lock.flush()
            while True:
                try:
                    lock.seek(0)
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    threading.Event().wait(30)
            while True:
                try:
                    for directory in self.uploader.root.iterdir() if self.uploader.root.exists() else []:
                        if directory.is_dir() and directory.name.isdecimal():
                            pid = int(directory.name)
                            try:
                                job = self.uploader.status(pid)
                                if job:
                                    self.enroll(pid, job)
                                    self.tick(pid)
                            except Exception:
                                logger.warning('Archive enrollment failed for project %s', pid)
                except Exception:
                    logger.exception('Archive worker will retry')
                threading.Event().wait(60)


media_archive_service = MediaArchiveService()
