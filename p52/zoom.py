from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class ClipZoomInstruction:
    clip_name: str
    record_start: int
    record_end: int
    start_zoom: float
    end_zoom: float
    animate: bool
    is_opening: bool
    open_start_zoom: float
    open_frames: int


def compute_zoom_plan(
    clips: list[dict],
    impact_indices: set[int],
    zoom_standard_start: float,
    zoom_standard_end: float,
    zoom_impact_start: float,
    zoom_impact_end: float,
    zoom_open_start: float,
    zoom_open_frames: int,
    zoom_skip_every: int = 4,
) -> list[ClipZoomInstruction]:
    """Pure function: produce per-clip zoom instructions from Resolve clip list + impact set.

    Non-impact clips mostly get zoom_standard; every zoom_skip_every-th non-impact clip
    (tracked by a running counter, opening clip excluded from skipping) gets zoom=1.0.
    """
    instructions: list[ClipZoomInstruction] = []
    non_impact_count = 0
    for i, clip in enumerate(clips):
        if i in impact_indices:
            start_zoom = zoom_impact_start
            end_zoom = zoom_impact_end
            animate = True
        elif i == 0:
            # Opening clip uses its existing Fusion ease-out path.
            start_zoom = 1.0
            end_zoom = 1.0
            animate = False
            non_impact_count += 1
        else:
            animate = non_impact_count % zoom_skip_every != 0
            if animate:
                start_zoom = zoom_standard_start
                end_zoom = zoom_standard_end
            else:
                start_zoom = 1.0
                end_zoom = 1.0
            non_impact_count += 1
        instructions.append(ClipZoomInstruction(
            clip_name=clip["name"],
            record_start=clip["record_start"],
            record_end=clip["record_end"],
            start_zoom=start_zoom,
            end_zoom=end_zoom,
            animate=animate,
            is_opening=(i == 0),
            open_start_zoom=zoom_open_start,
            open_frames=zoom_open_frames,
        ))
    return instructions


def extract_clip_text(words: list[dict], source_start_s: float, source_end_s: float) -> str:
    """Extract transcript words that fall within [source_start_s, source_end_s]."""
    in_range = [
        w["w"] for w in words
        if isinstance(w.get("start"), (int, float))
        and source_start_s <= float(w["start"]) <= source_end_s
    ]
    return " ".join(in_range)


def load_clip_transcripts(transcripts_dir: Path, clip_names: list[str]) -> dict[str, dict]:
    """Return {clip_name: transcript_data} for each clip. Missing transcripts return {}."""
    result: dict[str, dict] = {}
    for name in clip_names:
        path = transcripts_dir / f"{name}.json"
        if path.exists():
            try:
                result[name] = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                result[name] = {}
        else:
            result[name] = {}
    return result


def apply_zoom_plan(
    instructions: list[ClipZoomInstruction],
    client,
    timeline_fps: float,
) -> dict:
    """Apply zoom instructions to the current Resolve timeline. Returns summary dict."""
    results: dict = {"applied": 0, "errors": []}
    for instr in instructions:
        if instr.animate:
            err = _apply_clip_push_in(
                instr.record_start,
                instr.record_end,
                instr.start_zoom,
                instr.end_zoom,
                client,
            )
            if err:
                results["errors"].append(err)
            else:
                results["applied"] += 1

        if instr.is_opening:
            err2 = _apply_opening_zoom(
                instr.record_start,
                instr.open_start_zoom,
                instr.open_frames,
                client,
            )
            if err2:
                results["errors"].append(err2)

    return results


def _apply_clip_push_in(
    record_start: int,
    record_end: int,
    start_zoom: float,
    end_zoom: float,
    client,
) -> str | None:
    """Apply a Fusion Transform push-in over the clip duration."""
    duration_frames = max(1, record_end - record_start)
    code = f"""
import json
timeline = project.GetCurrentTimeline()
items = timeline.GetItemListInTrack("video", 1) or []
target = None
for item in items:
    if item.GetStart() == {record_start}:
        target = item
        break
if target is None:
    result = json.dumps({{"error": "clip not found at record_start={record_start}"}})
else:
    if target.GetFusionCompCount() == 0:
        target.AddFusionComp()
    comp = target.GetFusionCompByIndex(1)
    if comp is None:
        result = json.dumps({{"error": "could not get fusion comp"}})
    else:
        transform = comp.FindTool("Transform1")
        if transform is None:
            transform = comp.AddTool("Transform")
        transform.Size[0] = {start_zoom}
        transform.Size[{duration_frames}] = {end_zoom}
        result = json.dumps({{"ok": True, "name": target.GetName()}})
"""
    raw = client.execute_resolve_code(code)
    parsed = _parse_json(raw)
    return parsed.get("error")


def _apply_opening_zoom(record_start: int, start_zoom: float, open_frames: int, client) -> str | None:
    """Add a Fusion Transform with zoom-out keyframes to the opening clip."""
    code = f"""
import json
timeline = project.GetCurrentTimeline()
items = timeline.GetItemListInTrack("video", 1) or []
first = None
for item in items:
    if item.GetStart() == {record_start}:
        first = item
        break
if first is None:
    result = json.dumps({{"error": "opening clip not found"}})
else:
    if first.GetFusionCompCount() == 0:
        first.AddFusionComp()
    comp = first.GetFusionCompByIndex(1)
    if comp is None:
        result = json.dumps({{"error": "could not get fusion comp"}})
    else:
        transform = comp.FindTool("Transform1")
        if transform is None:
            transform = comp.AddTool("Transform")
        transform.Size[0] = {start_zoom}
        transform.Size[{open_frames}] = 1.0
        result = json.dumps({{"ok": True, "clip": first.GetName()}})
"""
    raw = client.execute_resolve_code(code)
    parsed = _parse_json(raw)
    if not isinstance(parsed, dict):
        return f"unexpected response: {raw}"
    return parsed.get("error")


def _parse_json(raw: str) -> dict:
    try:
        return json.loads(raw)
    except Exception:
        return {}
