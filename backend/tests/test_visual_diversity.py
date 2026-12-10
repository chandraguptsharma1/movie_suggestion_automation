import pytest
from app.services.visual_diversity import validate_unique_visuals

def test_identical_image_with_different_filename_is_rejected(tmp_path):
    a=tmp_path/'one.png';b=tmp_path/'copy.png';a.write_bytes(b'same');b.write_bytes(b'same')
    with pytest.raises(ValueError,match='Repeated image'):
        validate_unique_visuals([{'kind':'art','asset':a},{'kind':'comic','asset':b}])

def test_overlapping_footage_is_rejected():
    with pytest.raises(ValueError,match='overlapping'):
        validate_unique_visuals([{'kind':'video','source_path':'movie.mp4','source_start':10,'source_duration':3},
                                {'kind':'video','source_path':'movie.mp4','source_start':12,'source_duration':2}])

def test_distinct_footage_is_accepted():
    assert validate_unique_visuals([{'kind':'video','source_path':'movie.mp4','source_start':10,'source_duration':3},
                                   {'kind':'video','source_path':'movie.mp4','source_start':14,'source_duration':2}])
