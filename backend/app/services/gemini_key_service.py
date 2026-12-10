"""Shared key failover for text, grounded research, video files and speech.

Callbacks receive one credential at a time. Video callbacks must upload and
delete their files with that same credential before trying another credential.
"""
import hashlib
import threading
import time

from app.config import gemini_configuration


class GeminiAccessError(RuntimeError):
    def __init__(self, code, message, provider='Gemini'):
        self.code = code
        self.provider = provider
        super().__init__(message)


def status_code(exc):
    code = getattr(exc, 'code', None)
    if code is None:
        code = getattr(getattr(exc, 'response', None), 'status_code', None)
    return code if isinstance(code, int) else None


def can_switch_key(exc):
    code = status_code(exc)
    return code in (401, 402, 403, 429, 432, 433, 500, 502, 503, 504) or (
        code == 400 and ('API_KEY_INVALID' in str(exc) or 'API key not valid' in str(exc)))


class GeminiKeyService:
    def __init__(self, configuration=None, clock=None, provider='Gemini'):
        self.configuration = configuration or gemini_configuration
        self.clock = clock or time.time
        self.lock = threading.RLock()
        self.cooldowns = {}
        self.signature = None
        self.preferred = {}
        self.provider = provider

    @staticmethod
    def identity(key):
        return hashlib.sha256(key.encode()).hexdigest()

    def configured(self):
        return bool(self.configuration()['keys'])

    def run(self, operation, scope='generation'):
        keys = self.configuration()['keys']
        if not keys:
            raise ValueError(f'Configure {self.provider.upper()}_API_KEYS in backend/.env.')
        signature = tuple(self.identity(key) for key in keys)
        with self.lock:
            if signature != self.signature:
                self.signature = signature
                self.cooldowns.clear()
                self.preferred.clear()
            preferred = self.preferred.get(scope)
            order = sorted(keys, key=lambda key: self.identity(key) != preferred)
        errors = []
        for key in order:
            identity = self.identity(key)
            with self.lock:
                blocked = [self.cooldowns.get((identity, item)) for item in ('*', scope)]
                active = next((entry for entry in blocked if entry and entry[0] > self.clock()), None)
            if active:
                errors.append(active[1])
                continue
            try:
                result = operation(key)
            except Exception as exc:
                if not can_switch_key(exc):
                    # Never propagate provider messages/URLs containing credentials.
                    code = status_code(exc)
                    if code is not None:
                        raise GeminiAccessError(code, f'{self.provider} request rejected (HTTP {code}). Check model support and request configuration.', self.provider) from None
                    raise
                code = status_code(exc)
                errors.append(code)
                global_failure = code in (400, 401, 403)
                with self.lock:
                    self.cooldowns[(identity, '*' if global_failure else scope)] = (
                        self.clock() + (900 if code in (402, 429, 432, 433) else 300 if global_failure else 30), code)
                continue
            with self.lock:
                self.preferred[scope] = identity
            return result
        # A quota-limited valid credential is more useful than invalid credentials
        # when deciding whether the automation should wait or require correction.
        code = 429 if any(c in (402, 429, 432, 433) for c in errors) else next((c for c in errors if c in (500, 502, 503, 504)), errors[-1] if errors else 401)
        message = ('All available Gemini keys are quota-limited or unavailable; automatic retry will wait for quota.'
                   if code == 429 else 'No configured Gemini key succeeded. Check key validity, permissions and model access.')
        if code == 400:
            message = 'API_KEY_INVALID: No configured Gemini key was accepted. Check the API keys in backend/.env.'
        message = message.replace('Gemini', self.provider)
        raise GeminiAccessError(code, f'{message} (HTTP {code}).', self.provider) from None


gemini_keys = GeminiKeyService()


def generate_content(genai, **kwargs):
    def generate(key):
        client = genai.Client(api_key=key, http_options={'timeout': 120000})
        try:
            return client.models.generate_content(**kwargs)
        finally:
            client.close()
    return gemini_keys.run(generate, scope='content:' + str(kwargs.get('model', '')))
