"""Cartesia narration with whole-request Sarvam fallback."""
import hashlib
import io
import json
import logging
import math
import wave
from pathlib import Path

import requests

from app.config import settings, voice_configuration
from app.services.review_delivery import REVIEW_PACE, REVIEW_PROFILE
from app.services.sarvam_tts_service import SarvamTTSService, sarvam_tts_service

logger = logging.getLogger(__name__)


class CartesiaTTSService(SarvamTTSService):
    provider = 'cartesia'

    def __init__(self):
        self.api_key = settings.cartesia_api_key
        self.model = settings.cartesia_model
        self.speaker = settings.cartesia_voice_id
        self.version = settings.cartesia_version

    def generate_audio(self, text, output_path, speaker=None, pace=REVIEW_PACE, temperature=.86):
        if not self.api_key or not self.speaker:
            raise RuntimeError('CARTESIA_API_KEY and CARTESIA_VOICE_ID must be configured.')
        chunks = self.chunk_text(text, max_chars=2500)
        segments = []
        with requests.Session() as session:
            for chunk in chunks:
                response = session.post('https://api.cartesia.ai/tts/bytes',
                    headers={'Authorization': f'Bearer {self.api_key}', 'Cartesia-Version': self.version,
                             'Accept': 'audio/wav'},
                    json={'model_id': self.model, 'transcript': chunk, 'voice': {'id': self.speaker},
                          'language': 'hi', 'output_format': {'container': 'wav', 'encoding': 'pcm_s16le', 'sample_rate': 24000},
                          'generation_config': {'speed': max(.6, min(1.5, pace))}}, timeout=(10, 90))
                if response.status_code != 200:
                    raise RuntimeError(f'Cartesia TTS HTTP {response.status_code}')
                # Streaming WAV headers can declare an unknown (0xffffffff)
                # length. Rebuild the header from the frames actually received.
                with wave.open(io.BytesIO(response.content), 'rb') as source:
                    params = source.getparams()
                    frames = source.readframes(source.getnframes())
                normalized = io.BytesIO()
                with wave.open(normalized, 'wb') as audio:
                    audio.setnchannels(params.nchannels)
                    audio.setsampwidth(params.sampwidth)
                    audio.setframerate(params.framerate)
                    audio.writeframes(frames)
                segments.append(self._trim_speech_silence(normalized.getvalue()))
        merged = self._concat_wav_bytes(segments)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        saved = self._save_or_convert_to_mp3(merged, path)
        return {'success': True, 'provider': self.provider, 'speaker': self.speaker, 'model': self.model,
                'pace': max(.6, min(1.5, pace)), 'temperature': None, 'speech_sample_rate': 24000,
                'delivery_profile': REVIEW_PROFILE, 'audio_path': saved.as_posix(),
                'duration_seconds': round(self._get_wav_duration(merged), 2), 'chunks_count': len(chunks)}


class TTSService:
    def __init__(self):
        self.providers = {'cartesia': CartesiaTTSService(), 'sarvam': sarvam_tts_service}
        self._voice_config = voice_configuration()

    def refresh_configuration(self):
        current = voice_configuration()
        if current != self._voice_config:
            for name, value in current.items():
                setattr(settings, name, value)
            self.providers = {'cartesia': CartesiaTTSService(), 'sarvam': SarvamTTSService()}
            self._voice_config = current

    @property
    def cache_identity(self):
        self.refresh_configuration()
        values = {'primary': settings.tts_provider, 'fallback': settings.tts_fallback_provider,
                  'providers': {p: {'model': s.model, 'voice': s.speaker,
                                    'credential_revision': hashlib.sha256(s.api_key.encode()).hexdigest(),
                                    'version': getattr(s, 'version', None)} for p, s in self.providers.items()}}
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()

    def generate_audio(self, text, output_path, speaker=None, pace=REVIEW_PACE, temperature=.86):
        self.refresh_configuration()
        if not isinstance(text, str) or not text.strip():
            raise ValueError('No valid voice text found for TTS generation.')
        if not math.isfinite(pace) or not .5 <= pace <= 2:
            raise ValueError('Voice pace must be between 0.5 and 2.0.')
        if not math.isfinite(temperature) or not .01 <= temperature <= 1:
            raise ValueError('Voice expressiveness must be between 0.01 and 1.0.')
        chain = list(dict.fromkeys(p for p in (settings.tts_provider, settings.tts_fallback_provider) if p))
        if not chain or any(p not in self.providers for p in chain):
            raise ValueError('TTS providers must be cartesia or sarvam.')
        failures = {}
        for index, provider in enumerate(chain):
            try:
                result = self.providers[provider].generate_audio(text, output_path, speaker=speaker,
                                                               pace=pace, temperature=temperature)
                return {**result, 'requested_provider': chain[0], 'fallback_used': index > 0,
                        'fallback_errors': failures}
            except Exception as error:
                # Never log response bodies or request exceptions carrying credentials.
                reason = type(error).__name__
                if isinstance(error, RuntimeError) and str(error).startswith('Cartesia TTS HTTP '):
                    status = str(error).rsplit(' ', 1)[-1]
                    if status.isdigit(): reason = 'HTTP ' + status
                failures[provider] = reason
                logger.warning('%s voice generation failed: %s', provider, reason)
                if index == len(chain) - 1:
                    raise RuntimeError('Voice generation failed for all configured providers.') from None


tts_service = TTSService()
