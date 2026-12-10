import io
import wave
from unittest.mock import Mock

import pytest
import requests

from app.config import settings
from app.services.tts_service import CartesiaTTSService, TTSService


def speech():
    out = io.BytesIO()
    with wave.open(out, 'wb') as audio:
        audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\xe8\x03' * 24000)
    return out.getvalue()


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(settings, 'tts_provider', 'cartesia')
    monkeypatch.setattr(settings, 'tts_fallback_provider', 'sarvam')
    monkeypatch.setattr(settings, 'cartesia_api_key', 'test-key')
    monkeypatch.setattr(settings, 'cartesia_voice_id', 'user-voice')
    return TTSService()


@pytest.mark.parametrize('streamed', [False, True])
def test_cartesia_request_uses_env_voice_and_reports_measured_audio(service, monkeypatch, tmp_path, streamed):
    calls = []
    def post(session, url, **kwargs):
        calls.append((url, kwargs))
        content = bytearray(speech())
        if streamed:
            content[4:8] = b'\xff' * 4
            content[40:44] = b'\xff' * 4
        return Mock(status_code=200, content=bytes(content))
    monkeypatch.setattr(requests.Session, 'post', post)
    fallback = Mock()
    service.providers['sarvam'] = fallback
    result = service.generate_audio('[Excited] नमस्ते!', str(tmp_path/'voice.wav'), speaker='vipul_hi_social')
    assert result['provider'] == 'cartesia' and result['speaker'] == 'user-voice'
    assert result['duration_seconds'] == 1 and not result['fallback_used']
    assert calls[0][1]['json']['voice'] == {'id': 'user-voice'}
    assert calls[0][1]['json']['transcript'] == 'नमस्ते!'
    assert calls[0][1]['headers']['Authorization'] == 'Bearer test-key'
    assert (tmp_path/'voice.wav').is_file()
    fallback.generate_audio.assert_not_called()


@pytest.mark.parametrize('failure', ['missing', 'http', 'network', 'bad_audio', 'second_chunk'])
def test_cartesia_failure_restarts_whole_narration_on_sarvam(service, monkeypatch, tmp_path, failure):
    primary = service.providers['cartesia']
    if failure == 'missing': primary.speaker = ''
    calls = []
    def post(*args, **kwargs):
        calls.append(1)
        if failure == 'network': raise requests.Timeout('secret-must-not-leak')
        if failure == 'bad_audio': return Mock(status_code=200, content=b'invalid')
        if failure == 'second_chunk' and len(calls) == 1: return Mock(status_code=200, content=speech())
        return Mock(status_code=429, content=b'secret-must-not-leak')
    monkeypatch.setattr(requests.Session, 'post', post)
    if failure == 'second_chunk': monkeypatch.setattr(primary, 'chunk_text', lambda *a, **kw: ['first', 'second'])
    fallback = Mock()
    fallback.generate_audio.return_value = {'provider': 'sarvam', 'audio_path': 'voice.wav'}
    service.providers['sarvam'] = fallback
    result = service.generate_audio('पूरी कहानी।', str(tmp_path/'voice.wav'), speaker='sunny')
    assert result['provider'] == 'sarvam' and result['fallback_used']
    fallback.generate_audio.assert_called_once_with('पूरी कहानी।', str(tmp_path/'voice.wav'), speaker='sunny', pace=1.02, temperature=.86)
    assert not (tmp_path/'voice.wav').exists()


def test_both_providers_fail_without_leaking_details(service):
    service.providers = {p: Mock(generate_audio=Mock(side_effect=RuntimeError('secret'))) for p in ('cartesia','sarvam')}
    with pytest.raises(RuntimeError, match='^Voice generation failed for all configured providers.$'):
        service.generate_audio('कहानी', 'unused.wav')


def test_invalid_input_does_not_call_providers(service):
    service.providers = {p: Mock() for p in ('cartesia', 'sarvam')}
    with pytest.raises(ValueError): service.generate_audio('', 'unused.wav')
    with pytest.raises(ValueError): service.generate_audio('कहानी', 'unused.wav', pace=float('nan'))
    for provider in service.providers.values(): provider.generate_audio.assert_not_called()


def test_cache_identity_changes_with_voice_and_provider(service, monkeypatch):
    original = service.cache_identity
    service.providers['cartesia'].speaker = 'new-voice'
    assert original != service.cache_identity
    original = service.cache_identity
    service.providers['cartesia'].api_key = 'replacement-key'
    assert original != service.cache_identity
    original = service.cache_identity
    monkeypatch.setattr(settings, 'tts_provider', 'sarvam')
    assert original != service.cache_identity


def test_local_voice_env_overrides_inherited_old_key(monkeypatch, tmp_path):
    import app.config as config
    env = tmp_path / '.env'
    env.write_text('CARTESIA_API_KEY=new-local-key\nCARTESIA_VOICE_ID=new-voice\n')
    monkeypatch.setattr(config, 'ENV_PATH', env)
    monkeypatch.setenv('CARTESIA_API_KEY', 'old-inherited-key')
    values = config.voice_configuration()
    assert values['cartesia_api_key'] == 'new-local-key'
    assert values['cartesia_voice_id'] == 'new-voice'


def test_running_service_refreshes_changed_voice_configuration(service, monkeypatch):
    import app.services.tts_service as module
    values = {**service._voice_config, 'cartesia_voice_id': 'changed-live-voice',
              'cartesia_api_key': 'changed-live-key'}
    monkeypatch.setattr(module, 'voice_configuration', lambda: values)
    # Restore settings after the live refresh.
    for key in values: monkeypatch.setattr(settings, key, getattr(settings, key))
    service.refresh_configuration()
    assert service.providers['cartesia'].speaker == 'changed-live-voice'
    assert service.providers['cartesia'].api_key == 'changed-live-key'
