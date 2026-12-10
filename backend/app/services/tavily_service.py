"""Dated web research with server-side, reloadable Tavily key failover."""
import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import requests

from app.config import provider_api_keys
from app.services.gemini_key_service import GeminiAccessError, GeminiKeyService


class TavilyService:
    def __init__(self):
        self.keys = GeminiKeyService(lambda: {'keys': provider_api_keys('tavily')}, provider='Tavily')

    def configured(self):
        return self.keys.configured()

    def provider(self):
        selected = os.getenv('FAN_THEORY_RESEARCH_PROVIDER', 'auto').strip().lower()
        if selected not in ('auto', 'tavily', 'gemini'):
            raise ValueError('FAN_THEORY_RESEARCH_PROVIDER must be auto, tavily or gemini.')
        return 'tavily' if selected == 'tavily' or (selected == 'auto' and self.configured()) else 'gemini'

    @staticmethod
    def date(value):
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).date()
        except (ValueError, TypeError):
            try:
                return parsedate_to_datetime(value).date()
            except (ValueError, TypeError):
                return None

    def search(self, query, cutoff):
        today = datetime.now(timezone.utc).date()
        def request(key):
            try:
                response = requests.post('https://api.tavily.com/search', headers={'Authorization': 'Bearer ' + key},
                    json={'query': query[:400], 'search_depth': 'advanced', 'max_results': 8,
                          'topic': 'general', 'start_date': cutoff.isoformat(), 'end_date': today.isoformat(),
                          'include_published_date': True, 'filter_by_published_date': True,
                          'include_raw_content': True, 'include_answer': False}, timeout=(10, 60))
            except requests.RequestException:
                raise GeminiAccessError(503, 'Tavily network error.', 'Tavily') from None
            if not response.ok:
                raise GeminiAccessError(response.status_code, 'Tavily search request failed.', 'Tavily')
            return response.json()
        result = self.keys.run(request, scope='search')
        sources = []
        seen = set()
        for item in result.get('results') or []:
            published = self.date(item.get('published_date'))
            url = item.get('url') or ''
            if not published or not cutoff <= published <= today or urlsplit(url).scheme != 'https' or url in seen:
                continue
            seen.add(url)
            sources.append({'url': url, 'title': str(item.get('title') or '')[:250],
                'published_date': published.isoformat(),
                'content': str(item.get('raw_content') or item.get('content') or '')[:9000]})
        if not sources:
            raise ValueError('Tavily found no dated sources in the selected freshness window. Widen Research age or choose another topic.')
        return sources

    def search_movie_reviews(self, title, year=None, max_results=4):
        query = f'{title} {year or ""} movie review highlights strengths'.strip()
        def request(key):
            try:
                response = requests.post('https://api.tavily.com/search', headers={'Authorization': 'Bearer ' + key},
                    json={'query': query[:400], 'search_depth': 'basic', 'max_results': max_results,
                          'topic': 'general', 'include_raw_content': False, 'include_answer': False},
                    timeout=(10, 30))
            except requests.RequestException:
                raise GeminiAccessError(503, 'Tavily network error.', 'Tavily') from None
            if not response.ok:
                raise GeminiAccessError(response.status_code, 'Tavily search request failed.', 'Tavily')
            return response.json()
        result = self.keys.run(request, scope='movie_reviews')
        reviews, seen = [], set()
        for item in result.get('results') or []:
            url = item.get('url') or ''
            snippet = str(item.get('content') or '').strip()
            if urlsplit(url).scheme != 'https' or url in seen or not snippet:
                continue
            seen.add(url)
            reviews.append({'url': url, 'title': str(item.get('title') or '')[:160], 'snippet': snippet[:400]})
        return reviews

    def search_images(self, query, max_results=6):
        if not self.configured():
            return []
        blocked_hosts = ('lookaside.fbsbx.com', 'facebook.com', 'instagram.com', 'tiktok.com', 'pinterest.', 'ebay.', 'amazon.')
        def request(key):
            try:
                response = requests.post('https://api.tavily.com/search', headers={'Authorization': 'Bearer ' + key},
                    json={'query': query[:400], 'search_depth': 'basic', 'max_results': max_results,
                          'topic': 'general', 'include_images': True, 'include_image_descriptions': True,
                          'include_raw_content': False, 'include_answer': False}, timeout=(10, 30))
            except requests.RequestException:
                raise GeminiAccessError(503, 'Tavily network error.', 'Tavily') from None
            if not response.ok:
                raise GeminiAccessError(response.status_code, 'Tavily image search request failed.', 'Tavily')
            return response.json()
        result = self.keys.run(request, scope='image_search')
        images, seen = [], set()
        for item in result.get('images') or []:
            if isinstance(item, str):
                url, title, desc = item, '', ''
            elif isinstance(item, dict):
                url = str(item.get('url') or '').strip()
                title = str(item.get('title') or '')[:180]
                desc = str(item.get('description') or '')[:260]
            else:
                continue
            parsed = urlsplit(url)
            host = (parsed.hostname or '').lower()
            if parsed.scheme not in ('http', 'https') or any(b in host for b in blocked_hosts) or url in seen:
                continue
            seen.add(url)
            images.append({'url': url, 'title': title, 'description': desc})
        return images


tavily_service = TavilyService()
