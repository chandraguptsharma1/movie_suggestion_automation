from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from app.services.tavily_service import TavilyService
from app.services.gemini_key_service import GeminiAccessError


def setup_service(monkeypatch):
    monkeypatch.setattr('app.services.tavily_service.provider_api_keys', lambda _: ['first', 'second'])
    return TavilyService()


def test_search_fails_over_and_filters_dates(monkeypatch):
    service = setup_service(monkeypatch)
    today = datetime.now(timezone.utc).date()
    first = Mock(ok=False, status_code=401)
    second = Mock(ok=True)
    second.json.return_value = {'results': [
        {'url': 'https://example.com/fresh', 'published_date': today.isoformat(), 'content': 'fresh'},
        {'url': 'https://example.com/old', 'published_date': '2020-01-01'},
        {'url': 'https://example.com/undated'},
        {'url': 'https://example.com/fresh', 'published_date': today.isoformat()},
    ]}
    post = Mock(side_effect=[first, second])
    monkeypatch.setattr('app.services.tavily_service.requests.post', post)
    results = service.search('film theory', today-timedelta(days=14))
    assert [r['url'] for r in results] == ['https://example.com/fresh']
    assert [c.kwargs['headers']['Authorization'] for c in post.call_args_list] == ['Bearer first', 'Bearer second']
    assert post.call_args.kwargs['json']['filter_by_published_date'] is True


def test_no_fresh_results_does_not_invent_research(monkeypatch):
    service = setup_service(monkeypatch)
    response = Mock(ok=True)
    response.json.return_value = {'results': []}
    monkeypatch.setattr('app.services.tavily_service.requests.post', Mock(return_value=response))
    with pytest.raises(ValueError, match='no dated sources'):
        service.search('film theory', datetime.now(timezone.utc).date())


def test_exhausted_credits_have_correct_provider(monkeypatch):
    service = setup_service(monkeypatch)
    monkeypatch.setattr('app.services.tavily_service.requests.post', Mock(return_value=Mock(ok=False, status_code=432)))
    with pytest.raises(GeminiAccessError) as error:
        service.search('film theory', datetime.now(timezone.utc).date())
    assert error.value.provider == 'Tavily'
    assert error.value.code == 429
    assert 'Gemini' not in str(error.value)


def test_auto_chooses_tavily_when_key_is_configured(monkeypatch):
    monkeypatch.delenv('FAN_THEORY_RESEARCH_PROVIDER', raising=False)
    assert setup_service(monkeypatch).provider() == 'tavily'


def test_tavily_date_formats():
    assert TavilyService.date('Tue, 24 Nov 2026 17:00:00 GMT').isoformat() == '2026-11-24'
    assert TavilyService.date('2026-11-24T17:00:00Z').isoformat() == '2026-11-24'
    assert TavilyService.date(None) is None


def test_movie_matching_preserves_sequel_identity():
    from app.services.fan_theory_service import canonical_movie_title
    assert canonical_movie_title('Brahmastra Part 2: Dev') == canonical_movie_title('Brahm\u0101stra Part Two: Dev')
    assert canonical_movie_title('Brahmastra Part 2: Dev') != canonical_movie_title('Brahmastra Part One: Shiva')


def test_related_footage_uses_only_released_collection_parts(monkeypatch):
    from app.services.tmdb_service import TMDBService
    details, collection = Mock(), Mock()
    details.json.return_value = {'belongs_to_collection': {'id': 99}}
    collection.json.return_value = {'parts': [
        {'id': 1, 'title': 'Released', 'release_date': '2022-01-01'},
        {'id': 2, 'title': 'Target', 'release_date': '2022-01-01'},
        {'id': 3, 'title': 'Future', 'release_date': '2099-01-01'},
        {'id': 4, 'title': 'Undated'}]}
    monkeypatch.setattr('app.services.tmdb_service.requests.get', Mock(side_effect=[details, collection]))
    assert [part['tmdb_id'] for part in TMDBService().fetch_released_collection_parts(2)] == [1]


def test_search_movie_reviews_returns_highlights(monkeypatch):
    service = setup_service(monkeypatch)
    resp = Mock(ok=True)
    resp.json.return_value = {'results': [
        {'url': 'https://example.com/r1', 'title': 'Review 1', 'content': 'Great slapstick comedy.'},
        {'url': 'http://insecure.example/r2', 'title': 'Skip', 'content': 'Insecure URL'},
    ]}
    monkeypatch.setattr('app.services.tavily_service.requests.post', Mock(return_value=resp))
    reviews = service.search_movie_reviews('Home Alone', '1990')
    assert len(reviews) == 1
    assert reviews[0]['url'] == 'https://example.com/r1'
    assert 'slapstick' in reviews[0]['snippet']
