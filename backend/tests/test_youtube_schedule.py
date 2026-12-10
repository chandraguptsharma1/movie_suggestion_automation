import json
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from app.services.youtube_schedule_service import channel_schedule, next_slot, parse_time
from app.services.youtube_upload_service import YouTubeUploadService


@pytest.mark.parametrize('current,occupied,expected', [
    ('2026-10-24T12:59:00Z', [], '2026-10-24T18:30:00+05:30'),
    ('2026-10-24T13:00:00Z', [], '2026-10-25T12:30:00+05:30'),
    ('2026-10-24T14:00:00Z', [], '2026-10-25T12:30:00+05:30'),
    ('2026-10-24T10:00:00Z', ['2026-10-24T00:10:00Z'], '2026-10-24T18:30:00+05:30'),
    ('2026-10-24T10:00:00Z', ['2026-10-29T13:00:00Z'], '2026-10-24T18:30:00+05:30'),
    # UTC date is still the 24th but the occupied video's India date is the 25th.
    ('2026-10-24T10:00:00Z', ['2026-10-24T20:00:00Z'], '2026-10-24T18:30:00+05:30'),
    ('2026-12-31T10:00:00Z', ['2026-12-31T13:00:00Z'], '2027-01-01T12:30:00+05:30'),
    ('2026-11-01T04:00:00Z', [], '2026-11-01T12:30:00+05:30'),
    ('2026-11-01T07:00:00Z', [], '2026-11-01T18:30:00+05:30'),
    ('2026-11-01T04:00:00Z', ['2026-11-01T13:00:00Z'], '2026-11-01T12:30:00+05:30'),
    ('2026-11-01T04:00:00Z', ['2026-11-01T07:00:00Z','2026-11-01T13:00:00Z'], '2026-11-02T12:30:00+05:30'),
    ('2026-11-01T04:00:00Z', ['2026-11-01T02:00:00Z','2026-11-01T03:00:00Z'], '2026-11-02T12:30:00+05:30'),
])
def test_next_daily_1830_slot(current, occupied, expected):
    assert next_slot([parse_time(value) for value in occupied], parse_time(current)).isoformat() == expected


def channel():
    youtube = Mock()
    youtube.channels().list().execute.return_value = {'items': [
        {'id': 'channel1', 'contentDetails': {'relatedPlaylists': {'uploads': 'uploads1'}}}]}
    return youtube


def test_reads_all_pages_and_prefers_scheduled_date_over_upload_date(tmp_path):
    youtube = channel()
    youtube.playlistItems().list().execute.side_effect = [
        {'items': [{'contentDetails': {'videoId': 'current'}}, {'contentDetails': {'videoId': 'old'}}], 'nextPageToken': 'page2'},
        {'items': [{'contentDetails': {'videoId': 'future'}}]},
    ]
    youtube.videos().list().execute.side_effect = [
        {'items': [{'id':'old', 'snippet': {'channelId': 'channel1', 'publishedAt': '2026-10-24T10:00:00Z'}, 'status': {'privacyStatus': 'public'}}]},
        {'items': [{'id':'future', 'snippet': {'channelId': 'channel1', 'publishedAt': '2026-10-24T10:00:00Z'}, 'status': {'privacyStatus': 'private', 'publishAt': '2026-10-28T13:00:00Z'}}]},
    ]
    plan = channel_schedule(youtube, {'channel_id': 'channel1', 'video_id': 'current'}, tmp_path, parse_time('2026-10-24T09:00:00Z'))
    assert plan['publish_at_ist'] == '2026-10-25T12:30:00+05:30'
    assert plan['checked_videos'] == 2
    calls = youtube.videos().list.call_args_list
    assert calls[-2].kwargs['id'] == 'old'
    assert calls[-1].kwargs['id'] == 'future'
    assert youtube.playlistItems().list.call_args.kwargs['pageToken'] == 'page2'


def test_local_reservation_covers_remote_indexing_delay_and_retry_is_stable(tmp_path):
    youtube = channel()
    youtube.playlistItems().list().execute.return_value = {'items': []}
    directory = tmp_path / '9'
    directory.mkdir()
    (directory / 'job.json').write_text(json.dumps({'channel_id': 'channel1', 'video_id': 'other', 'state': 'SCHEDULED', 'publish_at': '2026-10-30T13:00:00Z'}))
    job = {'channel_id': 'channel1', 'video_id': 'current'}
    current = parse_time('2026-10-24T09:00:00Z')
    assert channel_schedule(youtube, job, tmp_path, current)['publish_at_ist'] == '2026-10-24T18:30:00+05:30'
    job.update(state='SCHEDULED', publish_at='2026-10-25T13:00:00Z')
    assert channel_schedule(youtube, job, tmp_path, current)['publish_at_ist'] == '2026-10-25T18:30:00+05:30'


def test_queue_failure_never_falls_back_to_guessed_date(tmp_path):
    youtube = channel()
    youtube.playlistItems().list().execute.side_effect = RuntimeError('YouTube unavailable')
    with pytest.raises(RuntimeError):
        channel_schedule(youtube, {'channel_id': 'channel1', 'video_id': 'current'}, tmp_path)
    youtube.videos().update.assert_not_called()


@pytest.mark.parametrize('occupied,expected', [
    ([], '2026-11-27T18:30:00+05:30'),
    (['2026-11-27T13:00:00Z'], '2026-11-28T18:30:00+05:30'),
    (['2026-11-27T07:00:00Z'], '2026-11-27T18:30:00+05:30'),
])
def test_evening_preference_never_takes_morning_slot(occupied, expected):
    assert next_slot([parse_time(value) for value in occupied],
        parse_time('2026-11-27T04:00:00Z'), 'evening').isoformat() == expected


def test_evening_queue_reservations_and_existing_schedule(tmp_path):
    youtube = channel()
    youtube.playlistItems().list().execute.return_value = {'items': []}
    saved = tmp_path / '136'
    saved.mkdir()
    (saved / 'job.json').write_text(json.dumps({'channel_id': 'channel1', 'video_id': 'other',
        'state': 'SCHEDULED', 'publish_at': '2026-11-27T13:00:00Z'}))
    job = {'channel_id': 'channel1', 'video_id': 'current', 'schedule_slot': 'evening'}
    current = parse_time('2026-11-27T04:00:00Z')
    plan = channel_schedule(youtube, job, tmp_path, current)
    assert plan['publish_at_ist'] == '2026-11-28T18:30:00+05:30'
    assert plan['daily_times'] == ['18:30']
    job.update(state='SCHEDULED', publish_at='2026-11-28T07:00:00Z')
    assert channel_schedule(youtube, job, tmp_path, current)['publish_at_ist'] == '2026-11-28T18:30:00+05:30'


def test_invalid_preference_cannot_silently_choose_a_slot():
    with pytest.raises(ValueError):
        next_slot([], preference='typo')


def test_fan_theory_uses_third_slot_after_both_movie_reviews():
    occupied = [parse_time('2026-11-27T07:00:00Z'), parse_time('2026-11-27T13:00:00Z')]
    current = parse_time('2026-11-27T04:00:00Z')
    first = next_slot(occupied, current, 'fan_theory')
    assert first.isoformat() == '2026-11-27T20:30:00+05:30'
    assert next_slot(occupied + [first], current, 'fan_theory').isoformat() == '2026-11-28T20:30:00+05:30'


def test_fan_theory_reservation_leaves_both_review_slots_available():
    night = parse_time('2026-11-27T15:00:00Z')
    current = parse_time('2026-11-27T04:00:00Z')
    midday = next_slot([night], current)
    assert midday.isoformat() == '2026-11-27T12:30:00+05:30'
    assert next_slot([night, midday], current).isoformat() == '2026-11-27T18:30:00+05:30'


def test_fan_theory_after_cutoff_waits_for_next_day():
    assert next_slot([], parse_time('2026-11-27T15:00:00Z'), 'fan_theory').isoformat() == '2026-11-28T20:30:00+05:30'


def test_fan_theory_channel_queue_honors_local_night_reservations(tmp_path):
    youtube = channel()
    youtube.playlistItems().list().execute.return_value = {'items': []}
    saved = tmp_path / '136'
    saved.mkdir()
    (saved / 'job.json').write_text(json.dumps({'channel_id': 'channel1', 'video_id': 'other',
        'state': 'SCHEDULED', 'publish_at': '2026-11-27T15:00:00Z'}))
    job = {'channel_id': 'channel1', 'video_id': 'current', 'schedule_slot': 'fan_theory'}
    plan = channel_schedule(youtube, job, tmp_path, parse_time('2026-11-27T04:00:00Z'))
    assert plan['publish_at_ist'] == '2026-11-28T20:30:00+05:30'
    assert plan['daily_times'] == ['20:30']
    assert plan['max_fan_theory_videos_per_day'] == 1
