import io
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image
from app.services.instagram_publish_service import InstagramPublishService
from app.services.instagram_oauth_service import InstagramOAuthService


@pytest.fixture
def service(tmp_path, monkeypatch):
    source, cover = tmp_path / 'video.mp4', tmp_path / 'cover.jpg'
    source.write_bytes(b'video snapshot')
    Image.new('RGB', (200, 300), 'red').save(cover)
    repo, oauth, remote = Mock(), Mock(), Mock()
    repo.get_by_id.return_value = {'status': 'COMPLETED', 'final_video_path': str(source), 'thumbnail_path': str(cover)}
    oauth.credentials.return_value = {'user_id': '123', 'username': 'reelybee11'}
    oauth.account.return_value = {'media_configured': True}
    remote.upload.side_effect = lambda path, key, kind: 'https://res.cloudinary.com/test/' + key
    worker = InstagramPublishService(tmp_path / 'jobs.db', tmp_path / 'private', repo, oauth, remote, lambda: 1000000)
    monkeypatch.setattr(worker, 'validate_video', lambda _: None)
    monkeypatch.setattr(worker, 'prepare_video', lambda path: path)
    return worker


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def test_schedule_persists_and_defers_container_until_due_window(service):
    result = service.enqueue(1, 'Caption', stamp(1010000))
    service.tick(1)
    assert result['state'] == 'QUEUED'
    service.oauth.api.assert_not_called()
    service.remote.upload.assert_not_called()
    restored = InstagramPublishService(service.db_path, service.root, service.repository, service.oauth, service.remote, service.clock)
    assert restored.load(1)['due'] == 1010000


def test_duplicate_click_keeps_original_schedule_caption_and_snapshot(service):
    first = service.enqueue(1, 'First', stamp(1010000))
    second = service.enqueue(1, 'Second', stamp(1020000))
    assert second == first
    assert service.load(1)['caption'] == 'First'
    service.repository.get_by_id.return_value['final_video_path'] = 'missing'
    from pathlib import Path
    assert Path(service.load(1)['video_path']).read_bytes() == b'video snapshot'


def test_reel_uses_cover_and_publishes_exactly_once(service):
    service.enqueue(1, 'Review')
    service.oauth.api.side_effect = [{'id': 'container'}, {'status_code': 'FINISHED'}, {'id': 'reel'}]
    service.tick(1)
    job = service.load(1)
    assert job['state'] == 'PUBLISHED' and job['media_id'] == 'reel'
    create = service.oauth.api.call_args_list[0]
    assert create.kwargs['cover_url'].startswith('https://')
    assert create.kwargs['media_type'] == 'REELS'
    assert create.kwargs['caption'] == 'Review'
    service.tick(1)
    assert service.oauth.api.call_count == 3


def test_finished_container_waits_for_scheduled_time(service):
    service.enqueue(1, 'Review', stamp(1000500))
    service.oauth.api.side_effect = [{'id': 'container'}, {'status_code': 'FINISHED'}]
    service.tick(1)
    assert service.load(1)['state'] == 'PROCESSING'
    assert service.oauth.api.call_count == 2
    service.clock = lambda: 1000500
    service.oauth.api.side_effect = [{'status_code': 'FINISHED'}, {'id': 'reel'}]
    service.tick(1)
    assert service.load(1)['state'] == 'PUBLISHED'


def test_lost_publish_response_reconciles_without_reposting(service):
    service.enqueue(1, 'Review')
    service.oauth.api.side_effect = [{'id': 'container'}, {'status_code': 'FINISHED'}, TimeoutError()]
    service.tick(1)
    assert service.load(1)['state'] == 'PUBLISHING'
    service.clock = lambda: 1000061
    service.oauth.api.side_effect = [{'status_code': 'PUBLISHED'}]
    service.tick(1)
    assert service.load(1)['state'] == 'PUBLISHED_UNCONFIRMED'
    assert service.oauth.api.call_args.args[0] == 'GET'
    service.tick(1)
    assert service.oauth.api.call_count == 4


def test_lost_create_response_never_creates_another_container(service):
    service.enqueue(1, 'Review')
    service.oauth.api.side_effect = TimeoutError()
    service.tick(1)
    assert service.load(1)['state'] == 'CREATING'
    service.clock = lambda: 1000061
    service.tick(1)
    assert service.load(1)['state'] == 'NEEDS_ATTENTION'
    service.oauth.api.assert_called_once()


def test_cancelled_job_never_uploads_and_can_be_rescheduled(service):
    service.enqueue(1, 'Review', stamp(1010000))
    service.cancel(1)
    service.tick(1)
    service.remote.upload.assert_not_called()
    assert service.enqueue(1, 'New', stamp(1020000))['caption'] == 'New'


def test_stale_worker_cannot_restore_cancelled_or_replaced_job(service):
    service.enqueue(1, 'Review', stamp(1010000))
    stale = service.load(1)
    service.cancel(1)
    stale['error'] = 'Old worker response'
    service.save(stale)
    assert service.load(1)['state'] == 'CANCELLED'
    service.enqueue(1, 'Replacement', stamp(1020000))
    service.save(stale)
    assert service.load(1)['caption'] == 'Replacement'


def test_missed_schedule_holds_instead_of_publishing_late(service):
    service.enqueue(1, 'Review', stamp(1000100))
    service.clock = lambda: 1001001
    service.tick(1)
    assert service.load(1)['state'] == 'MISSED'
    service.oauth.api.assert_not_called()


@pytest.mark.parametrize('when', ['2026-01-01T12:00:00', 'invalid', stamp(1)])
def test_invalid_or_past_schedule_is_rejected(service, when):
    with pytest.raises(ValueError):
        service.enqueue(1, 'Review', when)
    assert service.load(1) is None


def test_account_switch_blocks_job(service):
    service.enqueue(1, 'Review')
    service.oauth.credentials.return_value['user_id'] = '456'
    service.tick(1)
    service.oauth.api.assert_not_called()
    assert 'original Instagram account' in service.load(1)['error']


def test_cover_is_normalized_and_snapshotted(service):
    buffer = io.BytesIO()
    Image.new('RGB', (300, 300), 'blue').save(buffer, 'PNG')
    service.set_cover(1, buffer.getvalue())
    service.enqueue(1, 'Review')
    with Image.open(service.load(1)['cover_path']) as image:
        assert image.size == (1080, 1920)
        assert image.getpixel((500, 500))[2] > 200
    with pytest.raises(ValueError, match='Cancel'):
        service.set_cover(1, buffer.getvalue())
    public = service.public(service.load(1))
    assert 'cover_path' not in public and 'video_path' not in public


@pytest.fixture
def oauth(tmp_path):
    config = SimpleNamespace(instagram_private_dir=tmp_path / 'private', storage_path=tmp_path / 'storage',
        instagram_app_id='app', instagram_app_secret='secret', instagram_redirect_uri='https://example.com/api/instagram/oauth/callback',
        instagram_api_version='v25.0', instagram_username='reelybee11')
    return InstagramOAuthService(config, Mock())


def test_oauth_state_is_single_use(oauth):
    from urllib.parse import parse_qs, urlsplit
    started = oauth.begin('http://localhost:3001')
    state = parse_qs(urlsplit(started['auth_url']).query)['state'][0]
    with pytest.raises(ValueError, match='declined'):
        oauth.complete('', state)
    with pytest.raises(ValueError, match='already used'):
        oauth.complete('code', state)


def test_wrong_account_does_not_replace_existing_credentials(oauth):
    from urllib.parse import parse_qs, urlsplit
    started = oauth.begin('http://localhost:3001')
    state = parse_qs(urlsplit(started['auth_url']).query)['state'][0]
    def response(data):
        result = Mock(ok=True)
        result.json.return_value = data
        return result
    oauth.http.post.return_value = response({'access_token': 'short'})
    oauth.http.get.side_effect = [response({'access_token': 'long', 'expires_in': 1000}),
        response({'user_id': '999', 'username': 'wrongaccount'})]
    with pytest.raises(ValueError, match='Wrong account'):
        oauth.complete('code', state)
    assert not (oauth.root / 'token.json').exists()


def test_untrusted_oauth_origin_rejected(oauth):
    with pytest.raises(ValueError, match='local application'):
        oauth.begin('https://evil.example')


def test_oauth_error_does_not_echo_secrets(oauth):
    response = Mock(ok=False, status_code=400)
    response.json.return_value = {'error': {'code': 190, 'message': 'token=top-secret'}}
    with pytest.raises(ValueError) as failure:
        oauth.result(response)
    assert 'top-secret' not in str(failure.value)
