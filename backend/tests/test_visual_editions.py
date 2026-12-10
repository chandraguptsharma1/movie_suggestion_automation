import base64
import io
from unittest.mock import Mock

import pytest
from PIL import Image

from app.config import provider_api_keys
from app.services.openrouter_service import OpenRouterService
from app.services.visual_edition_service import validate_storyboard
from app.services.gemini_key_service import GeminiAccessError, GeminiKeyService


def events():
    return [{'id': f'e{i}', 'source_index': i % 2} for i in range(6)]


def story():
    beats = [{'kind': 'trailer', 'event_id': f'e{i}'} for i in range(6)]
    beats.insert(2, {'kind': 'artwork', 'prompt': 'An original cosmic family tree with fire and water symbolism.'})
    beats.insert(5, {'kind': 'artwork', 'prompt': 'An imaginative visual metaphor for ancient guardians and their powers.'})
    return {'beats': beats}


def test_storyboard_combines_trailers_and_two_concepts():
    assert len(validate_storyboard(story(), 8, events(), 2)) == 8


def test_chapter_markers_follow_illustrated_theory_beat():
    from app.services.visual_edition_service import chapter_markers
    beats = [{'kind': 'artwork' if i == 5 else 'trailer'} for i in range(8)]
    assert chapter_markers(len(beats), beats) == {
        0: 'THE HOOK', 2: 'THE CLUE', 5: 'THE THEORY', 6: 'THE COUNTERPOINT', 7: 'YOUR CALL'}


@pytest.mark.parametrize('failure', ['duplicate', 'missing', 'kind', 'short', 'artwork_count', 'single_trailer'])
def test_storyboard_rejects_invalid_or_misleading_edits(failure):
    data, available, count = story(), events(), 2
    if failure == 'duplicate': data['beats'][1]['event_id'] = 'e0'
    if failure == 'missing': data['beats'][0]['event_id'] = 'invented'
    if failure == 'kind': data['beats'][0]['kind'] = 'unknown'
    if failure == 'short': data['beats'].pop()
    if failure == 'artwork_count': count = 0
    if failure == 'single_trailer':
        available = [{'id': f'e{i}', 'source_index': 0} for i in range(6)] + [{'id': 'other', 'source_index': 1}]
    with pytest.raises(ValueError):
        validate_storyboard(data, 8, available, count)


def test_openrouter_alias_and_multiple_keys_reload(tmp_path, monkeypatch):
    path = tmp_path / '.env'
    path.write_text('OpenRouter=first,second\nOPENROUTER_API_KEY_3=third\n', encoding='utf-8')
    monkeypatch.setattr('app.config.ENV_PATH', path)
    assert provider_api_keys('openrouter') == ['first', 'second', 'third']
    path.write_text('OPENROUTER_API_KEYS=replacement\n', encoding='utf-8')
    assert provider_api_keys('openrouter') == ['replacement']


def test_unavailable_artwork_replaces_only_the_missing_beat(monkeypatch):
    from app.services.visual_edition_service import VisualEditionService, openrouter_service
    catalog = [
        {'id': name, 'source_index': 0, 'description': name, 'relevance': name}
        for name in ('opening', 'spare', 'closing')
    ]
    storyboard = {'excerpts': ['hook', 'hypothesis', 'closing'], 'beats': [
        {'kind': 'trailer', 'event_id': 'opening'}, {'kind': 'artwork', 'prompt': 'original prompt'},
        {'kind': 'trailer', 'event_id': 'closing'}]}
    monkeypatch.setattr(openrouter_service, 'json', lambda prompt: {'event_id': 'spare'})
    replacement = VisualEditionService().repair_storyboard(storyboard, catalog, keep_artwork=False)
    assert [beat['event_id'] for beat in replacement['beats']] == ['opening', 'spare', 'closing']
    assert storyboard['beats'][1]['kind'] == 'artwork'


def test_openrouter_image_rejects_empty_output(tmp_path, monkeypatch):
    service = OpenRouterService()
    monkeypatch.setattr(service, 'request', lambda *a: {'data': []})
    with pytest.raises(ValueError, match='no inline image'):
        service.image('concept', tmp_path / 'art.png')


def test_openrouter_image_saves_valid_raster(tmp_path, monkeypatch):
    data = io.BytesIO()
    Image.new('RGB', (256, 512), 'indigo').save(data, format='PNG')
    service = OpenRouterService()
    monkeypatch.setattr(service, 'request', lambda *a: {'data': [{'b64_json': base64.b64encode(data.getvalue()).decode()}]})
    target = tmp_path / 'art.png'
    service.image('concept', target)
    with Image.open(target) as result:
        assert result.size == (256, 512)


def test_openrouter_does_not_expose_provider_credentials(monkeypatch):
    service = OpenRouterService()
    service.keys = GeminiKeyService(lambda: {'keys': ['secret-one', 'secret-two']}, provider='OpenRouter')
    response = Mock(ok=False, status_code=401)
    response.json.return_value = {'error': 'secret-one'}
    post = Mock(return_value=response)
    monkeypatch.setattr('app.services.openrouter_service.requests.post', post)
    with pytest.raises(GeminiAccessError) as error:
        service.request('chat/completions', {'model': 'free-model'})
    assert post.call_count == 2
    assert 'secret-one' not in str(error.value)
    assert error.value.provider == 'OpenRouter'


def test_openrouter_handles_invalid_json_without_raw_output(monkeypatch):
    service = OpenRouterService()
    monkeypatch.setattr(service, 'request', lambda *a: {'choices': [{'message': {'content': 'not-json-private-response'}}]})
    with pytest.raises(ValueError, match='incomplete visual-planning JSON') as error:
        service.json('plan')
    assert 'private-response' not in str(error.value)


def test_openrouter_reads_json_with_model_preamble(monkeypatch):
    service = OpenRouterService()
    monkeypatch.setattr(service, 'request', lambda *a: {'choices': [{'message': {'content': 'Here is the plan:\n```json\n{"beats": []}\n```'}}]})
    assert service.json('plan') == {'beats': []}


def test_artwork_must_be_between_real_trailer_beats():
    data = story()
    data['beats'][0], data['beats'][2] = data['beats'][2], data['beats'][0]
    with pytest.raises(ValueError, match='Opening and ending'):
        validate_storyboard(data, 8, events(), 2)


def test_artwork_clip_has_real_motion(tmp_path, monkeypatch):
    import subprocess
    from PIL import ImageDraw, ImageChops, ImageStat
    from app.config import settings
    from app.services.visual_edition_service import VisualEditionService
    monkeypatch.setattr(settings, 'shorts_width', 180)
    monkeypatch.setattr(settings, 'shorts_height', 320)
    image = Image.new('RGB', (360, 640), 'white')
    draw = ImageDraw.Draw(image)
    for row in range(0, 640, 40):
        for col in range(0, 360, 40):
            draw.rectangle((col, row, col+22, row+22), fill=(col % 256, row % 256, (row+col) % 256))
    source, output = tmp_path / 'concept.png', tmp_path / 'motion.mp4'
    image.save(source)
    VisualEditionService().art_clip(source, output, 2)
    frames = []
    for index, second in enumerate((.1, 1.8)):
        frame = tmp_path / f'frame_{index}.png'
        subprocess.run([settings.ffmpeg_binary, '-v', 'error', '-y', '-ss', str(second), '-i', str(output),
            '-frames:v', '1', str(frame)], check=True, capture_output=True, timeout=20)
        with Image.open(frame) as decoded:
            frames.append(decoded.convert('RGB').resize((64, 64)))
    assert sum(ImageStat.Stat(ImageChops.difference(*frames)).mean)/3 > 8
    assert not list(tmp_path.glob('*.rendering.mp4'))


def test_chapter_layout_strips_letterbox_even_with_dark_side_edges(monkeypatch):
    from app.services.video_composer_service import VideoComposerService
    composer = VideoComposerService()
    monkeypatch.setattr(composer, '_probe_video_dimensions', lambda *_: (1920, 1080))
    monkeypatch.setattr(composer, '_run_cropdetect', lambda *_, **__: (1672, 804, 130, 138))
    filt, details = composer._chapter_layout('trailer.mp4', 34.0, 4.4, True)
    assert details['letterbox_crop'] == (1920, 804, 0, 138)
    assert 'crop=1920:804:0:138' in filt


def test_detect_crop_area_skips_blind_fallback_for_native_ultrawide(tmp_path, monkeypatch):
    from app.services.video_composer_service import VideoComposerService
    dummy = tmp_path / 'ultrawide.mp4'
    dummy.write_bytes(b'0')
    composer = VideoComposerService()
    monkeypatch.setattr(composer, '_probe_video_dimensions', lambda *_: (2560, 1072))
    monkeypatch.setattr(composer, '_run_cropdetect', lambda *_, **__: (2560, 1072, 0, 0))
    crop = composer.detect_crop_area(str(dummy))
    assert crop['crop_applied'] is False
    assert crop['crop_w'] == 2560 and crop['crop_h'] == 1072


def test_storyboard_supports_comic_art_and_fallback_uses_comics(monkeypatch):
    from app.services.visual_edition_service import VisualEditionService, validate_storyboard
    comics = [{'id': 'c0', 'description': 'Doctor Doom and Kang comic standoff'}]
    beats = [{'kind': 'trailer', 'event_id': 'e0'}, {'kind': 'comic_art', 'asset_id': 'c0'}, {'kind': 'trailer', 'event_id': 'e1'}]
    assert len(validate_storyboard({'beats': beats}, 3, events(), 1, adaptive=True, comic_assets=comics)) == 3
    story_art = {'excerpts': ['a', 'b', 'c'], 'beats': [
        {'kind': 'trailer', 'event_id': 'e0'}, {'kind': 'artwork', 'prompt': 'Original concept prompt ' * 3}, {'kind': 'trailer', 'event_id': 'e1'}]}
    repaired = VisualEditionService().repair_storyboard(story_art, events(), keep_artwork=False, comic_assets=comics)
    assert repaired['beats'][1] == {'kind': 'comic_art', 'asset_id': 'c0', 'reason': 'Doctor Doom and Kang comic standoff'}


def test_tavily_search_images_filters_social_crawler_urls(monkeypatch):
    from app.services.tavily_service import TavilyService
    svc = TavilyService()
    monkeypatch.setattr(svc.keys, 'configured', lambda: True)
    monkeypatch.setattr(svc.keys, 'run', lambda fn, scope=None: {
        'images': [
            {'url': 'https://lookaside.fbsbx.com/lookaside/crawler/media/?media_id=1', 'title': 'Blocked'},
            {'url': 'https://bleedingcool.com/wp-content/uploads/2020/03/doctordoom6_1-1200x900.jpeg', 'title': 'Comic Panel', 'description': 'Doom vs Kang'},
        ]
    })
    res = svc.search_images('Doctor Doom Kang comic')
    assert len(res) == 1
    assert res[0]['url'].startswith('https://bleedingcool.com/')


def test_landscape_comic_art_clip_preserves_full_width_with_motion(tmp_path, monkeypatch):
    import subprocess
    from PIL import ImageDraw, ImageChops, ImageStat
    from app.config import settings
    from app.services.visual_edition_service import VisualEditionService
    monkeypatch.setattr(settings, 'shorts_width', 180)
    monkeypatch.setattr(settings, 'shorts_height', 320)
    image = Image.new('RGB', (400, 300), 'navy')
    draw = ImageDraw.Draw(image)
    for x in range(0, 400, 40):
        for y in range(0, 300, 40):
            draw.rectangle((x, y, x + 22, y + 22), fill=((x * 3) % 256, (y * 5) % 256, 200))
    source, output = tmp_path / 'panel.png', tmp_path / 'panel.mp4'
    image.save(source)
    VisualEditionService().art_clip(source, output, 2)
    frames = []
    for index, second in enumerate((.1, 1.8)):
        frame = tmp_path / f'pframe_{index}.png'
        subprocess.run([settings.ffmpeg_binary, '-v', 'error', '-y', '-ss', str(second), '-i', str(output),
            '-frames:v', '1', str(frame)], check=True, capture_output=True, timeout=20)
        with Image.open(frame) as decoded:
            frames.append(decoded.convert('RGB').resize((64, 64)))
    assert sum(ImageStat.Stat(ImageChops.difference(*frames)).mean) / 3 > 5
    assert 'scale=1080:1920:force_original_aspect_ratio=increase' in filt


def test_chapter_layout_falls_back_to_video_cropdetect_when_shot_detection_misses(monkeypatch):
    from app.services.video_composer_service import VideoComposerService
    composer = VideoComposerService()
    monkeypatch.setattr(composer, '_probe_video_dimensions', lambda *_: (1920, 1080))
    monkeypatch.setattr(composer, '_run_cropdetect', lambda *_, **__: None)
    monkeypatch.setattr(composer, 'detect_crop_area', lambda *_: {
        'crop_applied': True, 'crop_method': 'cropdetect', 'crop_w': 1920, 'crop_h': 804, 'crop_x': 0, 'crop_y': 138})
    filt, details = composer._chapter_layout('trailer.mp4', 10.0, 4.0, True)
    assert details['letterbox_crop'] == (1920, 804, 0, 138)
    assert 'crop=1920:804:0:138' in filt


def test_detect_crop_area_skips_blind_fallback_for_native_ultrawide(tmp_path, monkeypatch):
    from app.services.video_composer_service import VideoComposerService
    dummy = tmp_path / 'ultrawide.mp4'
    dummy.write_bytes(b'0')
    composer = VideoComposerService()
    monkeypatch.setattr(composer, '_probe_video_dimensions', lambda *_: (2560, 1072))
    monkeypatch.setattr(composer, '_run_cropdetect', lambda *_, **__: (2560, 1072, 0, 0))
    crop = composer.detect_crop_area(str(dummy))
    assert crop['crop_applied'] is False
    assert crop['crop_w'] == 2560 and crop['crop_h'] == 1072


def test_storyboard_supports_comic_art_and_fallback_uses_comics(monkeypatch):
    from app.services.visual_edition_service import VisualEditionService, validate_storyboard
    comics = [{'id': 'c0', 'description': 'Doctor Doom and Kang comic standoff'}]
    beats = [{'kind': 'trailer', 'event_id': 'e0'}, {'kind': 'comic_art', 'asset_id': 'c0'}, {'kind': 'trailer', 'event_id': 'e1'}]
    assert len(validate_storyboard({'beats': beats}, 3, events(), 1, adaptive=True, comic_assets=comics)) == 3
    story_art = {'excerpts': ['a', 'b', 'c'], 'beats': [
        {'kind': 'trailer', 'event_id': 'e0'}, {'kind': 'artwork', 'prompt': 'Original concept prompt ' * 3}, {'kind': 'trailer', 'event_id': 'e1'}]}
    repaired = VisualEditionService().repair_storyboard(story_art, events(), keep_artwork=False, comic_assets=comics)
    assert repaired['beats'][1] == {'kind': 'comic_art', 'asset_id': 'c0', 'reason': 'Doctor Doom and Kang comic standoff'}


def test_tavily_search_images_filters_social_crawler_urls(monkeypatch):
    from app.services.tavily_service import TavilyService
    svc = TavilyService()
    monkeypatch.setattr(svc.keys, 'configured', lambda: True)
    monkeypatch.setattr(svc.keys, 'run', lambda fn, scope=None: {
        'images': [
            {'url': 'https://lookaside.fbsbx.com/lookaside/crawler/media/?media_id=1', 'title': 'Blocked'},
            {'url': 'https://bleedingcool.com/wp-content/uploads/2020/03/doctordoom6_1-1200x900.jpeg', 'title': 'Comic Panel', 'description': 'Doom vs Kang'},
        ]
    })
    res = svc.search_images('Doctor Doom Kang comic')
    assert len(res) == 1
    assert res[0]['url'].startswith('https://bleedingcool.com/')


def test_landscape_comic_art_clip_preserves_full_width_with_motion(tmp_path, monkeypatch):
    import subprocess
    from PIL import ImageDraw, ImageChops, ImageStat
    from app.config import settings
    from app.services.visual_edition_service import VisualEditionService
    monkeypatch.setattr(settings, 'shorts_width', 180)
    monkeypatch.setattr(settings, 'shorts_height', 320)
    image = Image.new('RGB', (400, 300), 'navy')
    draw = ImageDraw.Draw(image)
    for x in range(0, 400, 40):
        for y in range(0, 300, 40):
            draw.rectangle((x, y, x + 22, y + 22), fill=((x * 3) % 256, (y * 5) % 256, 200))
    source, output = tmp_path / 'panel.png', tmp_path / 'panel.mp4'
    image.save(source)
    VisualEditionService().art_clip(source, output, 2)
    frames = []
    for index, second in enumerate((.1, 1.8)):
        frame = tmp_path / f'pframe_{index}.png'
        subprocess.run([settings.ffmpeg_binary, '-v', 'error', '-y', '-ss', str(second), '-i', str(output),
            '-frames:v', '1', str(frame)], check=True, capture_output=True, timeout=20)
        with Image.open(frame) as decoded:
            frames.append(decoded.convert('RGB').resize((64, 64)))
    assert sum(ImageStat.Stat(ImageChops.difference(*frames)).mean) / 3 > 5
