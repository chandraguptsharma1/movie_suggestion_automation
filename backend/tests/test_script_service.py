import json

import pytest

from app.services.script_service import ScriptService


def script_data():
    return {
        'hook': 'सोचो अगर तुम्हारी पूरी दुनिया अचानक बदल जाए।',
        'movie_spotlights': [{'script_lines': 'यह कहानी एक इंसान की है। ' * 14}],
        'outro': 'तुम यह फिल्म देखना चाहोगे? अपनी राय बताओ।',
        'full_script': 'A broken duplicated script [SHOUT]',
    }


def test_voice_script_is_built_from_displayed_sections():
    service = ScriptService()
    data = service._validate_spoken_script(script_data(), 1)
    assert data['full_script'] == '\n'.join([
        data['hook'], data['movie_spotlights'][0]['script_lines'].strip(), data['outro'],
    ])
    assert '[SHOUT]' not in data['full_script']


def test_invalid_json_is_retried_instead_of_becoming_speech(monkeypatch):
    service = ScriptService()
    replies = iter(['{"broken":', json.dumps(script_data())])
    monkeypatch.setattr(service, '_call_gemini', lambda prompt: next(replies))
    data = service.generate_shorts_script('Review', [{'title': 'Film'}])
    assert data['full_script'].startswith('सोचो')


def test_stage_directions_and_latin_names_are_rejected():
    data = script_data()
    data['hook'] = '[EXCITED] Watch Free Guy!'
    with pytest.raises(ValueError, match='Devanagari'):
        ScriptService()._validate_spoken_script(data, 1)


def test_script_prefers_openrouter_when_configured(monkeypatch):
    from app.services import script_service as mod
    monkeypatch.setattr(mod.openrouter_service.keys, 'configured', lambda: True)
    monkeypatch.setattr(mod.openrouter_service, 'text', lambda prompt, json_mode=True: json.dumps(script_data()))
    monkeypatch.setattr(mod.gemini_keys, 'configured', lambda: False)
    data = ScriptService().generate_shorts_script('Review', [{'title': 'Film'}])
    assert data['full_script'].startswith('सोचो')
