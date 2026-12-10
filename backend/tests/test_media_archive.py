import hashlib
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.services.media_archive_service import MediaArchiveService, CloudinaryArchive, RETENTION


@pytest.fixture
def archive(tmp_path):
    storage = tmp_path / 'storage'
    source = storage / 'source_videos' / 'project_7'
    source.mkdir(parents=True)
    (source / 'trailer.mp4').write_bytes(b'trailer')
    video = storage / 'final_videos' / 'project_7' / 'review.mp4'
    video.parent.mkdir(parents=True)
    video.write_bytes(b'finished-video')
    thumbnail = storage / 'thumbnails' / 'cover.jpg'
    thumbnail.parent.mkdir(parents=True)
    thumbnail.write_bytes(b'cover')
    root = tmp_path / 'private'
    (root / '7').mkdir(parents=True)
    (root / '7' / 'upload.mp4').write_bytes(video.read_bytes())
    repo = Mock()
    project = dict(id=7, status='COMPLETED', job_code='TEST-7', title='Review',
                   final_video_path=str(video), thumbnail_path=str(thumbnail),
                   movies_json=[{'title': 'Movie', 'tmdb_id': 123}], script_data_json={'review': 'Hindi'})
    repo.get_by_id.return_value = project
    uploader = Mock(root=root)
    uploader.status.return_value = dict(video_id='youtube7', running=False, uploaded_at=datetime.fromtimestamp(1000, timezone.utc).isoformat())
    remote = Mock(configured=True, config=SimpleNamespace(cloudinary_video_folder='test/reviews'))
    def upload(record, source):
        record['video_url'] = 'https://res.cloudinary.com/test/video/upload/test.mp4'
    remote.upload.side_effect = upload
    svc = MediaArchiveService(tmp_path / 'state.db', repo, uploader, remote, storage, lambda: 1000)
    with svc.connect() as db:
        db.execute('CREATE TABLE projects(id INTEGER, source_videos_json TEXT)')
    svc.enroll(7, uploader.status(7))
    return svc, source, video, thumbnail


def test_delay_backup_persists_url_and_details_then_cleans_after_48_hours(archive):
    svc, source, video, thumbnail = archive
    svc.tick(7)
    svc.remote.upload.assert_not_called()
    svc.clock = lambda: 1601
    svc.tick(7)
    row = svc.get(7)
    assert row['state'] == 'BACKED_UP'
    assert row['record']['movie_details'][0]['tmdb_id'] == 123
    assert row['record']['video_url'].startswith('https://res.cloudinary.com/')
    assert row['record']['sha256'] == hashlib.sha256(video.read_bytes()).hexdigest()
    assert source.exists()
    svc.clock = lambda: 1000 + RETENTION - 1
    svc.tick(7)
    assert source.exists()
    svc.clock = lambda: 1000 + RETENTION + 1
    svc.tick(7)
    assert svc.get(7)['state'] == 'CLEANED'
    assert not source.exists()
    assert not (svc.uploader.root / '7' / 'upload.mp4').exists()
    assert video.exists() and thumbnail.exists()


@pytest.mark.parametrize('failure', ['upload', 'verification', 'missing_config', 'missing_snapshot', 'active_render', 'changed_render'])
def test_no_cleanup_on_backup_or_identity_failure(archive, failure):
    svc, source, video, thumbnail = archive
    svc.clock = lambda: 1000 + RETENTION + 1
    if failure == 'upload':
        svc.remote.upload.side_effect = RuntimeError('network')
    elif failure == 'verification':
        svc.remote.verify.side_effect = ValueError('checksum mismatch')
    elif failure == 'missing_config':
        svc.remote.configured = False
    elif failure == 'missing_snapshot':
        (svc.uploader.root / '7' / 'upload.mp4').unlink()
    elif failure == 'active_render':
        svc.repository.get_by_id.return_value['status'] = 'COMPOSING'
    elif failure == 'changed_render':
        video.write_bytes(b'newer video')
    svc.tick(7)
    assert source.exists() and video.exists() and thumbnail.exists()
    assert svc.get(7)['state'] != 'CLEANED'


def test_restart_reuses_backup_and_preserves_shared_downloads(archive):
    svc, source, video, thumbnail = archive
    svc.clock = lambda: 1601
    svc.tick(7)
    with svc.connect() as db:
        db.execute('INSERT INTO projects VALUES(?,?)', (8, str(source / 'trailer.mp4')))
    resumed = MediaArchiveService(svc.db_path, svc.repository, svc.uploader, svc.remote, svc.storage,
                                  lambda: 1000 + RETENTION + 1)
    resumed.tick(7)
    svc.remote.upload.assert_called_once()
    assert source.exists()
    assert resumed.get(7)['state'] == 'CLEANED'


def test_legacy_upload_gets_full_grace_period_and_never_starts_youtube_upload(archive):
    svc, *_ = archive
    svc.enroll(8, {'video_id': 'older', 'running': False})
    svc.clock = lambda: 2000
    svc.enroll(8, {'video_id': 'older', 'running': False})
    assert svc.get(8)['uploaded_at'] == 1000
    svc.uploader.start.assert_not_called()


def test_cleanup_rejects_escape_before_deleting_anything(archive, tmp_path):
    svc, source, *_ = archive
    outside = tmp_path / 'outside'
    outside.mkdir()
    for file in source.iterdir():
        file.unlink()
    source.rmdir()
    try:
        source.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('OS does not permit symlink creation')
    with pytest.raises(ValueError, match='Unsafe cleanup'):
        svc.cleanup(7)
    assert outside.exists()


def test_remote_readback_requires_identical_bytes():
    remote = CloudinaryArchive(config=SimpleNamespace())
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.iter_content.return_value = [b'wrong bytes']
    remote.download = Mock(return_value=response)
    with pytest.raises(ValueError, match='checksum/size'):
        remote.verify({'size_bytes': 1, 'sha256': 'wrong'})
