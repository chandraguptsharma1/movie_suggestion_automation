"""OpenRouter vision and image APIs. Free models by default; no paid fallback."""
import base64
import io
import json
import os
from pathlib import Path

import requests
from dotenv import dotenv_values
from PIL import Image

from app.config import ENV_PATH, provider_api_keys
from app.services.gemini_key_service import GeminiAccessError, GeminiKeyService


def option(name, default):
    values = dotenv_values(ENV_PATH) if ENV_PATH.is_file() else {}
    return (values.get(name) or os.getenv(name) or default).strip()


class OpenRouterService:
    def __init__(self):
        self.keys = GeminiKeyService(lambda: {'keys': provider_api_keys('openrouter')}, provider='OpenRouter')

    def status(self):
        return {'configured_keys': len(provider_api_keys('openrouter')),
                'vision_model': option('OPENROUTER_VISION_MODEL', 'nvidia/nemotron-3.5-super-vl:free'),
                'image_model': option('OPENROUTER_IMAGE_MODEL', 'recraft/recraft-v4.1-flash-v2:free')}

    def request(self, endpoint, payload):
        def call(key):
            try:
                response = requests.post('https://openrouter.ai/api/v1/' + endpoint,
                    headers={'Authorization': 'Bearer ' + key, 'X-Title': 'Movie Studio Visual Editions'},
                    json=payload, timeout=(15, 180))
            except requests.RequestException:
                raise GeminiAccessError(503, 'OpenRouter network timeout; retry saved progress.', 'OpenRouter') from None
            if not response.ok:
                raise GeminiAccessError(response.status_code, 'OpenRouter request failed.', 'OpenRouter')
            data = response.json()
            if data.get('error'):
                code = data['error'].get('code', 502)
                raise GeminiAccessError(code if isinstance(code, int) else 502, 'OpenRouter provider error.', 'OpenRouter')
            return data
        return self.keys.run(call, scope=endpoint + ':' + str(payload.get('model')))

    def _chat(self, prompt, image_paths=None, json_mode=False, max_tokens=12000):
        content = [{'type': 'text', 'text': prompt}]
        for path in image_paths or []:
            raw = Path(path).read_bytes()
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError('Vision contact sheet is too large.')
            content.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(raw).decode()}})
        payload = {'model': self.status()['vision_model'],
            'messages': [{'role': 'user', 'content': content}],
            'max_tokens': max_tokens, 'temperature': .25, 'reasoning': {'enabled': False}}
        if json_mode:
            payload['response_format'] = {'type': 'json_object'}
        data = self.request('chat/completions', payload)
        choices = data.get('choices') or []
        text = (choices[0].get('message', {}).get('content') or '') if choices else ''
        if isinstance(text, list):
            text = '\n'.join(part.get('text', '') for part in text)
        reason = choices[0].get('finish_reason') if choices else None
        return text.strip(), reason

    def text(self, prompt, image_paths=None, json_mode=False, max_tokens=12000):
        content, _ = self._chat(prompt, image_paths=image_paths, json_mode=json_mode, max_tokens=max_tokens)
        return content

    def json(self, prompt, image_paths=None):
        text, reason = self._chat(prompt, image_paths=image_paths, json_mode=True)
        if text.startswith('```'):
            text = text.split('\n', 1)[-1].rsplit('```', 1)[0].strip()
        try:
            start = text.find('{')
            if start < 0:
                raise ValueError('No JSON object.')
            return json.JSONDecoder().raw_decode(text[start:])[0]
        except (ValueError, TypeError):
            suffix = ' Output token limit reached.' if reason == 'length' else ''
            raise ValueError('OpenRouter returned incomplete visual-planning JSON.' + suffix + ' Retry from saved progress.') from None

    def image(self, prompt, target):
        data = self.request('images', {'model': self.status()['image_model'], 'prompt': prompt,
            'aspect_ratio': '9:16', 'n': 1, 'response_format': 'b64_json'})
        items = data.get('data') or []
        if not items or not items[0].get('b64_json'):
            raise ValueError('OpenRouter image model returned no inline image. Check the configured image model.')
        encoded = items[0]['b64_json']
        if len(encoded) > 28 * 1024 * 1024:
            raise ValueError('Generated artwork exceeds the size limit.')
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw)) as artwork:
            if min(artwork.size) < 256 or max(artwork.size) > 10000:
                raise ValueError('Generated artwork has invalid dimensions.')
            artwork = artwork.convert('RGB')
            target = Path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix('.tmp')
            artwork.save(temporary, format='PNG')
            temporary.replace(target)
        return {'path': str(target), 'model': self.status()['image_model'], 'usage': data.get('usage', {})}


openrouter_service = OpenRouterService()
