from __future__ import annotations

import json
from pathlib import Path

from p52.episode import resolve_paths
from p52.qa import build_qa_report


def test_build_qa_report_summarizes_trim_artifacts(tmp_path: Path) -> None:
    paths = resolve_paths("EP99", tmp_path)
    paths.raw_dir.mkdir(parents=True)
    (paths.raw_dir / "take01.mov").write_bytes(b"1")
    (paths.raw_dir / "take01.gemini.mp4").write_bytes(b"derived")

    paths.speech_spans_json.write_text(json.dumps({
        "spans": [
            {"clip": "take01.mov", "start_s": 0.0, "end_s": 1.0},
            {"clip": "take01.mov", "start_s": 2.0, "end_s": 4.0},
        ]
    }), encoding="utf-8")
    paths.timeline_plan_json.write_text(json.dumps({
        "fps": 25.0,
        "clips": [
            {"name": "take01.mov", "startFrame": 0, "endFrame": 25},
            {"name": "take01.mov", "startFrame": 50, "endFrame": 100},
        ],
    }), encoding="utf-8")

    report = build_qa_report(paths)
    text = report.format()

    assert "raw source clips: 1" in text
    assert "speech spans: 2" in text
    assert "timeline clips: 2" in text
    assert "estimated timeline duration: 0:03" in text
    assert report.warnings == []


def test_build_qa_report_warns_on_mismatch(tmp_path: Path) -> None:
    paths = resolve_paths("EP99", tmp_path)
    paths.root.mkdir(parents=True)
    paths.speech_spans_json.write_text(json.dumps({"spans": []}), encoding="utf-8")
    paths.timeline_plan_json.write_text(json.dumps({"fps": 25.0, "clips": [{"startFrame": 0, "endFrame": 25}]}), encoding="utf-8")

    report = build_qa_report(paths)

    assert any("no raw source clips" in warning for warning in report.warnings)
    assert any("timeline clip count" in warning for warning in report.warnings)


def test_build_qa_report_warns_when_artifacts_reference_filtered_sources(tmp_path: Path) -> None:
    paths = resolve_paths("EP99", tmp_path)
    paths.raw_dir.mkdir(parents=True)
    (paths.raw_dir / "take01.mov").write_bytes(b"1")
    (paths.raw_dir / "take01.gemini.mp4").write_bytes(b"derived")
    paths.speech_spans_json.write_text(json.dumps({
        "spans": [{"clip": "take01.gemini.mp4", "start_s": 0.0, "end_s": 1.0}]
    }), encoding="utf-8")
    paths.timeline_plan_json.write_text(json.dumps({
        "fps": 25.0,
        "clips": [{"name": "take01.gemini.mp4", "startFrame": 0, "endFrame": 25}],
    }), encoding="utf-8")

    report = build_qa_report(paths)

    assert any("speech spans reference non-raw" in warning for warning in report.warnings)
    assert any("timeline plan references non-raw" in warning for warning in report.warnings)
