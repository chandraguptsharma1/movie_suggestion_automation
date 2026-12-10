from app.services.sarvam_tts_service import SarvamTTSService
import base64
import io
import wave
from array import array
import pytest


def speech_wav():
    samples = array('h', [0] * 24000 + [1000] * 12000 + [0] * 24000)
    output = io.BytesIO()
    with wave.open(output, 'wb') as destination:
        destination.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        destination.writeframes(samples.tobytes())
    return output.getvalue()


@pytest.mark.parametrize("model,speaker", [("bulbul:v3", "shubh"), ("bulbul:v4-flash", "vipul_hi_social")])
def test_energetic_review_payload_and_legacy_voice(monkeypatch, tmp_path, model, speaker):
    service = SarvamTTSService()
    service.api_key = 'test-key'
    service.model = model
    requests = []

    class Response:
        status_code = 200

        def json(self):
            return {'audios': [base64.b64encode(speech_wav()).decode()]}

    def post(session, endpoint, **kwargs):
        requests.append(kwargs['json'])
        return Response()

    monkeypatch.setattr('requests.Session.post', post)
    result = service.generate_audio('यह एक कहानी है।', str(tmp_path / 'voice.wav'), speaker='vipul_hi_social')
    expected = {
        'text': 'यह एक कहानी है।', 'language_code': 'hi-IN', 'speaker': speaker,
        'pace': 1.02, 'speech_sample_rate': 24000, 'output_audio_codec': 'wav',
        'model': model,
    }
    if model == 'bulbul:v3':
        expected['temperature'] = 0.86
    assert requests == [expected]
    assert result['duration_seconds'] == 0.72
    assert result['delivery_profile'] == 'vipul-natural-review-v2'


def test_trimming_preserves_internal_pauses():
    service = SarvamTTSService()
    raw = io.BytesIO()
    with wave.open(raw, 'wb') as destination:
        destination.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        samples = array('h', [0] * 24000 + [1000] * 4800 + [0] * 2400 + [1000] * 4800 + [0] * 24000)
        destination.writeframes(samples.tobytes())
    trimmed = service._trim_speech_silence(raw.getvalue())
    assert service._get_wav_duration(trimmed) == 0.72
    with wave.open(io.BytesIO(trimmed), 'rb') as source:
        result = array('h', source.readframes(source.getnframes()))
    assert list(result[6720:9120]) == [0] * 2400


def test_approved_review_keeps_code_mixing_and_one_continuous_request(monkeypatch, tmp_path):
    service = SarvamTTSService()
    service.api_key = 'test-key'
    service.model = 'bulbul:v4-flash'
    text = 'Mad Max: Fury Road के action और vehicle stunts देखने लायक हैं। ' * 15
    requests = []

    class Response:
        status_code = 200

        def json(self):
            return {'audios': [base64.b64encode(speech_wav()).decode()]}

    def post(session, endpoint, **kwargs):
        requests.append(kwargs['json'])
        return Response()

    monkeypatch.setattr('requests.Session.post', post)
    result = service.generate_audio(text, str(tmp_path / 'voice.wav'))
    assert len(text) > 400
    assert len(requests) == 1
    assert requests[0]['text'] == text.strip()
    assert requests[0]['speaker'] == 'vipul_hi_social'
    assert result['chunks_count'] == 1


def test_chunk_text_preserves_sentences():
    service = SarvamTTSService()
    text = (
        "Agar aapko lagta hai ki thriller pasand hai toh ye 3 movies dekhein. "
        "Pehli movie hai Shutter Island. "
        "Dusri movie hai Prisoners. "
        "Teesri movie hai The Prestige. "
        "Inme se aapki favourite kaun si hai? Comment karein!"
    )
    chunks = service.chunk_text(text, max_chars=100)
    assert len(chunks) >= 2
    assert all(len(c) <= 100 for c in chunks)
    combined = " ".join(chunks)
    assert "Shutter Island" in combined
    assert "The Prestige" in combined


def test_clean_text_removes_markdown():
    service = SarvamTTSService()
    dirty = "[EXCITED] Shutter Island (2010) - insane thriller! [WHISPERING] End of scene."
    clean = service.clean_voice_text(dirty)
    assert "[EXCITED]" not in clean
    assert "[WHISPERING]" not in clean
    assert "Shutter Island" in clean
