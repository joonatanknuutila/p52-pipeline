from __future__ import annotations

import json
from pathlib import Path

from p52.episode import resolve_paths
from p52.state import load_state
from p52.timeline import SourceSpan, build_plan_from_spans, emit_to_resolve


class FakeResolve:
    def __init__(self, timeline_names: list[str] | None = None) -> None:
        self.timeline_names = list(timeline_names or [])
        self.import_calls: list[list[str]] = []
        self.created: list[str] = []
        self.appended: list[list[dict]] = []
        self.saved = False

    def import_media(self, file_paths: list[str]) -> str:
        self.import_calls.append(file_paths)
        return "ok"

    def list_timeline_names(self) -> list[str]:
        return list(self.timeline_names)

    def create_timeline(self, name: str) -> str:
        self.created.append(name)
        self.timeline_names.append(name)
        return name

    def append_to_timeline(self, clips: list[dict]) -> str:
        self.appended.append(clips)
        return "ok"

    def execute_resolve_code(self, code: str) -> str:
        self.saved = "SaveProject" in code
        return "ok"

    def get_current_timeline_info(self) -> dict:
        return {"start_frame": 86400}


def test_build_plan_from_spans_uses_source_fps() -> None:
    spans = [
        SourceSpan(clip="take01.mov", start_s=0.10, end_s=1.10, source_fps=25.0),
        SourceSpan(clip="take01.mov", start_s=2.25, end_s=3.00, source_fps=25.0),
        SourceSpan(clip="take02.mov", start_s=0.00, end_s=0.50, source_fps=25.0),
    ]

    plan = build_plan_from_spans(spans, fps=24.0)

    assert [clip.name for clip in plan.clips] == ["take01.mov", "take01.mov", "take02.mov"]
    assert [clip.startFrame for clip in plan.clips] == [2, 56, 0]
    assert [clip.endFrame for clip in plan.clips] == [28, 75, 12]


def test_build_plan_from_spans_falls_back_to_timeline_fps_when_source_fps_unknown() -> None:
    spans = [SourceSpan(clip="take01.mov", start_s=0.0, end_s=1.0, source_fps=0.0)]
    plan = build_plan_from_spans(spans, fps=25.0)
    assert plan.clips[0].startFrame == 0
    assert plan.clips[0].endFrame == 25


def test_emit_to_resolve_versions_timelines_and_skips_unchanged_plan(tmp_path: Path) -> None:
    repo_root = tmp_path
    paths = resolve_paths("EP99", repo_root)
    (paths.raw_dir / "footage").mkdir(parents=True)
    (paths.raw_dir / "footage" / "take01.mov").write_bytes(b"1")
    (paths.raw_dir / "footage" / "take02.mov").write_bytes(b"2")

    spans = [
        SourceSpan(clip="take01.mov", start_s=0.0, end_s=1.0, source_fps=25.0),
        SourceSpan(clip="take02.mov", start_s=0.0, end_s=2.0, source_fps=25.0),
    ]
    plan = build_plan_from_spans(spans, fps=25.0)
    client = FakeResolve(["p52-EP99-v1", "other"])

    first = emit_to_resolve(plan, client, "EP99", paths)

    assert first == "p52-EP99-v2"
    assert client.created == ["p52-EP99-v2"]
    assert len(client.appended) == 1
    payload = json.loads(paths.timeline_plan_json.read_text(encoding="utf-8"))
    assert payload["timeline_name"] == "p52-EP99-v2"
    assert "recordFrame" not in payload["clips"][0]
    assert load_state(paths)["build"]["timeline_name"] == "p52-EP99-v2"

    second = emit_to_resolve(plan, client, "EP99", paths)
    assert second == "Plan unchanged."
    assert client.created == ["p52-EP99-v2"]


def test_emit_to_resolve_force_creates_new_version_and_can_save(tmp_path: Path) -> None:
    repo_root = tmp_path
    paths = resolve_paths("EP99", repo_root)
    paths.raw_dir.mkdir(parents=True)
    (paths.raw_dir / "take01.mov").write_bytes(b"1")
    spans = [SourceSpan(clip="take01.mov", start_s=0.0, end_s=1.0, source_fps=25.0)]
    plan = build_plan_from_spans(spans, fps=25.0)
    client = FakeResolve(["p52-EP99-v1"])

    emit_to_resolve(plan, client, "EP99", paths)
    emit_to_resolve(plan, client, "EP99", paths, force=True, save_project=True)

    assert client.created == ["p52-EP99-v2", "p52-EP99-v3"]
    assert client.saved is True
