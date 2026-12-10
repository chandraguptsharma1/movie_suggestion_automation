"""Keep review slots at 12:30/18:30 and fan theories at 20:30 India time."""
import json
from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name='IST')
DAILY_TIMES = (time(12, 30), time(18, 30))
FAN_THEORY_TIME = time(20, 30)


def parse_time(value):
    when = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if when.tzinfo is None:
        raise ValueError('YouTube schedule timestamp has no timezone')
    return when


def slot_times(preference='both'):
    if preference not in ('both', 'evening', 'fan_theory'):
        raise ValueError('Unknown publishing slot preference.')
    if preference == 'fan_theory':
        return (FAN_THEORY_TIME,)
    return DAILY_TIMES if preference == 'both' else (DAILY_TIMES[1],)


def slot_bucket(local_time):
    if local_time >= time(19, 30):
        return 2
    return 0 if local_time < time(15, 30) else 1


def next_slot(occupied, current_time=None, preference='both'):
    allowed = slot_times(preference)
    current = (current_time or datetime.now(timezone.utc)).astimezone(IST)
    day = current.date()
    calendar = {}
    for value in occupied:
        local = value.astimezone(IST)
        bucket = slot_bucket(local.time())
        calendar.setdefault(local.date(), []).append(bucket)
    while True:
        taken = calendar.get(day, [])
        if preference == 'fan_theory' or sum(bucket != 2 for bucket in taken) < 2:
            for daily_time in allowed:
                bucket = slot_bucket(daily_time)
                slot = datetime.combine(day, daily_time, IST)
                if slot > current and bucket not in taken:
                    return slot
        day += timedelta(days=1)


def channel_schedule(youtube, job, jobs_root, current_time=None):
    """Read all owner-visible uploads, including private/scheduled videos.

    Never guess a free slot if YouTube cannot return the channel queue.
    Local confirmed reservations cover YouTube's indexing delay.
    """
    preference = job.get('schedule_slot', 'both')
    allowed = slot_times(preference)
    channels = youtube.channels().list(part='contentDetails', mine=True).execute().get('items', [])
    channel = next((item for item in channels if item.get('id') == job['channel_id']), None)
    if not channel:
        raise ValueError('Original YouTube channel connect karein before scheduling.')
    playlist = channel.get('contentDetails', {}).get('relatedPlaylists', {}).get('uploads')
    if not playlist:
        raise ValueError('Channel uploads queue unavailable; schedule slot safely check nahi ho saka.')
    reservations, total, token, visited = {}, 0, None, set()
    while True:
        args = {'part': 'contentDetails', 'playlistId': playlist, 'maxResults': 50}
        if token:
            args['pageToken'] = token
        page = youtube.playlistItems().list(**args).execute()
        ids = [item.get('contentDetails', {}).get('videoId') for item in page.get('items', [])]
        ids = [value for value in ids if value and value != job['video_id']]
        if ids:
            videos = youtube.videos().list(part='snippet,status', id=','.join(ids), maxResults=50).execute().get('items', [])
            for video in videos:
                if video.get('snippet', {}).get('channelId') != job['channel_id']:
                    continue
                status = video.get('status', {})
                if status.get('uploadStatus') in ('deleted', 'failed', 'rejected'):
                    continue
                if status.get('privacyStatus') == 'private' and not status.get('publishAt'):
                    continue
                stamp = status.get('publishAt') or video.get('snippet', {}).get('publishedAt')
                if not stamp:
                    raise ValueError('Channel video date missing; schedule queue verify karein.')
                reservations[video['id']] = parse_time(stamp)
                total += 1
        token = page.get('nextPageToken')
        if not token:
            break
        if token in visited:
            raise ValueError('YouTube queue pagination incomplete. Retry schedule check.')
        visited.add(token)
    for path in jobs_root.glob('*/job.json'):
        saved = json.loads(path.read_text(encoding='utf-8'))
        if (saved.get('channel_id') == job['channel_id'] and saved.get('video_id') != job['video_id']
                and saved.get('state') == 'SCHEDULED' and saved.get('publish_at')):
            reservations.setdefault(saved['video_id'], parse_time(saved['publish_at']))
    occupied = list(reservations.values())
    current = current_time or datetime.now(timezone.utc)
    existing = job.get('publish_at') if job.get('state') == 'SCHEDULED' else None
    existing = parse_time(existing) if existing else None
    if existing and existing > current and existing.astimezone(IST).time() in allowed:
        slot = existing.astimezone(IST)
    else:
        slot = next_slot(occupied, current, preference)
    times = [value.strftime('%H:%M') for value in allowed]
    return {'publish_at': slot.astimezone(timezone.utc).isoformat(), 'publish_at_ist': slot.isoformat(),
            'timezone': 'Asia/Kolkata', 'daily_time': ','.join(times), 'schedule_slot': preference,
            'daily_times': times, 'max_videos_per_day': 3,
            'max_review_videos_per_day': 2, 'max_fan_theory_videos_per_day': 1, 'checked_videos': total,
            'latest_occupied_date': max(occupied).astimezone(IST).date().isoformat() if occupied else None}
