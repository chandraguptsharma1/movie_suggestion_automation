"""Instagram Login for professional accounts; credentials never enter public storage."""
import json
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import requests
from app.config import settings


class InstagramOAuthService:
    def __init__(self, config=None, http=None):
        self.config = config or settings
        self.root = Path(self.config.instagram_private_dir)
        if self.root.resolve().is_relative_to(self.config.storage_path.resolve()):
            raise ValueError('Instagram credentials must be outside public storage.')
        self.http = http or requests.Session()
        self.lock = threading.RLock()

    @property
    def configured(self):
        return bool(self.config.instagram_app_id and self.config.instagram_app_secret and self.config.instagram_redirect_uri)

    def write(self, name, data):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.root / name
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(data), encoding='utf-8')
        temporary.chmod(0o600)
        temporary.replace(path)

    def read(self, name):
        path = self.root / name
        return json.loads(path.read_text('utf-8')) if path.exists() else None

    @staticmethod
    def result(response):
        try:
            data = response.json()
        except ValueError:
            raise ValueError('Instagram returned an unreadable response. Try reconnecting.') from None
        if not response.ok or data.get('error'):
            error = data.get('error') or {}
            code = error.get('code') if isinstance(error, dict) else None
            # Do not echo provider messages/URLs which may contain credentials.
            raise ValueError(f'Instagram request failed (HTTP {response.status_code}, code {code or "unknown"}). Check account permissions or reconnect.')
        return data

    def begin(self, origin):
        from app.routes.youtube_security import is_trusted_origin
        if not self.configured:
            raise ValueError('Set INSTAGRAM_APP_ID, INSTAGRAM_APP_SECRET and INSTAGRAM_REDIRECT_URI in backend/.env, then restart backend.')
        if not is_trusted_origin(origin):
            raise ValueError('Connect Instagram from the local application or configured origin.')
        redirect = self.config.instagram_redirect_uri
        target = urlsplit(redirect)
        if target.scheme != 'https' and not (target.scheme == 'http' and target.hostname in ('localhost', '127.0.0.1')):
            raise ValueError('Use the exact Meta-approved HTTPS OAuth callback URL.')
        state = secrets.token_urlsafe(32)
        with self.lock:
            self.write('oauth_' + state + '.json', {'origin': origin, 'expires': time.time() + 600, 'redirect': redirect})
        return {'auth_url': 'https://www.instagram.com/oauth/authorize?' + urlencode({
            'client_id': self.config.instagram_app_id, 'redirect_uri': redirect,
            'response_type': 'code', 'scope': 'instagram_business_basic,instagram_business_content_publish',
            'state': state, 'force_reauth': 'true', 'enable_fb_login': '0'}), 'redirect_uri': redirect}

    def complete(self, code, state):
        if not state or len(state) > 128 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in state):
            raise ValueError('Invalid Instagram OAuth state.')
        with self.lock:
            pending = self.read('oauth_' + state + '.json')
            if not pending:
                raise ValueError('OAuth request missing or already used.')
            (self.root / ('oauth_' + state + '.json')).unlink()
            if pending['expires'] < time.time() or not code:
                raise ValueError('Instagram consent expired or was declined.')
            short = self.result(self.http.post('https://api.instagram.com/oauth/access_token', data={
                'client_id': self.config.instagram_app_id, 'client_secret': self.config.instagram_app_secret,
                'grant_type': 'authorization_code', 'redirect_uri': pending['redirect'], 'code': code}, timeout=30))
            long = self.result(self.http.get('https://graph.instagram.com/access_token', params={
                'grant_type': 'ig_exchange_token', 'client_secret': self.config.instagram_app_secret,
                'access_token': short['access_token']}, timeout=30))
            profile = self.result(self.http.get(self.base + '/me', params={'fields': 'user_id,username'},
                headers={'Authorization': 'Bearer ' + long['access_token']}, timeout=30))
            if profile['username'].lower() != self.config.instagram_username.lower():
                raise ValueError('Wrong account. Connect @' + self.config.instagram_username)
            self.write('token.json', {'access_token': long['access_token'], 'user_id': str(profile['user_id']),
                'username': profile['username'], 'expires': time.time() + int(long.get('expires_in', 5184000)),
                'issued': time.time()})
            return pending['origin']

    @property
    def base(self):
        return 'https://graph.instagram.com/' + self.config.instagram_api_version

    def credentials(self):
        with self.lock:
            token = self.read('token.json')
            if not token or token['expires'] <= time.time():
                raise ValueError('Connect @' + self.config.instagram_username + ' from the Instagram panel.')
            if token['expires'] - time.time() < 7 * 86400 and time.time() - token['issued'] >= 86400:
                refreshed = self.result(self.http.get('https://graph.instagram.com/refresh_access_token', params={
                    'grant_type': 'ig_refresh_token', 'access_token': token['access_token']}, timeout=30))
                token.update(access_token=refreshed['access_token'], issued=time.time(),
                    expires=time.time() + int(refreshed.get('expires_in', 5184000)))
                self.write('token.json', token)
            return token

    def api(self, method, path, **params):
        token = self.credentials()
        response = self.http.request(method, self.base + '/' + path,
            headers={'Authorization': 'Bearer ' + token['access_token']},
            **({'params': params} if method == 'GET' else {'data': params}), timeout=60)
        return self.result(response)

    def account(self):
        token = self.read('token.json')
        return {'configured': self.configured, 'expected_username': self.config.instagram_username,
            'is_authenticated': bool(token and token['expires'] > time.time()),
            'username': token.get('username') if token else None,
            'expires_at': token.get('expires') if token else None,
            'media_configured': bool(self.config.cloudinary_cloud_name and self.config.cloudinary_api_key and self.config.cloudinary_api_secret)}

    def disconnect(self):
        with self.lock:
            (self.root / 'token.json').unlink(missing_ok=True)


instagram_oauth = InstagramOAuthService()
