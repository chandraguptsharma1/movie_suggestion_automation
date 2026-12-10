import pytest
from app.services.trailer_card_guard import TrailerCardGuard, clean_windows, merge_ranges, promo_text

def row(text,box=(100,100,800,200),score=.95):
    x,y,x2,y2=box
    return [[(x,y),(x2,y),(x2,y2),(x,y2)],text,score]

def test_split_and_cropped_promo_words_are_rejected():
    assert promo_text([row('THIS'),row('SUMMER')],960,540)
    assert promo_text([row('SUMMER')],960,540)
    assert promo_text([row('ONLY IN THEATERS')],960,540)

def test_unknown_large_title_rejected_but_small_scene_sign_allowed():
    assert promo_text([row('A NEW WORLD')],960,540)
    assert not promo_text([row('BAKERY',(10,100,80,115))],960,540)

def test_whole_clip_including_end_boundary_checked(monkeypatch):
    guard=TrailerCardGuard()
    monkeypatch.setattr(guard,'inspect',lambda _: {'blocked':[[4.8,7]],'duration':20})
    with pytest.raises(ValueError,match='promo/title card'):
        guard.assert_clean_clip('trailer.mp4',2,3)
    assert guard.assert_clean_clip('trailer.mp4',0,4.7)

def test_nearest_window_never_extends_into_blocked_card(monkeypatch):
    guard=TrailerCardGuard()
    monkeypatch.setattr(guard,'inspect',lambda _: {'blocked':[[4,9]],'duration':15})
    start=guard.nearest_clean_start('trailer.mp4',6,3)
    assert start>=9 and start+3<=15
    assert clean_windows([[4,8],[7,9]],15)==[[0,4],[9,15]]
    assert merge_ranges([[5,8],[1,3],[2,6]])==[[1,8]]

def test_unavailable_inspection_stops_render(monkeypatch):
    guard=TrailerCardGuard()
    monkeypatch.setattr(guard,'inspect',lambda _: (_ for _ in ()).throw(RuntimeError('missing OCR')))
    with pytest.raises(ValueError,match='unchecked footage cannot be rendered'):
        guard.assert_clean_clip('trailer.mp4',0,3)
