from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.config import gemini_configuration, parse_gemini_keys
from app.services.gemini_key_service import GeminiAccessError, GeminiKeyService


def test_list_numbered_keys_and_duplicates():
    assert parse_gemini_keys({'GEMINI_API_KEY': ' first, second, first ',
        'GEMINI_API_KEYS': 'primary\nbackup', 'GEMINI_API_KEY_10': 'tenth', 'GEMINI_API_KEY_2': 'second;third'}) == [
            'primary', 'backup', 'first', 'second', 'third', 'tenth']


def test_configuration_reloads_file_and_does_not_restore_removed_keys(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    monkeypatch.setattr('app.config.ENV_PATH', env)
    monkeypatch.setenv('GEMINI_API_KEY', 'stale-process-key')
    monkeypatch.setenv('GEMINI_API_KEY_3', 'stale-third-key')
    env.write_text('GEMINI_API_KEY=first,second\n', encoding='utf-8')
    assert gemini_configuration()['keys'] == ['first', 'second']
    env.write_text('GEMINI_API_KEY=replacement\n', encoding='utf-8')
    assert gemini_configuration()['keys'] == ['replacement']
    env.write_text('GEMINI_API_KEY=\n', encoding='utf-8')
    assert gemini_configuration()['keys'] == []


@pytest.mark.parametrize('code', [400, 401, 403, 429, 503])
def test_failover_and_remember_successful_key(code):
    pool = GeminiKeyService(lambda: {'keys': ['bad-secret', 'working-secret']})
    calls = []
    def operation(key):
        calls.append(key)
        if key == 'bad-secret':
            raise GeminiAccessError(code, 'API_KEY_INVALID bad-secret')
        return 'ok'
    assert pool.run(operation) == 'ok'
    assert calls == ['bad-secret', 'working-secret']
    calls.clear()
    assert pool.run(operation) == 'ok'
    assert calls == ['working-secret']


def test_quota_cooldown_is_per_model_and_recovers():
    now = [1000]
    pool = GeminiKeyService(lambda: {'keys': ['secret']}, clock=lambda: now[0])
    fail = Mock(side_effect=GeminiAccessError(429, 'raw-secret-response'))
    for _ in range(2):
        with pytest.raises(GeminiAccessError) as error:
            pool.run(fail, scope='text')
        assert error.value.code == 429
        assert 'raw-secret-response' not in str(error.value)
    assert fail.call_count == 1
    assert pool.run(lambda _: 'audio', scope='speech') == 'audio'
    now[0] += 901
    assert pool.run(lambda _: 'text', scope='text') == 'text'


def test_key_changes_reset_cooldowns():
    config = {'keys': ['old']}
    pool = GeminiKeyService(lambda: config)
    with pytest.raises(GeminiAccessError):
        pool.run(lambda _: (_ for _ in ()).throw(GeminiAccessError(401, 'invalid')))
    config['keys'] = ['new']
    assert pool.run(lambda key: key) == 'new'


def test_request_validation_error_does_not_try_every_key():
    pool = GeminiKeyService(lambda: {'keys': ['one', 'two']})
    operation = Mock(side_effect=GeminiAccessError(400, 'invalid schema; secret-key-in-url'))
    with pytest.raises(GeminiAccessError) as error:
        pool.run(operation)
    assert operation.call_count == 1
    assert 'secret-key-in-url' not in str(error.value)


def test_mixed_invalid_and_quota_errors_preserve_waiting_status():
    pool = GeminiKeyService(lambda: {'keys': ['invalid', 'limited']})
    def operation(key):
        raise GeminiAccessError(401 if key == 'invalid' else 429, 'provider secret')
    with pytest.raises(GeminiAccessError) as error:
        pool.run(operation)
    assert error.value.code == 429


def test_scene_failover_reuploads_with_the_selected_key(tmp_path, monkeypatch):
    from app.services import gemini_scene_service as module
    path = tmp_path / 'clip.mp4'
    path.write_bytes(b'video')
    first, second = Mock(), Mock()
    first.files.upload.side_effect = GeminiAccessError(429, 'quota')
    second.files.upload.return_value = SimpleNamespace(name='second-file')
    second.files.get.return_value = SimpleNamespace(name='second-file', state='ACTIVE')
    second.models.generate_content.return_value = SimpleNamespace(text='{"scenes": []}')
    pool = GeminiKeyService(lambda: {'keys': ['first', 'second']})
    monkeypatch.setattr(module, 'gemini_keys', pool)
    monkeypatch.setattr(module, 'genai', SimpleNamespace(Client=lambda **kw: first if kw['api_key'] == 'first' else second))
    assert module.GeminiSceneService()._call_gemini_json('Analyze', str(path)) == []
    first.models.generate_content.assert_not_called()
    second.files.upload.assert_called_once_with(file=str(path))
    second.files.delete.assert_called_once_with(name='second-file')
    first.close.assert_called_once()
    second.close.assert_called_once()
