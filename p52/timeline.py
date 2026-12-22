from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re

from .media import iter_raw_video_clips
from .state import hash_obj, load_state, save_state


@dataclass(frozen=True)
class SourceSpan:
    clip: str
    start_s: float
    end_s: float
    source_fps: float = 0.0  # 0 = fall back to timeline fps


@dataclass(frozen=True)
class TimelineClip:
    name: str
    mediaType: int | None
    trackIndex: int
    startFrame: int
    endFrame: int


@dataclass(frozen=True)
class TimelinePlan:
    fps: float
    clips: list[TimelineClip]



def build_plan_from_spans(spans: list[SourceSpan], fps: float) -> TimelinePlan:
    clips: list[TimelineClip] = []
    for span in spans:
        clip_fps = span.source_fps if span.source_fps > 0 else fps
        start_frame = round(span.start_s * clip_fps)
        end_frame = round(span.end_s * clip_fps)
        clips.append(
            TimelineClip(
                name=span.clip,
                mediaType=None,
                trackIndex=1,
                startFrame=start_frame,
                endFrame=end_frame,
            )
        )
    return TimelinePlan(fps=fps, clips=clips)


def emit_to_resolve(
    plan: TimelinePlan,
    client,
    slug: str,
    paths,
    force: bool = False,
    save_project: bool = False,
) -> str:
    state = load_state(paths)
    plan_hash = hash_obj(_plan_payload(plan))
    if (
        not force
        and state.get("build", {}).get("plan_hash") == plan_hash
        and paths.timeline_plan_json.exists()
    ):
        return "Plan unchanged."

    clip_paths = _resolve_clip_paths(paths.raw_dir, [clip.name for clip in plan.clips])
    client.import_media([str(path) for path in clip_paths])

    timeline_name = _next_timeline_name(slug, client.list_timeline_names())
    client.create_timeline(timeline_name)

    payload = {
        "timeline_name": timeline_name,
        "fps": plan.fps,
        "clips": [_clip_payload(clip) for clip in plan.clips],
    }
    client.append_to_timeline(payload["clips"])
    _write_json_atomic(paths.timeline_plan_json, payload)

    state["build"] = {"plan_hash": plan_hash, "timeline_name": timeline_name}
    save_state(paths, state)

    if save_project:
        client.execute_resolve_code("project.SaveProject()")

    return timeline_name



def write_plan(plan: TimelinePlan, path: Path) -> None:
    """Write the clip list without touching Resolve."""
    _write_json_atomic(path, {"fps": plan.fps, "clips": [_clip_payload(clip) for clip in plan.clips]})


def _plan_payload(plan: TimelinePlan) -> dict:
    return {"fps": plan.fps, "clips": [asdict(clip) for clip in plan.clips]}


def _clip_payload(clip: TimelineClip) -> dict:
    payload = {
        "name": clip.name,
        "trackIndex": clip.trackIndex,
        "startFrame": clip.startFrame,
        "endFrame": clip.endFrame,
    }
    if clip.mediaType is not None:
        payload["mediaType"] = clip.mediaType
    return payload


def _resolve_clip_paths(raw_dir: Path, clip_names: list[str]) -> list[Path]:
    available: dict[str, Path] = {}
    for path in iter_raw_video_clips(raw_dir):
        available.setdefault(path.name, path)

    resolved: list[Path] = []
    for clip_name in clip_names:
        if clip_name not in available:
            raise FileNotFoundError(f"Clip not found in episode raw directory: {clip_name}")
        resolved.append(available[clip_name])
    return resolved


def _next_timeline_name(slug: str, existing_names: list[str]) -> str:
    pattern = re.compile(rf"^p52-{re.escape(slug)}-v(?P<version>\d+)$")
    versions = [int(match.group("version")) for name in existing_names if (match := pattern.match(name))]
    next_version = max(versions, default=0) + 1
    return f"p52-{slug}-v{next_version}"


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f"{path.name}.tmp"
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(path)
