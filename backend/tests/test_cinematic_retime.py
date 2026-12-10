import pytest
from app.services.cinematic_review_service import retime_narration


def project():
    return {'script_text': 'First beat.\nSecond beat.', 'script_data_json': {
        'cinematic_beats': [{'kind': kind, 'narration': text, 'scene_ids': [0], 'start': i*5, 'end': (i+1)*5}
                            for i, (kind, text) in enumerate([('hook','First beat.'), ('verdict','Second beat.')])]}}


def test_new_audio_retimes_approved_words_scenes_and_frame_boundaries():
    p = project()
    scenes, beats = retime_narration(p, [{'start_seconds': 0, 'duration_seconds': 5}], 7.44)
    assert 0 <= beats[-1]['end'] - 7.44 < 1/30
    assert beats[0]['end'] == beats[1]['start']
    assert [b['narration'] for b in beats] == ['First beat.', 'Second beat.']
    assert sum(s['duration_seconds'] for s in scenes) == pytest.approx(beats[-1]['end'])


def test_changed_script_cannot_reuse_old_captions():
    p = project()
    p['script_text'] = 'Different script'
    with pytest.raises(ValueError, match='script changed'):
        retime_narration(p, [], 7)
