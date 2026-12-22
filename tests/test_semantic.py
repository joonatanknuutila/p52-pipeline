from __future__ import annotations

from p52.semantic import parse_impact_response, build_transcript_prompt


def test_parse_impact_response_extracts_indices() -> None:
    raw = '{"impact_indices": [1, 3, 5]}'
    result = parse_impact_response(raw, total_clips=20)  # 3/20 = 15% < 20% cap
    assert result == {1, 3, 5}


def test_parse_impact_response_handles_malformed_json() -> None:
    result = parse_impact_response("not json at all", total_clips=10)
    assert result == set()


def test_parse_impact_response_clamps_to_valid_range() -> None:
    raw = '{"impact_indices": [0, 5, 99]}'
    result = parse_impact_response(raw, total_clips=10)  # 2/10 = 20%, within cap; 99 out of range
    assert result == {0, 5}


def test_parse_impact_response_enforces_max_20_percent() -> None:
    # 10 clips, response claims 8 impactful → should cap at 2
    raw = '{"impact_indices": [0,1,2,3,4,5,6,7]}'
    result = parse_impact_response(raw, total_clips=10)
    assert len(result) <= 2


def test_build_transcript_prompt_includes_clip_texts() -> None:
    clips = [
        {"index": 0, "text": "Hello world"},
        {"index": 1, "text": "This is huge"},
    ]
    prompt = build_transcript_prompt(clips)
    assert "[0]" in prompt
    assert "Hello world" in prompt
    assert "[1]" in prompt
    assert "This is huge" in prompt
