from __future__ import annotations

from p52.zoom import (
    ClipZoomInstruction,
    extract_clip_text,
    compute_zoom_plan,
)


# --- extract_clip_text ---

def test_extract_clip_text_filters_by_time_range() -> None:
    words = [
        {"w": "hello", "start": 0.5, "end": 0.8},
        {"w": "world", "start": 1.0, "end": 1.3},
        {"w": "bye", "start": 5.0, "end": 5.2},
    ]
    result = extract_clip_text(words, source_start_s=0.4, source_end_s=2.0)
    assert "hello" in result
    assert "world" in result
    assert "bye" not in result


def test_extract_clip_text_empty_when_no_words_in_range() -> None:
    words = [{"w": "hello", "start": 10.0, "end": 10.5}]
    result = extract_clip_text(words, source_start_s=0.0, source_end_s=5.0)
    assert result == ""


# --- compute_zoom_plan ---

def _make_clips(n: int, duration: int = 50) -> list[dict]:
    clips = []
    record = 86400
    for i in range(n):
        clips.append({
            "name": "clip.mov",
            "record_start": record,
            "record_end": record + duration,
            "source_left_offset": i * duration,
            "duration_frames": duration,
        })
        record += duration
    return clips


def test_compute_zoom_plan_sets_standard_zoom_on_all() -> None:
    clips = _make_clips(4)
    # zoom_skip_every=5 so none of the 4 clips are skipped
    plan = compute_zoom_plan(clips, impact_indices=set(), zoom_standard_start=1.03, zoom_standard_end=1.08,
                              zoom_impact_start=1.08, zoom_impact_end=1.15,
                              zoom_open_start=1.30, zoom_open_frames=20, zoom_skip_every=5)
    assert plan[0].animate is False
    for instr in plan[1:]:
        assert instr.animate is True
        assert instr.start_zoom == 1.03
        assert instr.end_zoom == 1.08


def test_compute_zoom_plan_sets_impact_zoom_on_marked() -> None:
    clips = _make_clips(4)
    plan = compute_zoom_plan(clips, impact_indices={2}, zoom_standard_start=1.03, zoom_standard_end=1.08,
                              zoom_impact_start=1.08, zoom_impact_end=1.15,
                              zoom_open_start=1.30, zoom_open_frames=20, zoom_skip_every=5)
    assert plan[2].animate is True
    assert plan[2].start_zoom == 1.08
    assert plan[2].end_zoom == 1.15
    assert plan[3].start_zoom == 1.03
    assert plan[3].end_zoom == 1.08


def test_compute_zoom_plan_marks_first_clip_as_opening() -> None:
    clips = _make_clips(3)
    plan = compute_zoom_plan(clips, impact_indices=set(), zoom_standard_start=1.03, zoom_standard_end=1.08,
                              zoom_impact_start=1.08, zoom_impact_end=1.15,
                              zoom_open_start=1.30, zoom_open_frames=20, zoom_skip_every=5)
    assert plan[0].is_opening is True
    assert plan[0].animate is False
    assert plan[0].start_zoom == 1.0
    assert plan[0].end_zoom == 1.0
    assert plan[0].open_start_zoom == 1.30
    assert plan[0].open_frames == 20
    assert plan[1].is_opening is False


def test_compute_zoom_plan_preserves_record_positions() -> None:
    clips = _make_clips(3, duration=60)
    plan = compute_zoom_plan(clips, impact_indices=set(), zoom_standard_start=1.03, zoom_standard_end=1.08,
                              zoom_impact_start=1.08, zoom_impact_end=1.15,
                              zoom_open_start=1.30, zoom_open_frames=20, zoom_skip_every=5)
    assert plan[0].record_start == 86400
    assert plan[1].record_start == 86460
    assert plan[2].record_start == 86520


def test_compute_zoom_plan_skips_zoom_on_every_nth_non_impact() -> None:
    # 8 non-impact clips, zoom_skip_every=4
    # opening (i=0) always gets standard; non_impact_count after: 1,2,3,4(skip!),5,6,7
    clips = _make_clips(8)
    plan = compute_zoom_plan(clips, impact_indices=set(), zoom_standard_start=1.03, zoom_standard_end=1.08,
                              zoom_impact_start=1.08, zoom_impact_end=1.15,
                              zoom_open_start=1.30, zoom_open_frames=20, zoom_skip_every=4)
    assert plan[0].animate is False
    assert plan[1].animate is True
    assert plan[2].animate is True
    assert plan[3].animate is True
    assert plan[4].animate is False
    assert plan[4].start_zoom == 1.0
    assert plan[4].end_zoom == 1.0
    assert plan[5].animate is True
    assert plan[6].animate is True
    assert plan[7].animate is True


def test_compute_zoom_plan_opening_always_gets_standard_zoom_even_with_aggressive_skip() -> None:
    # zoom_skip_every=1 would skip every non-impact clip, but opening is protected
    clips = _make_clips(3)
    plan = compute_zoom_plan(clips, impact_indices=set(), zoom_standard_start=1.03, zoom_standard_end=1.08,
                              zoom_impact_start=1.08, zoom_impact_end=1.15,
                              zoom_open_start=1.30, zoom_open_frames=20, zoom_skip_every=1)
    assert plan[0].animate is False
    assert plan[1].animate is False
    assert plan[2].animate is False
