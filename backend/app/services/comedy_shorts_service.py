"""Two-character Shorts with per-turn voices and measured audio timing."""
import hashlib
import json
import logging
import subprocess
import threading
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from pydantic import BaseModel, Field, model_validator
from app.config import settings, voice_configuration
from app.database import project_repo
from app.services.tts_service import CartesiaTTSService
from app.services.sarvam_tts_service import SarvamTTSService
from app.services.video_composer_service import video_composer_service as composer
from app.services.cinematic_review_service import ass_time, clean_ass
from app.services.trailer_downloader_service import trailer_downloader_service

logger = logging.getLogger(__name__)


class ComedyRenderError(ValueError):
    """Safe, user-actionable rendering errors; provider responses remain private."""


class ComedySpeaker(BaseModel):
    id: Literal['monty', 'bunty']
    name: str = Field(min_length=1, max_length=24)
    provider: Literal['sarvam', 'cartesia'] = 'sarvam'
    voice_id: str = Field(min_length=1, max_length=100)
    pace: float = Field(default=1.05, ge=.8, le=1.3, allow_inf_nan=False)


class ComedyTurn(BaseModel):
    speaker: Literal['monty', 'bunty']
    text: str = Field(min_length=1, max_length=500)
    pause_after: float = Field(default=.16, ge=0, le=.8, allow_inf_nan=False)
    source_start: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class ComedyPlan(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    movie_title: str = Field(default='Avengers: Doomsday', min_length=1, max_length=100)
    trailer_url: str = ''
    source_project_id: int | None = Field(default=None, gt=0)
    speakers: list[ComedySpeaker] = Field(min_length=2, max_length=2)
    turns: list[ComedyTurn] = Field(min_length=4, max_length=32)
    include_bgm: bool = True

    @model_validator(mode='after')
    def check_dialogue(self):
        if {s.id for s in self.speakers} != {'monty', 'bunty'}:
            raise ValueError('Choose two different character IDs.')
        if len({(s.provider, s.voice_id.strip().lower()) for s in self.speakers}) != 2:
            raise ValueError('Choose a different voice for each character.')
        if {t.speaker for t in self.turns} != {'monty', 'bunty'}:
            raise ValueError('Both characters must have dialogue.')
        if any(not t.text.strip() or any(c in t.text for c in '[]{}') for t in self.turns):
            raise ValueError('Enter spoken dialogue only, without stage directions.')
        count = sum(len(t.text.split()) for t in self.turns)
        if not 100 <= count <= 260:
            raise ValueError('Keep the Short between 100 and 260 spoken words.')
        if self.trailer_url:
            parsed = urlparse(self.trailer_url)
            if parsed.scheme != 'https' or parsed.hostname not in {'www.youtube.com', 'youtube.com', 'youtu.be'} or parsed.username:
                raise ValueError('Use an HTTPS YouTube trailer URL.')
        return self


def doomsday_preset():
    lines = [
        ('monty', 'भाई, डूम्सडे का ट्रेलर देखा? स्टीव की रिटायरमेंट कैंसिल!', .15),
        ('bunty', 'मार्वल में पेंशन मिलती है, छुट्टी नहीं। दुनिया हिली नहीं कि पुराने कर्मचारी को फोन!', .28),
        ('monty', 'लेकिन स्टीव, पेगी और बेटे वाला हिस्सा अच्छा है। इस बार बचाने के लिए अपना घर भी है।', .16),
        ('bunty', 'बेटे को पता चलेगा, पापा का पुराना टिफिन असल में कैप्टन अमेरिका की ढाल थी!', .32),
        ('monty', 'और डॉक्टर डूम का खतरा! मुझे उसका मकसद जानना है, सिर्फ खतरनाक लुक नहीं।', .16),
        ('bunty', 'आर डी जे को देखकर भरोसा करने की आदत है। अब वही आएँ तो दरवाज़ा बंद करना पड़ेगा!', .3),
        ('monty', 'एक्स मेन, एवेंजर्स और फैंटास्टिक फोर साथ! ये टीम अप बड़े पर्दे पर मज़ेदार हो सकता है।', .16),
        ('bunty', 'इतने हीरो हैं कि लड़ाई से पहले हाज़िरी में इंटरवल हो जाएगा। थॉर? प्रेज़ेंट सर!', .35),
        ('monty', 'बस सैम विल्सन को भी लीड करने का मौका मिले। स्टीव की वापसी में नया कैप्टन दबना नहीं चाहिए।', .16),
        ('bunty', 'सही। ढाल देकर ये मत बोलना, बेटा, पार्किंग देख लो!', .3),
        ('monty', 'मेरा फैसला, इमोशन और क्रॉसओवर में दम है। अब डूम और इतने किरदारों को कहानी में जगह चाहिए।', .16),
        ('bunty', 'टिकट लूँगा, लेकिन सवाल भी पूछूँगा। फैन हूँ, मार्वल का फूफा नहीं!', .4),
        ('monty', 'तुम किसकी टीम में हो, डूम या एवेंजर्स? कमेंट करो, शर्मा स्टूडियो फॉलो करो!', .12),
    ]
    # Reviewed source positions in Marvel's final trailer: family, Doom, team-up, Sam.
    positions = [72, 70, 18, 12, 82, 84, 142, 145, 104, 107, 145, 151, 143]
    return ComedyPlan(title='Doomsday: retirement cancelled! | Monty × Bunty',
        speakers=[ComedySpeaker(id='monty', name='Monty', voice_id='vipul_hi_social', pace=1.06),
                  ComedySpeaker(id='bunty', name='Bunty', voice_id='aditya_hi_conversational', pace=1.02)],
        trailer_url='https://www.youtube.com/watch?v=Wb8Tq_HD4E8',
        turns=[ComedyTurn(speaker=s, text=t, pause_after=p, source_start=pos)
               for (s, t, p), pos in zip(lines, positions, strict=True)])


def join_turn_audio(turns, files, target):
    """Measure PCM frames including pauses; inputs are normalized mono PCM16, 24 kHz."""
    timeline = []
    with wave.open(str(target), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        frame_cursor = 0
        for turn, path in zip(turns, files, strict=True):
            with wave.open(str(path), 'rb') as source:
                if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 24000):
                    raise ValueError('Turn audio must be mono PCM16 at 24 kHz.')
                frames = source.readframes(source.getnframes())
            length = len(frames) // 2
            if length < 2400:
                raise ValueError('Generated turn is empty or too short.')
            pause = round(turn.pause_after * 24000)
            timeline.append({**turn.model_dump(), 'start': frame_cursor / 24000,
                             'speech_end': (frame_cursor + length) / 24000,
                             'end': (frame_cursor + length + pause) / 24000})
            out.writeframes(frames)
            out.writeframes(b'\0\0' * pause)
            frame_cursor += length + pause
    return timeline


def write_comedy_captions(path, plan, timeline):
    header = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Monty,Nirmala UI,66,&H00FFFFFF,&H000000FF,&H0014100B,&HB014100B,-1,0,0,0,100,100,0,0,1,4,1,2,85,85,390,1
Style: Bunty,Nirmala UI,66,&H00FFFFFF,&H000000FF,&H0014100B,&HB014100B,-1,0,0,0,100,100,0,0,1,4,1,2,85,85,390,1
Style: Badge,Arial,42,&H0000DAFF,&H000000FF,&H0014100B,&HB014100B,-1,0,0,0,100,100,1,0,3,15,0,2,80,80,520,1
Style: Brand,Arial,31,&H00FFFFFF,&H000000FF,&H0014100B,&HB014100B,-1,0,0,0,100,100,2,0,1,3,0,8,65,65,160,1
Style: Title,Arial,83,&H0000DAFF,&H000000FF,&H0014100B,&HB014100B,-1,0,0,0,100,100,1,0,1,4,1,8,65,65,275,1
Style: Subtitle,Arial,34,&H00FFFFFF,&H000000FF,&H0014100B,&HB014100B,-1,0,0,0,100,100,1,0,1,3,0,8,65,65,385,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    events = []
    def event(start, end, style, text):
        events.append(f'Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}')
    event(0, timeline[-1]['end'], 'Brand', 'SHARMA STUDIO  /  COMEDY TRAILER REVIEW')
    event(0, timeline[-1]['end'], 'Title', clean_ass(plan.movie_title).upper())
    event(0, timeline[-1]['end'], 'Subtitle', 'MONTY x BUNTY  /  HYPE MEETS REALITY')
    names = {s.id: s.name for s in plan.speakers}
    for turn in timeline:
        color = '&H0000DAFF&' if turn['speaker'] == 'monty' else '&H00E5EF66&'
        event(turn['start'], turn['end'], 'Badge', r'{\c' + color + '}' + clean_ass(names[turn['speaker']]).upper())
        words = turn['text'].split()
        groups = [words[i:i+5] for i in range(0, len(words), 5)]
        cursor = turn['start']
        for index, group in enumerate(groups):
            end = cursor + (turn['speech_end'] - turn['start']) * len(group) / len(words)
            if index == len(groups) - 1:
                end = turn['end']
            event(cursor, end, turn['speaker'].title(), r'{\fad(45,45)}' + clean_ass(' '.join(group)))
            cursor = end
    path.write_text(header + '\n'.join(events) + '\n', encoding='utf-8-sig')


class ComedyShortsService:
    def __init__(self):
        self._lock = threading.RLock()
        self._active = set()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='comedy-short')

    def get(self, pid):
        project = project_repo.get_by_id(pid)
        if not project or (project.get('script_data_json') or {}).get('mode') != 'dual_comedy':
            raise ValueError('Comedy Short not found.')
        return project

    def recover_interrupted(self):
        """Single server process: retain caches and make interrupted jobs retryable."""
        for project in project_repo.list_all(limit=1000):
            if (project.get('script_data_json') or {}).get('mode') == 'dual_comedy' and project['status'] in {'COMEDY_QUEUED', 'COMEDY_RENDERING'}:
                project_repo.update(project['id'], {'status': 'COMEDY_ERROR',
                    'notes': 'Render interrupted by a server restart. Retry to reuse cached voice turns.'})

    def create(self, plan):
        if plan.source_project_id:
            source = project_repo.get_by_id(plan.source_project_id)
            if not source or not source.get('source_videos_json'):
                raise ValueError('Source project has no trailer clips.')
        return project_repo.create({'job_code': 'COMEDY-' + uuid.uuid4().hex[:10].upper(),
            'title': plan.title, 'movie_count': 1, 'movies_json': [{'title': plan.movie_title}],
            'script_text': '\n'.join(t.text for t in plan.turns),
            'script_data_json': {'mode': 'dual_comedy', 'comedy_plan': plan.model_dump()},
            'status': 'COMEDY_DRAFT', 'notes': 'Two-character trailer review. Original comedy commentary.'})

    def save(self, pid, plan):
        with self._lock:
            self.get(pid)
            if pid in self._active:
                raise ValueError('Wait for the current render to finish before editing.')
            return project_repo.update(pid, {'title': plan.title, 'script_text': '\n'.join(t.text for t in plan.turns),
                'movies_json': [{'title': plan.movie_title}], 'script_data_json': {'mode': 'dual_comedy', 'comedy_plan': plan.model_dump()},
                'status': 'COMEDY_DRAFT', 'progress_percent': 10, 'voice_audio_path': '',
                'voice_data_json': {}, 'final_video_path': '', 'notes': 'Script saved. Render to apply changes.'})

    def start(self, pid):
        with self._lock:
            project = self.get(pid)
            if pid in self._active:
                return project
            plan = ComedyPlan.model_validate(project['script_data_json']['comedy_plan'])
            if not plan.trailer_url and not plan.source_project_id and not project.get('source_videos_json'):
                raise ValueError('Choose a trailer URL or an existing source project.')
            self._active.add(pid)
            project = project_repo.update(pid, {'status': 'COMEDY_QUEUED', 'progress_percent': 12, 'notes': 'Comedy render queued.'})
            self._executor.submit(self._run, pid)
            return project

    def _run(self, pid):
        try:
            self.render(pid)
        except Exception as exc:
            logger.exception('Comedy Short %s failed', pid)
            message = str(exc) if isinstance(exc, ComedyRenderError) else 'Render failed. Check trailer access and selected voice configuration, then retry. Cached voice turns are retained.'
            project_repo.update(pid, {'status': 'COMEDY_ERROR', 'notes': message})
        finally:
            with self._lock:
                self._active.discard(pid)

    def render(self, pid):
        project = self.get(pid)
        plan = ComedyPlan.model_validate(project['script_data_json']['comedy_plan'])
        directory = settings.final_videos_dir / f'project_{pid}' / 'comedy'
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'script.json').write_text(plan.model_dump_json(indent=2), encoding='utf-8')
        project_repo.update(pid, {'status': 'COMEDY_RENDERING', 'notes': 'Preparing trailer clips.', 'progress_percent': 15})
        sources = project.get('source_videos_json') or []
        if plan.source_project_id:
            sources = (project_repo.get_by_id(plan.source_project_id) or {}).get('source_videos_json') or []
        if plan.trailer_url and not plan.source_project_id:
            sources = [s for s in sources if s.get('url') == plan.trailer_url]
        sources = [s for s in sources if s.get('local_path') and Path(s['local_path']).is_file()]
        if not sources:
            if not plan.trailer_url:
                raise ValueError('No usable source trailer remains.')
            sources = [trailer_downloader_service.download_trailer(plan.trailer_url, pid, plan.movie_title,
                       'comedy_' + hashlib.sha256(plan.trailer_url.encode()).hexdigest()[:10])]
        project_repo.update(pid, {'source_videos_json': sources})
        engines, files, metadata = {}, [], []
        for name, value in voice_configuration().items():
            setattr(settings, name, value)
        for speaker in plan.speakers:
            engine = CartesiaTTSService() if speaker.provider == 'cartesia' else SarvamTTSService()
            if not engine.api_key:
                raise ValueError(f'{speaker.provider} is not configured.')
            engine.speaker = speaker.voice_id
            engines[speaker.id] = engine
        speakers = {s.id: s for s in plan.speakers}
        for index, turn in enumerate(plan.turns):
            speaker, engine = speakers[turn.speaker], engines[turn.speaker]
            identity = json.dumps([turn.text, speaker.model_dump(), engine.model,
                                  getattr(engine, 'version', ''), hashlib.sha256(engine.api_key.encode()).hexdigest()], sort_keys=True)
            key = hashlib.sha256(identity.encode()).hexdigest()[:20]
            target = directory / f'{turn.speaker}_{key}.wav'
            manifest = target.with_suffix('.json')
            if not target.exists() or not manifest.exists():
                raw = directory / f'raw_{key}.wav'
                result = engine.generate_audio(turn.text, str(raw), speaker=speaker.voice_id, pace=speaker.pace)
                subprocess.run([settings.ffmpeg_binary, '-v', 'error', '-nostdin', '-y', '-i', result['audio_path'],
                                '-ac', '1', '-ar', '24000', '-c:a', 'pcm_s16le', str(target)],
                               check=True, capture_output=True, timeout=60)
                manifest.write_text(json.dumps(result), encoding='utf-8')
            result = json.loads(manifest.read_text(encoding='utf-8'))
            metadata.append({'character': turn.speaker, 'provider': result['provider'], 'speaker': result['speaker']})
            files.append(target)
            project_repo.update(pid, {'progress_percent': 20 + round(35 * (index + 1) / len(plan.turns)),
                'notes': f'Recording {speaker.name}: dialogue {index + 1}/{len(plan.turns)}.'})
        if len({(m['provider'], m['speaker']) for m in metadata}) != 2:
            raise ValueError('The provider resolved both characters to the same voice.')
        audio = directory / 'dual_voice.wav'
        timeline = join_turn_audio(plan.turns, files, audio)
        if not 60 < timeline[-1]['end'] <= 175:
            raise ComedyRenderError(f"Measured audio is {timeline[-1]['end']:.1f}s. Add or shorten dialogue, or adjust speed, to keep it between 60 and 175 seconds.")
        captions = directory / 'captions.ass'
        write_comedy_captions(captions, plan, timeline)
        (directory / 'timeline.json').write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding='utf-8')
        paths = [s['local_path'] for s in sources]
        lengths = {p: composer._probe_video_duration(p) for p in paths}
        scenes = []
        for index, turn in enumerate(timeline):
            remaining = turn['end'] - turn['start']
            src = paths[index % len(paths)]
            available = lengths[src]
            position = turn['source_start'] if turn['source_start'] is not None else max(0, min(available - 5, 5 + index * 8))
            if available <= 0 or position >= available:
                raise ValueError('Dialogue source position is outside the trailer.')
            while remaining > .001:
                take = min(3.5, remaining, available - position)
                if take <= .001:
                    position = 0
                    continue
                scenes.append({'source_video_path': src, 'start_seconds': position, 'duration_seconds': take,
                               'cinematic_zoom': 1.65, 'cinematic_grade': True})
                remaining -= take
                position = (position + take) % available
        project_repo.update(pid, {'voice_audio_path': audio.as_posix(),
            'voice_data_json': {'provider': 'dual', 'duration_seconds': timeline[-1]['end'], 'turns': metadata, 'timing': 'measured per turn'},
            'scenes_json': scenes, 'notes': 'Rendering two voices, speaker labels and Hindi captions.', 'progress_percent': 65})
        result = composer.compose_shorts_video(project_id=pid, source_video_paths=paths,
            voice_audio_path=audio.as_posix(), scenes=scenes, captions_path=captions.as_posix(),
            output_filename='comedy_short.mp4', include_bgm=plan.include_bgm, bgm_volume=.10,
            bgm_ducking=True, bgm_style='suspense', bgm_project=project)
        final_path = result.get('output_video_path')
        if not final_path or not Path(final_path).is_file():
            raise RuntimeError('Composer did not return a finished video.')
        return project_repo.update(pid, {'final_video_path': final_path, 'status': 'COMEDY_READY',
            'progress_percent': 100, 'notes': 'Comedy Short ready. Two distinct voices. Captions use estimated phrase timing within measured dialogue turns.'})


comedy_shorts_service = ComedyShortsService()
