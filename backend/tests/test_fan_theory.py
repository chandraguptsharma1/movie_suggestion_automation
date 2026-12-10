import json
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError
from app.services.fan_theory_service import FanTheoryService, TheoryAutomation, TheoryPlan


def config(**overrides):
    return TheoryAutomation(name='Marvel', channel_url='https://www.youtube.com/@marvel', **overrides)


@pytest.fixture
def service(tmp_path, monkeypatch):
    from app.services.gemini_key_service import GeminiKeyService
    pool = GeminiKeyService(lambda: {'keys': ['test-key']})
    monkeypatch.setattr('app.services.gemini_key_service.gemini_keys', pool)
    monkeypatch.setattr('app.services.fan_theory_service.gemini_keys', pool)
    monkeypatch.setattr('app.services.fan_theory_service.tavily_service.provider', lambda: 'gemini')
    return FanTheoryService(tmp_path / 'theories.db', repository=MagicMock())


@pytest.mark.parametrize('url', ['http://www.youtube.com/@test', 'https://youtube.com.evil.test/@test',
    'https://localhost/@test', 'https://www.youtube.com/watch?v=invalid',
    'https://www.youtube.com/@test?redirect=evil', 'https://user@youtube.com/@test'])
def test_reject_invalid_source(url):
    with pytest.raises(ValidationError):
        TheoryAutomation(name='test', channel_url=url)


def test_configuration_persists_and_can_pause(service):
    aid = service.save(config())['id']
    service.save(config(enabled=False), aid)
    assert service.overview()['automations'][0]['config']['enabled'] is False
    assert FanTheoryService(service.db_path).overview()['automations'][0]['id'] == aid


def test_scan_deduplicates_source_videos(service):
    service.save(config())
    automation = service.overview()['automations'][0]
    with patch('app.services.fan_theory_service.yt_dlp.YoutubeDL') as ydl:
        ydl.return_value.__enter__.return_value.extract_info.return_value = {'entries': [
            {'id': 'abcdefghijk', 'title': 'New theory'}]}
        service.scan(automation)
        service.scan(automation)
    assert len(service.overview()['jobs']) == 1


def test_hollywood_discovery_needs_no_channel_and_does_not_queue_on_top_of_active_job(service):
    service.save(TheoryAutomation(name='Hollywood', source_mode='hollywood', interval_hours=24))
    automation = service.overview()['automations'][0]
    with patch('app.services.fan_theory_service.time.time', return_value=86400):
        service.scan(automation)
    with patch('app.services.fan_theory_service.time.time', return_value=172800):
        service.scan(automation)
    jobs = service.overview()['jobs']
    assert len(jobs) == 1
    assert jobs[0]['source_id'] == 'hollywood-1'
    assert jobs[0]['state'] == 'QUEUED'


def test_hollywood_uses_chapter_style_unless_selected_otherwise():
    assert TheoryAutomation(name='Hollywood', source_mode='hollywood').editing_style == 'chapter_evidence'
    assert TheoryAutomation(name='Hollywood', source_mode='hollywood',
                            editing_style='cinematic').editing_style == 'cinematic'
    assert config(editing_style='chapter_evidence', auto_visuals=False).auto_visuals is True


@pytest.mark.parametrize('url', [
    'https://youtu.be/abcdefghijk?si=share-token',
    'https://www.youtube.com/watch?v=abcdefghijk&t=30&feature=shared',
    'https://www.youtube.com/shorts/abcdefghijk?si=share-token',
    'https://www.youtube.com/live/abcdefghijk?feature=share',
])
def test_video_links_are_canonicalized(url):
    source = TheoryAutomation(name='Video topic', channel_url=url)
    assert source.channel_url == 'https://www.youtube.com/watch?v=abcdefghijk'


def test_single_video_extracts_topic_without_channel_suffix(service):
    source = TheoryAutomation(name='One video', channel_url='https://youtu.be/abcdefghijk?si=share')
    service.save(source)
    automation = service.overview()['automations'][0]
    with patch('app.services.fan_theory_service.yt_dlp.YoutubeDL') as ydl:
        extractor = ydl.return_value.__enter__.return_value.extract_info
        extractor.return_value = {'id': 'abcdefghijk', 'title': 'A new movie theory'}
        service.scan(automation)
        service.scan(automation)
        extractor.assert_called_once_with('https://www.youtube.com/watch?v=abcdefghijk', download=False)
    jobs = service.overview()['jobs']
    assert len(jobs) == 1
    assert jobs[0]['source_title'] == 'A new movie theory'


def test_single_video_rejects_missing_metadata(service):
    service.save(TheoryAutomation(name='Video', channel_url='https://youtu.be/abcdefghijk'))
    with patch('app.services.fan_theory_service.yt_dlp.YoutubeDL') as ydl:
        ydl.return_value.__enter__.return_value.extract_info.return_value = {'id': 'abcdefghijk'}
        with pytest.raises(ValueError, match='Could not read'):
            service.scan(service.overview()['automations'][0])
    assert not service.overview()['jobs']


def test_failed_retry_keeps_checkpoints(service):
    aid = service.save(config())['id']
    with service.connect() as db:
        jid = db.execute("INSERT INTO theory_jobs(automation_id,source_id,source_title,state,data,created_at) VALUES(?,?,?,'FAILED',?,0)",
            (aid, 'abcdefghijk', 'Topic', json.dumps({'plan': {'topic': 'Saved topic'}}))).lastrowid
    service.retry(jid)
    job = service.overview()['jobs'][0]
    assert job['state'] == 'QUEUED'
    assert job['data']['plan']['topic'] == 'Saved topic'
    with pytest.raises(ValueError):
        service.retry(jid)


def test_paused_automation_does_not_process(service):
    service.save(config(enabled=False))
    service.scan = MagicMock()
    service.produce = MagicMock()
    service.tick()
    service.scan.assert_not_called()
    service.produce.assert_not_called()


def test_provider_failure_is_retryable_without_leaking_credentials(service):
    aid = service.save(config())['id']
    with service.connect() as db:
        db.execute('UPDATE theory_automations SET next_scan=99999999999')
        db.execute('INSERT INTO theory_jobs(automation_id,source_id,source_title,created_at) VALUES(?,?,?,0)', (aid, 'abcdefghijk', 'Topic'))
    service.produce = MagicMock(side_effect=RuntimeError('secret-provider-url'))
    service.tick()
    job = service.overview()['jobs'][0]
    assert job['state'] == 'FAILED'
    assert 'secret-provider-url' not in job['error']


def test_research_requires_actual_grounding(service):
    from types import SimpleNamespace
    with patch('google.genai.Client') as client, patch('app.services.fan_theory_service.settings.gemini_api_key', 'test'):
        client.return_value.models.generate_content.return_value = SimpleNamespace(text='Invented theory', candidates=[])
        with pytest.raises(ValueError, match='No fresh'):
            service.research({'source_title': 'Topic'}, config())


def test_tavily_research_uses_plain_gemini_without_google_search(service):
    from types import SimpleNamespace
    from datetime import datetime, timezone
    date = datetime.now(timezone.utc).date().isoformat()
    plan = TheoryPlan(topic='Fresh theory', movie_title='Film', theory='Evidence and a possible interpretation. ' * 3,
        evidence_url='https://example.com/source', published_date=date,
        full_script='Hindi fan theory narration ' * 10, youtube_title='A theory')
    with patch('app.services.fan_theory_service.tavily_service.provider', return_value='tavily'), \
         patch('app.services.fan_theory_service.tavily_service.search', return_value=[{'url': plan.evidence_url, 'published_date': date, 'content': 'Recent evidence'}]), \
         patch('google.genai.Client') as client:
        client.return_value.models.generate_content.return_value = SimpleNamespace(text=plan.model_dump_json())
        result = service.research({'source_title': 'Topic'}, config())
        assert result['research_provider'] == 'tavily'
        client.return_value.models.generate_content.assert_called_once()
        assert 'tools' not in client.return_value.models.generate_content.call_args.kwargs['config']


@pytest.mark.parametrize('code,state', [(429, 'WAITING_QUOTA'), (503, 'WAITING_PROVIDER'), (403, 'FAILED'), (404, 'FAILED')])
def test_provider_status_is_actionable_and_retry_is_durable(service, code, state):
    from app.services.fan_theory_service import TheoryProviderError
    aid = service.save(config())['id']
    with service.connect() as db:
        db.execute('UPDATE theory_automations SET next_scan=99999999999')
        db.execute('INSERT INTO theory_jobs(automation_id,source_id,source_title,data,created_at) VALUES(?,?,?,?,0)',
            (aid, 'abcdefghijk', 'Topic', json.dumps({'saved_progress': True})))
    service.produce = MagicMock(side_effect=TheoryProviderError(code))
    service.tick()
    job = service.overview()['jobs'][0]
    assert job['state'] == state
    assert str(code) in job['error']
    assert job['data']['saved_progress'] is True
    if state.startswith('WAITING_'):
        restarted = FanTheoryService(service.db_path)
        restarted.produce = MagicMock()
        restarted.tick()
        restarted.produce.assert_not_called()
        service.retry(job['id'])
        assert service.overview()['jobs'][0]['data']['retry_at'] == 0
        service.tick()
        assert service.overview()['jobs'][0]['data']['provider_attempts'] == 2


@pytest.mark.parametrize('published,evidence,valid', [
    ('recent', 'https://example.com/source', True),
    ('2001-01-01', 'https://example.com/source', False),
    ('recent', 'https://invented.example/source', False),
])
def test_research_validates_date_and_citation(service, published, evidence, valid):
    from types import SimpleNamespace
    from datetime import datetime, timezone
    plan = TheoryPlan(topic='Fresh theory', movie_title='Film', theory='Evidence and a possible interpretation. ' * 3,
        evidence_url=evidence, published_date=datetime.now(timezone.utc).date().isoformat() if published == 'recent' else published,
        full_script='Hindi fan theory narration ' * 10, youtube_title='A theory', trailer_urls=['https://www.youtube.com/watch?v=abcdefghijk'])
    grounded = SimpleNamespace(text='Dated fan theory research', candidates=[SimpleNamespace(
        grounding_metadata=SimpleNamespace(grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri='https://example.com/source', title='Source'))]))])
    with patch('google.genai.Client') as client, patch('app.services.fan_theory_service.settings.gemini_api_key', 'test'):
        client.return_value.models.generate_content.side_effect = [grounded, SimpleNamespace(text=plan.model_dump_json())]
        if valid:
            assert service.research({'source_title': 'Topic'}, config())['plan']['topic'] == 'Fresh theory'
        else:
            with pytest.raises(ValueError, match='recent dated source'):
                service.research({'source_title': 'Topic'}, config())


def test_routes_reject_remote_control(service):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes.fan_theory_routes import router
    app = FastAPI()
    app.include_router(router)
    with patch('app.routes.fan_theory_routes.service', service):
        client = TestClient(app)
        assert client.post('/fan-theories/automations', json=config().model_dump()).status_code == 200
        assert len(client.get('/fan-theories').json()['automations']) == 1
        assert client.post('/fan-theories/automations', json=config().model_dump(), headers={'origin': 'https://evil.example'}).status_code == 403
        assert client.post('/fan-theories/jobs/999/retry').status_code == 409


def test_worker_does_not_lose_old_pending_jobs(service):
    aid = service.save(config())['id']
    with service.connect() as db:
        db.execute('UPDATE theory_automations SET next_scan=99999999999')
        for index in range(105):
            db.execute('INSERT INTO theory_jobs(automation_id,source_id,source_title,created_at) VALUES(?,?,?,0)', (aid, f'video-{index}', 'Topic'))
    service.produce = MagicMock()
    service.tick()
    assert service.produce.call_args[0][0]['source_id'] == 'video-0'


def test_upload_playlist_reconciles_existing_item(service, tmp_path):
    # A resumed job must reuse the rendered file, upload and playlist item.
    from app.services.youtube_upload_service import youtube_upload_service
    output = tmp_path / 'render.mp4'
    output.write_bytes(b'video')
    plan = TheoryPlan(topic='Fresh theory', movie_title='Film', theory='Evidence and a possible interpretation. ' * 3,
        evidence_url='https://example.com/source', published_date='2026-11-27',
        full_script='Hindi fan theory narration ' * 10, youtube_title='A theory', trailer_urls=['https://www.youtube.com/watch?v=abcdefghijk'])
    aid = service.save(config())['id']
    with service.connect() as db:
        db.execute("UPDATE theory_automations SET playlist_id='playlist'")
        jid = db.execute('INSERT INTO theory_jobs(automation_id,source_id,source_title,project_id,data,created_at) VALUES(?,?,?,?,?,0)',
            (aid, 'abcdefghijk', 'Topic', 42, json.dumps({'plan': plan.model_dump()}))).lastrowid
    service.repo.get_by_id.return_value = {'id': 42, 'final_video_path': str(output)}
    youtube = MagicMock()
    youtube.playlistItems.return_value.list.return_value.execute.return_value = {'items': [{'id': 'existing'}]}
    with patch.object(youtube_upload_service, 'status', return_value={'video_id': 'already-uploaded'}), patch.object(youtube_upload_service, '_youtube', return_value=youtube), patch.object(youtube_upload_service, 'account', return_value={'is_authenticated': True}):
        snapshot = service.overview()
        service.produce(snapshot['jobs'][0], snapshot['automations'][0])
    youtube.playlistItems.return_value.insert.assert_not_called()
    assert service.overview()['jobs'][0]['state'] == 'UPLOADED_PRIVATE'


def queued_visual_job(service):
    plan = TheoryPlan(topic='Fresh theory', movie_title='Film', theory='Evidence and a possible interpretation. ' * 3,
        evidence_url='https://example.com/source', published_date='2026-11-27',
        full_script='Hindi fan theory narration ' * 10, youtube_title='A theory')
    aid = service.save(config(auto_visuals=True))['id']
    with service.connect() as db:
        db.execute('INSERT INTO theory_jobs(automation_id,source_id,source_title,project_id,data,created_at) VALUES(?,?,?,?,?,0)',
            (aid, 'abcdefghijk', 'Topic', 42, json.dumps({'plan': plan.model_dump(), 'visual_project_id': 84})))
    return service.overview()['jobs'][0], service.overview()['automations'][0]


def test_automatic_visual_stage_waits_then_publishes_the_visual_output(service, tmp_path):
    job, automation = queued_visual_job(service)
    original = tmp_path / 'original.mp4'
    original.write_bytes(b'original')
    service.repo.get_by_id.return_value = {'id': 42, 'final_video_path': str(original)}
    service.publish_output = MagicMock()
    child = {'id': 84, 'status': 'VISUAL_RUNNING', 'progress_percent': 60, 'notes': 'Generating artwork.'}
    with patch('app.services.openrouter_service.openrouter_service.keys.configured', return_value=True), \
         patch('app.services.visual_edition_service.visual_editions.get', return_value=child):
        service.produce(job, automation)
        assert service.overview()['jobs'][0]['state'] == 'WAITING_VISUAL'
        service.publish_output.assert_not_called()
        child.update(status='COMPLETED', final_video_path=str(tmp_path / 'visual.mp4'))
        service.produce(service.overview()['jobs'][0], automation)
    assert service.publish_output.call_args.args[1]['id'] == 84


def test_missing_youtube_connection_waits_and_resumes_without_render(service):
    job, automation = queued_visual_job(service)
    project = {'id': 84, 'script_data_json': {'youtube_description': 'Fan theory'}}
    from app.services.youtube_upload_service import youtube_upload_service as uploader
    with patch.object(uploader, 'status', return_value=None), \
         patch.object(uploader, 'account', return_value={'is_authenticated': False}) as account, \
         patch.object(uploader, 'start', return_value={'running': True}) as start:
        service.publish_output(job, project, config(auto_visuals=True), automation)
        row = service.overview()['jobs'][0]
        assert row['state'] == 'WAITING_YOUTUBE'
        assert row['data']['output_project_id'] == 84
        start.assert_not_called()
        account.return_value = {'is_authenticated': True}
        service.publish_output(row, project, config(auto_visuals=True), automation)
        start.assert_called_once()
        assert start.call_args.args[0] == 84
        assert service.overview()['jobs'][0]['state'] == 'UPLOADING'


def test_parent_resumes_visual_child_after_server_restart(service):
    job, _ = queued_visual_job(service)
    child = {'id': 84, 'status': 'VISUAL_ERROR', 'notes': 'Server restarted. Retry to resume.', 'script_data_json': {'visual': {}}}
    with patch('app.services.openrouter_service.openrouter_service.keys.configured', return_value=True), \
         patch('app.services.visual_edition_service.visual_editions.get', return_value=child), \
         patch('app.services.visual_edition_service.visual_editions.start') as start:
        assert service.visual_output(job, {'id': 42}, config(auto_visuals=True)) is None
        start.assert_called_once_with(84)
    assert service.overview()['jobs'][0]['state'] == 'WAITING_VISUAL'
