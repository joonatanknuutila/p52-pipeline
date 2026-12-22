from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess

from .transcribe import _run_transcription


@dataclass(frozen=True)
class CaptionResult:
    audio_path: Path
    caption_mp4: Path
    episode_caption_mp4: Path
    apply_result: str


def export_caption_audio(client, output_dir: Path, base_name: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_name(base_name)
    code = f"""
import json
import os
import time

timeline = project.GetCurrentTimeline()
if timeline is None:
    result = json.dumps({{"error": "no active timeline"}})
else:
    target_dir = {json.dumps(str(output_dir))}
    custom_name = {json.dumps(safe_name)}
    os.makedirs(target_dir, exist_ok=True)
    project.SetCurrentTimeline(timeline)
    preset_ok = project.LoadRenderPreset("Audio Only")
    settings_ok = project.SetRenderSettings({{
        "TargetDir": target_dir,
        "CustomName": custom_name,
        "ExportVideo": False,
        "ExportAudio": True,
        "SelectAllFrames": True,
    }})
    job_id = project.AddRenderJob()
    started = project.StartRendering([job_id]) if job_id else False
    deadline = time.time() + 900
    while project.IsRenderingInProgress() and time.time() < deadline:
        time.sleep(1)
    candidates = [
        os.path.join(target_dir, custom_name + ".wav"),
        os.path.join(target_dir, custom_name + ".mov"),
        os.path.join(target_dir, custom_name + ".aiff"),
        os.path.join(target_dir, custom_name + ".m4a"),
        os.path.join(target_dir, custom_name),
    ]
    existing = [path for path in candidates if os.path.exists(path)]
    result = json.dumps({{
        "preset_ok": bool(preset_ok),
        "settings_ok": bool(settings_ok),
        "job_id": job_id,
        "started": bool(started),
        "timed_out": project.IsRenderingInProgress(),
        "output": existing[0] if existing else "",
    }})
"""
    raw = client.execute_resolve_code(code)
    payload = _parse_json(raw)
    if payload.get("error"):
        raise RuntimeError(str(payload["error"]))
    if payload.get("timed_out"):
        raise RuntimeError("Resolve audio render timed out")
    output = payload.get("output")
    if not output:
        raise RuntimeError(f"Resolve audio render did not produce a WAV file: {raw}")
    return Path(output)


def run_caption_engine(
    audio_path: Path,
    caption_engine_dir: Path,
    vertical: bool = True,
    style: str | None = None,
    from_cues: bool = False,
) -> Path:
    if not from_cues:
        write_caption_engine_cues_from_mlx(audio_path, caption_engine_dir)
        from_cues = True

    args = ["node", "caption.js", str(audio_path), "--auto"]
    if vertical:
        args.append("--vertical")
    if style:
        args.extend(["--style", style])
    if from_cues:
        args.append("--from-cues")

    subprocess.run(args, cwd=caption_engine_dir, check=True)

    stem = audio_path.stem
    suffix = "portrait_1080x1920" if vertical else "landscape_1920x1080"
    caption_mp4 = caption_engine_dir / "output" / stem / "captions" / f"{stem}_captions_{suffix}.mp4"
    if not caption_mp4.exists():
        raise FileNotFoundError(f"Caption engine output not found: {caption_mp4}")
    return caption_mp4


def write_caption_engine_cues_from_mlx(audio_path: Path, caption_engine_dir: Path) -> Path:
    raw = _run_transcription(audio_path, "turbo")
    words = _normalize_mlx_words(raw)
    captions = _group_words_for_captions(words)
    cues = {
        "source": audio_path.name,
        "duration": round(words[-1]["end"], 3) if words else 0,
        # P52 EP03/EP04 captions use caption-engine's bold preset:
        # white Inter text with tactical-yellow emphasis.
        "tone": "tech",
        "fonts": {"primary": "Inter", "mono": "Inter"},
        "captions": captions,
        "animations": [],
    }

    output_dir = caption_engine_dir / "output" / audio_path.stem
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "captions").mkdir(exist_ok=True)
    (output_dir / "animations").mkdir(exist_ok=True)
    cues_path = output_dir / f"{audio_path.stem}_cues.json"
    cues_path.write_text(json.dumps(cues, indent=2), encoding="utf-8")
    return cues_path


def copy_caption_to_episode(caption_mp4: Path, episode_root: Path) -> Path:
    target_dir = episode_root / "captions"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / caption_mp4.name
    shutil.copy2(caption_mp4, target)
    return target


def _normalize_mlx_words(raw: dict) -> list[dict]:
    words: list[dict] = []
    for segment in raw.get("segments", []):
        for item in segment.get("words", []) or []:
            token = str(item.get("word") or item.get("w") or "").strip()
            if not token:
                continue
            try:
                start = float(item["start"])
                end = float(item["end"])
            except Exception:
                continue
            if end <= start:
                continue
            # Capture the sentence boundary from the RAW token (allowing trailing
            # quotes/brackets) BEFORE punctuation is stripped below — it is the
            # only reliable end-of-sentence signal downstream.
            ends_sentence = bool(re.search(r"[.!?][\"')\]]*$", token))
            cleaned = re.sub(r"[^a-zA-Z0-9'\\-]", "", token).strip()
            if not cleaned:
                continue
            words.append({
                "word": cleaned,
                "start": start,
                "end": end,
                "confidence": 0.95,
                "ends_sentence": ends_sentence,
            })
    return words


_SENTENCE_STARTERS = {
    "A", "An", "The", "In", "Now", "So", "And", "But", "If", "When", "Where",
    "What", "How", "Why", "This", "That", "These", "Those", "It",
    "He", "She", "We", "They", "Here", "There", "For", "Firstly",
    "Secondly", "Thirdly", "Finally", "AI",
}


def _group_words_for_captions(words: list[dict], max_words: int = 7) -> list[dict]:
    captions: list[dict] = []
    current: list[dict] = []

    def flush(transition: str = "hard_cut") -> None:
        if not current:
            return
        word_strings = [str(word["word"]) for word in current]
        captions.append({
            "words": word_strings,
            "emphasized": _emphasis_flags(word_strings),
            "low_confidence": [False for _ in current],
            "break_before": len(word_strings) // 2 if len(word_strings) > 5 else None,
            "start": round(float(current[0]["start"]), 3),
            "end": round(float(current[-1]["end"]), 3),
            "transition_out": transition,
            "row_count": 2 if len(word_strings) > 6 else 1,
        })

    for word in words:
        if current:
            gap = float(word["start"]) - float(current[-1]["end"])
            if _starts_new_sentence(str(word["word"]), str(current[-1]["word"])):
                flush("hard_cut")
                current = []
            if gap >= 0.45:
                flush("fast_fade")
                current = []
        current.append(word)
        # New sentence = new block: a sentence-ending word always closes the
        # current block, so the next word begins a fresh one. The punctuation is
        # stripped from word["word"], so rely on the ends_sentence flag captured
        # in _normalize_mlx_words rather than re-checking the cleaned token.
        terminal = bool(word.get("ends_sentence"))
        if len(current) >= max_words or terminal:
            flush("hard_cut")
            current = []

    flush("full_fade")
    if captions:
        captions[-1]["transition_out"] = "full_fade"
    return captions


def _starts_new_sentence(word: str, previous_word: str = "") -> bool:
    normalized = re.sub(r"[^A-Za-z].*$", "", word)
    previous = re.sub(r"[^A-Za-z].*$", "", previous_word).lower()
    if normalized == "AI" and previous in {"agentic", "generative"}:
        return False
    return normalized in _SENTENCE_STARTERS


def _emphasis_flags(words: list[str]) -> list[bool]:
    return [
        len(word) >= 7 or word.upper() in {"AI", "MCP", "API"}
        for word in words
    ]


def apply_caption_overlay(client, caption_mp4: Path) -> str:
    client.import_media([str(caption_mp4)])
    info = client.get_current_timeline_info()
    start_frame = 0
    if isinstance(info, dict):
        start_frame = int(info.get("start_frame") or info.get("startFrame") or 0)

    _ensure_video_track(client, 2)
    append_result = client.append_to_timeline([{
        "name": caption_mp4.name,
        "mediaType": 1,
        "trackIndex": 2,
        "recordFrame": start_frame,
    }])
    composite_result = _set_caption_composite_mode(client, caption_mp4.name, track_index=2)
    return f"append={append_result}; composite={composite_result}"


def build_captions_for_timeline(
    paths,
    client,
    repo_root: Path,
    style: str | None = None,
    from_cues: bool = False,
) -> CaptionResult:
    timeline_info = client.get_current_timeline_info()
    timeline_name = "timeline"
    if isinstance(timeline_info, dict):
        timeline_name = str(timeline_info.get("name") or "timeline")

    audio_dir = paths.root / "captions" / "_timeline_audio"
    audio_path = export_caption_audio(client, audio_dir, f"{paths.slug}-{timeline_name}-captions-audio")
    caption_engine_dir = repo_root / "caption-engine"
    caption_mp4 = run_caption_engine(audio_path, caption_engine_dir, vertical=True, style=style, from_cues=from_cues)
    episode_caption_mp4 = copy_caption_to_episode(caption_mp4, paths.root)
    apply_result = apply_caption_overlay(client, episode_caption_mp4)
    return CaptionResult(
        audio_path=audio_path,
        caption_mp4=caption_mp4,
        episode_caption_mp4=episode_caption_mp4,
        apply_result=apply_result,
    )


def _ensure_video_track(client, track_index: int) -> None:
    code = f"""
import json
timeline = project.GetCurrentTimeline()
if timeline is None:
    result = json.dumps({{"error": "no active timeline"}})
else:
    while timeline.GetTrackCount("video") < {track_index}:
        timeline.AddTrack("video")
    result = json.dumps({{"video_tracks": timeline.GetTrackCount("video")}})
"""
    payload = _parse_json(client.execute_resolve_code(code))
    if payload.get("error"):
        raise RuntimeError(str(payload["error"]))


def _set_caption_composite_mode(client, clip_name: str, track_index: int) -> str:
    code = f"""
import json
timeline = project.GetCurrentTimeline()
items = timeline.GetItemListInTrack("video", {track_index}) or []
target = None
for item in items:
    if item.GetName() == {json.dumps(clip_name)}:
        target = item
        break
if target is None:
    result = json.dumps({{"error": "caption clip not found on V{track_index}"}})
else:
    # Resolve exposes composite mode as an integer. Mode 1 is accepted by Resolve
    # and works as a black-background caption overlay mode in this workflow.
    ok = target.SetProperty("CompositeMode", 1)
    result = json.dumps({{"ok": bool(ok), "mode": 1, "clip": target.GetName()}})
"""
    return client.execute_resolve_code(code)


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return cleaned or "p52-captions-audio"


def _parse_json(raw: str) -> dict:
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}
