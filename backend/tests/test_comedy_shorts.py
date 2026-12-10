import copy
import wave
import shutil
from pathlib import Path
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.services import comedy_shorts_service as module


def wav(path, seconds, rate=24000):
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b'\x01\x00' * round(seconds * rate))


def test_turn_boundaries_include_punchline_pause(tmp_path):
    first, second = tmp_path / 'one.wav', tmp_path / 'two.wav'
    wav(first, 1.25)
    wav(second, .75)
    turns = [module.ComedyTurn(speaker='monty', text='पहला डायलॉग', pause_after=.3),
             module.ComedyTurn(speaker='bunty', text='दूसरा डायलॉग', pause_after=.2)]
    output = tmp_path / 'joined.wav'
    beats = module.join_turn_audio(turns, [first, second], output)
    assert beats[0]['speech_end'] == 1.25
    assert beats[1]['start'] == 1.55
    assert beats[1]['speech_end'] == 2.3
    assert beats[-1]['end'] == 2.5
    with wave.open(str(output), 'rb') as result:
        assert result.getnframes() == 60000
        result.setpos(30000)
        assert result.readframes(7200) == b'\0\0' * 7200


def test_reject_format_mismatch(tmp_path):
    source = tmp_path / 'wrong.wav'
    wav(source, 1, rate=48000)
    with pytest.raises(ValueError, match='24 kHz'):
        module.join_turn_audio([module.ComedyTurn(speaker='monty', text='हैलो')], [source], tmp_path / 'out.wav')


def test_reject_same_voices_missing_character_and_unsafe_url():
    preset = module.doomsday_preset().model_dump()
    for mutate in [
        lambda p: p['speakers'][1].update(voice_id=p['speakers'][0]['voice_id']),
        lambda p: [t.update(speaker='monty') for t in p['turns']],
        lambda p: p.update(trailer_url='https://localhost/private'),
        lambda p: p['turns'][0].update(pause_after=float('nan')),
        lambda p: p['turns'][0].update(text='[laughing] hello'),
    ]:
        data = copy.deepcopy(preset)
        mutate(data)
        with pytest.raises(ValidationError):
            module.ComedyPlan.model_validate(data)


def test_captions_switch_names_and_hold_last_phrase(tmp_path):
    plan = module.doomsday_preset()
    timeline = [{'speaker': 'monty', 'text': 'पहला डायलॉग', 'start': 0, 'speech_end': 1, 'end': 1.3},
                {'speaker': 'bunty', 'text': 'अगला जवाब', 'start': 1.3, 'speech_end': 2.2, 'end': 2.6}]
    path = tmp_path / 'captions.ass'
    module.write_comedy_captions(path, plan, timeline)
    content = path.read_text(encoding='utf-8-sig')
    assert 'MONTY' in content and 'BUNTY' in content
    assert '0:00:01.30,0:00:02.60,Badge' in content
    assert '0:00:01.30,0:00:02.60,Bunty' in content


def test_active_job_is_idempotent_and_cannot_be_edited(monkeypatch):
    service = module.ComedyShortsService()
    project = {'id': 3, 'script_data_json': {'mode': 'dual_comedy'}}
    monkeypatch.setattr(service, 'get', lambda pid: project)
    service._active.add(3)
    assert service.start(3) is project
    with pytest.raises(ValueError, match='current render'):
        service.save(3, module.doomsday_preset())
    service._executor.shutdown(wait=False)


def test_existing_project_cannot_be_used_as_comedy(monkeypatch):
    monkeypatch.setattr(module.project_repo, 'get_by_id', lambda pid: {'script_data_json': {}})
    with pytest.raises(ValueError, match='not found'):
        module.comedy_shorts_service.get(1)


def test_render_uses_two_explicit_voices_and_reuses_audio_cache(tmp_path, monkeypatch):
    plan = module.doomsday_preset()
    trailer = tmp_path / 'trailer.mp4'
    trailer.write_bytes(b'example footage')
    project = {'id': 9, 'script_data_json': {'mode': 'dual_comedy', 'comedy_plan': plan.model_dump()},
               'source_videos_json': [{'local_path': str(trailer), 'url': plan.trailer_url}]}
    monkeypatch.setattr(module, 'settings', SimpleNamespace(final_videos_dir=tmp_path / 'out', ffmpeg_binary='ffmpeg'))
    monkeypatch.setattr(module, 'voice_configuration', lambda: {})
    monkeypatch.setattr(module.project_repo, 'get_by_id', lambda pid: copy.deepcopy(project))
    def update(pid, changes):
        project.update(changes)
        return copy.deepcopy(project)
    monkeypatch.setattr(module.project_repo, 'update', update)
    calls = []
    class Engine:
        def __init__(self):
            self.api_key, self.model = 'test-credential', 'test-model'
        def generate_audio(self, text, path, speaker, pace):
            calls.append((speaker, text))
            wav(Path(path), 5.6)
            return {'provider': 'sarvam', 'speaker': speaker, 'audio_path': path}
    monkeypatch.setattr(module, 'SarvamTTSService', Engine)
    def normalize(command, **kwargs):
        shutil.copyfile(command[command.index('-i') + 1], command[-1])
    monkeypatch.setattr(module.subprocess, 'run', normalize)
    def compose(**kwargs):
        assert kwargs['scenes'] and kwargs['captions_path']
        assert kwargs['source_video_paths'] == [str(trailer)]
        target = tmp_path / 'finished.mp4'
        target.write_bytes(b'finished')
        return {'output_video_path': str(target)}
    monkeypatch.setattr(module, 'composer', SimpleNamespace(_probe_video_duration=lambda path: 195, compose_shorts_video=compose))
    service = module.ComedyShortsService()
    result = service.render(9)
    assert result['status'] == 'COMEDY_READY'
    assert {c[0] for c in calls} == {'vipul_hi_social', 'aditya_hi_conversational'}
    assert len(calls) == len(plan.turns)
    assert 60 < result['voice_data_json']['duration_seconds'] < 90
    assert result['voice_data_json']['turns'][1]['speaker'] == 'aditya_hi_conversational'
    service.render(9)
    assert len(calls) == len(plan.turns), 'Second render must reuse identical turn recordings'
    service._executor.shutdown(wait=False)


def test_comedy_api_rejects_unknown_project_and_invalid_plan(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes.comedy_routes import router
    app = FastAPI()
    app.include_router(router, prefix='/api')
    client = TestClient(app)
    monkeypatch.setattr(module.project_repo, 'get_by_id', lambda pid: None)
    assert client.get('/api/comedy-shorts/preset').status_code == 200
    assert client.post('/api/comedy-shorts', json={}).status_code == 422
    assert client.get('/api/comedy-shorts/987654').status_code == 404
    assert client.get('/api/comedy-shorts/987654/video').status_code == 404
