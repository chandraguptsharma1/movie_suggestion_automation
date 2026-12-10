import threading
import pytest
from app.services.processing_queue_service import ProcessingQueue


class Repository:
    def __init__(self):
        self.projects = {}
    def create(self, data):
        pid = len(self.projects) + 1
        self.projects[pid] = {'id': pid, **data}
        return self.projects[pid]
    def get_by_id(self, pid):
        return self.projects.get(pid)


def test_fifo_duplicate_and_only_one_active_processor(tmp_path):
    repo = Repository()
    started, finish = threading.Event(), threading.Event()
    calls = []
    def process(project_id, pipeline_mode, auto_upload):
        assert pipeline_mode == 'cinematic' and auto_upload is False
        calls.append(project_id)
        if len(calls) == 1:
            started.set(); assert finish.wait(5)
        video = tmp_path / f'{project_id}.mp4'; video.write_bytes(b'finished')
        repo.projects[project_id].update(status='COMPLETED', final_video_path=str(video))
        return {'success': True}
    q = ProcessingQueue(tmp_path / 'queue.db', repo, process)
    first = q.enqueue({'tmdb_id': 1, 'title': 'First'})
    assert q.enqueue({'tmdb_id': 1, 'title': 'First'})['id'] == first['id']
    q.enqueue({'tmdb_id': 2, 'title': 'Second'})
    worker = threading.Thread(target=q.process_next)
    worker.start(); assert started.wait(5)
    assert q.process_next() is False
    assert [x['state'] for x in q.list()] == ['RUNNING', 'QUEUED']
    finish.set(); worker.join(5)
    assert q.process_next() is True
    assert calls == [1, 2]
    assert all(x['state'] == 'COMPLETED' for x in q.list())
    assert all(p['movie_count'] == 1 for p in repo.projects.values())


def test_failure_does_not_block_next_and_retry_reuses_project(tmp_path):
    repo = Repository()
    calls = []
    def process(project_id, **kwargs):
        calls.append(project_id)
        if len(calls) == 1:
            raise RuntimeError('Trailer unavailable')
        video = tmp_path / f'{project_id}.mp4'; video.write_bytes(b'finished')
        repo.projects[project_id].update(status='COMPLETED', final_video_path=str(video))
        return {'success': True}
    q = ProcessingQueue(tmp_path / 'queue.db', repo, process)
    a = q.enqueue({'tmdb_id': 1, 'title': 'First'})
    q.enqueue({'tmdb_id': 2, 'title': 'Second'})
    q.process_next(); q.process_next()
    assert [x['state'] for x in q.list()] == ['FAILED', 'COMPLETED']
    q.retry(a['id']); q.process_next()
    assert calls == [1, 2, 1] and len(repo.projects) == 2
    restored = ProcessingQueue(tmp_path / 'queue.db', repo, process)
    assert all(x['state'] == 'COMPLETED' for x in restored.list())


def test_existing_finished_project_is_not_rendered_or_uploaded_again(tmp_path):
    repo = Repository()
    video = tmp_path / 'ready.mp4'; video.write_bytes(b'finished')
    p = repo.create({'status': 'COMPLETED', 'final_video_path': str(video)})
    def should_not_run(**kwargs):
        raise AssertionError('Already finished')
    q = ProcessingQueue(tmp_path / 'queue.db', repo, should_not_run)
    q.enqueue({'tmdb_id': 1, 'title': 'Existing'}, p['id'])
    q.process_next()
    assert q.list()[0]['state'] == 'COMPLETED'


def test_deleted_project_requires_explicit_recreation_and_keeps_queue_identity(tmp_path):
    repo = Repository()
    deleted = repo.create({'status': 'CREATED'})
    calls = []
    def process(project_id, **kwargs):
        calls.append(project_id)
        video = tmp_path / 'recreated.mp4'; video.write_bytes(b'finished')
        repo.projects[project_id].update(status='COMPLETED', final_video_path=str(video))
        return {'success': True}
    q = ProcessingQueue(tmp_path / 'queue.db', repo, process, publisher=lambda pid: None)
    job = q.enqueue({'tmdb_id': 123, 'title': 'Deleted movie', 'year': '2012'}, deleted['id'])
    del repo.projects[deleted['id']]
    q.process_next()
    assert q.list()[0]['project_missing'] is True
    with pytest.raises(ValueError, match='Recreate'):
        q.retry(job['id'])
    assert q.list()[0]['state'] == 'FAILED'
    q.retry(job['id'], recreate_project=True)
    assert q.list()[0]['project_id'] is None
    with pytest.raises(ValueError, match='Only failed'):
        q.retry(job['id'], recreate_project=True)
    q.process_next()
    rows = q.list()
    assert len(rows) == 1 and rows[0]['id'] == job['id']
    assert rows[0]['state'] == 'COMPLETED' and not rows[0]['project_missing']
    assert len(calls) == 1
    assert repo.projects[calls[0]]['movies_json'][0]['tmdb_id'] == 123


def test_recreate_option_never_discards_an_existing_project(tmp_path):
    repo = Repository()
    existing = repo.create({'status': 'CREATED'})
    def fail(**kwargs):
        raise RuntimeError('Network unavailable')
    q = ProcessingQueue(tmp_path / 'queue.db', repo, fail)
    job = q.enqueue({'tmdb_id': 5, 'title': 'Keep project'}, existing['id'])
    q.process_next()
    q.retry(job['id'], recreate_project=True)
    assert q.list()[0]['project_id'] == existing['id']
