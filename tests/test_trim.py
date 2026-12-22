from __future__ import annotations

from pathlib import Path

from p52.episode import EpisodeConfig
from p52.trim import (
    SpeechSpan,
    _apply_pad,
    _invert_silences,
    _merge,
    _silences_to_spans,
    build_speech_spans,
)


def _cfg(**kwargs) -> EpisodeConfig:
    defaults = dict(trim_min_span_s=0.50, trim_pad_pre_s=0.10, trim_pad_post_s=0.10)
    defaults.update(kwargs)
    return EpisodeConfig(**defaults)


# --- _invert_silences ---

def test_invert_basic() -> None:
    result = _invert_silences([(0.0, 1.0), (3.0, 5.0)], duration=6.0)
    assert result == [(1.0, 3.0), (5.0, 6.0)]


def test_invert_leading_speech() -> None:
    result = _invert_silences([(2.0, 4.0)], duration=6.0)
    assert result == [(0.0, 2.0), (4.0, 6.0)]


def test_invert_no_silence() -> None:
    result = _invert_silences([], duration=5.0)
    assert result == [(0.0, 5.0)]


def test_invert_all_silence() -> None:
    result = _invert_silences([(0.0, 5.0)], duration=5.0)
    assert result == []


def test_invert_trailing_open_silence() -> None:
    result = _invert_silences([(3.0, float("inf"))], duration=5.0)
    assert result == [(0.0, 3.0)]


# --- _apply_pad / _merge ---

def test_pad_expands_spans() -> None:
    result = _apply_pad([(1.0, 2.0)], duration=5.0, pad_pre=0.1, pad_post=0.1)
    assert result == [(0.9, 2.1)]


def test_pad_clamps_to_clip_bounds() -> None:
    result = _apply_pad([(0.0, 1.0), (4.5, 5.0)], duration=5.0, pad_pre=0.2, pad_post=0.2)
    assert result[0][0] == 0.0
    assert result[1][1] == 5.0


def test_merge_overlapping() -> None:
    result = _merge([(0.9, 2.1), (1.8, 3.0)])
    assert result == [(0.9, 3.0)]


def test_merge_non_overlapping() -> None:
    result = _merge([(0.0, 1.0), (2.0, 3.0)])
    assert result == [(0.0, 1.0), (2.0, 3.0)]


# --- _silences_to_spans ---

def test_silences_to_spans_basic() -> None:
    spans = _silences_to_spans(
        clip="c.mov", clip_path="raw/c.mov",
        silences=[(0.0, 1.0), (3.0, 10.0)],
        duration=10.0,
        pad_pre=0.1, pad_post=0.1, min_span=0.5,
    )
    # speech region is 1.0-3.0 → padded to 0.9-3.1
    assert len(spans) == 1
    assert spans[0].start_s == 0.9
    assert spans[0].end_s == 3.1


def test_silences_to_spans_drops_short() -> None:
    # speech 1.0-1.2 → padded 0.9-1.3 = 0.4s → dropped (min 0.5)
    spans = _silences_to_spans(
        clip="c.mov", clip_path="raw/c.mov",
        silences=[(0.0, 1.0), (1.2, 5.0)],
        duration=5.0,
        pad_pre=0.1, pad_post=0.1, min_span=0.5,
    )
    assert spans == []


# --- build_speech_spans ---

def test_build_speech_spans_multi_clip() -> None:
    clips = [
        ("a.mov", "raw/a.mov", 5.0, [(0.0, 1.0), (3.0, 5.0)]),
        ("b.mov", "raw/b.mov", 4.0, [(0.0, 1.5), (3.5, 4.0)]),
    ]
    cfg = _cfg(trim_pad_pre_s=0.0, trim_pad_post_s=0.0)
    spans = build_speech_spans(clips, cfg)
    clips_seen = [s.clip for s in spans]
    assert "a.mov" in clips_seen
    assert "b.mov" in clips_seen


def test_build_speech_spans_no_speech() -> None:
    clips = [("a.mov", "raw/a.mov", 5.0, [(0.0, 5.0)])]
    spans = build_speech_spans(clips, _cfg())
    assert spans == []
