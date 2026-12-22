from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from .media import iter_raw_video_clips


@dataclass(frozen=True)
class QAReport:
    lines: list[str]
    warnings: list[str]

    def format(self) -> str:
        output = ["QA report:"]
        output.extend(f"  {line}" for line in self.lines)
        if self.warnings:
            output.append("  Warnings:")
            output.extend(f"    - {warning}" for warning in self.warnings)
        return "\n".join(output)


def build_qa_report(paths) -> QAReport:
    raw_clips = iter_raw_video_clips(paths.raw_dir)
    span_payload = _read_json(paths.speech_spans_json)
    plan_payload = _read_json(paths.timeline_plan_json)

    spans = span_payload.get("spans", []) if isinstance(span_payload, dict) else []
    plan_clips = plan_payload.get("clips", []) if isinstance(plan_payload, dict) else []
    fps = float(plan_payload.get("fps") or 0.0) if isinstance(plan_payload, dict) else 0.0

    source_counts = Counter(str(span.get("clip", "")) for span in spans)
    source_counts.pop("", None)
    raw_names = {path.name for path in raw_clips}
    stale_span_sources = sorted(name for name in source_counts if name not in raw_names)
    stale_plan_sources = sorted({
        str(clip.get("name", ""))
        for clip in plan_clips
        if str(clip.get("name", "")) and str(clip.get("name", "")) not in raw_names
    })
    duplicate_stems = _duplicate_stems(raw_clips)
    duration_s = _timeline_duration_s(plan_clips, fps)
    short_spans = [
        span for span in spans
        if _span_duration(span) < 0.75
    ]

    lines = [
        f"raw source clips: {len(raw_clips)}",
        f"speech spans: {len(spans)}",
        f"timeline clips: {len(plan_clips)}",
        f"estimated timeline duration: {_fmt_duration(duration_s)}",
    ]
    if source_counts:
        busiest = ", ".join(
            f"{name}={count}"
            for name, count in source_counts.most_common(5)
        )
        lines.append(f"top sources by span count: {busiest}")

    warnings: list[str] = []
    if not raw_clips:
        warnings.append("no raw source clips found after filtering")
    if not spans:
        warnings.append("no speech spans found; trim-silence may have removed everything")
    if len(plan_clips) != len(spans):
        warnings.append(f"timeline clip count ({len(plan_clips)}) does not match speech span count ({len(spans)})")
    if stale_span_sources:
        warnings.append("speech spans reference non-raw or filtered clips: " + ", ".join(stale_span_sources[:8]))
    if stale_plan_sources:
        warnings.append("timeline plan references non-raw or filtered clips: " + ", ".join(stale_plan_sources[:8]))
    if duplicate_stems:
        warnings.append("possible duplicate/proxy source stems: " + ", ".join(duplicate_stems[:8]))
    if len(short_spans) > max(3, len(spans) * 0.10):
        warnings.append(f"{len(short_spans)} spans are shorter than 0.75s; review trim threshold/padding")

    return QAReport(lines=lines, warnings=warnings)


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _timeline_duration_s(clips: list[dict], fps: float) -> float:
    if fps <= 0:
        return 0.0
    total_frames = 0
    for clip in clips:
        try:
            total_frames += max(0, int(clip["endFrame"]) - int(clip["startFrame"]))
        except Exception:
            continue
    return total_frames / fps


def _span_duration(span: dict) -> float:
    try:
        return float(span["end_s"]) - float(span["start_s"])
    except Exception:
        return 0.0


def _duplicate_stems(paths: list[Path]) -> list[str]:
    counts: Counter[str] = Counter(_normalized_stem(path.name) for path in paths)
    return sorted(stem for stem, count in counts.items() if count > 1)


def _normalized_stem(name: str) -> str:
    stem = Path(name).stem.lower()
    for suffix in ("_proxy", "-proxy", "_optimized", "-optimized"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
    return stem


def _fmt_duration(seconds: float) -> str:
    if seconds <= 0:
        return "0:00"
    minutes = int(seconds // 60)
    secs = int(round(seconds % 60))
    if secs == 60:
        minutes += 1
        secs = 0
    return f"{minutes}:{secs:02d}"
