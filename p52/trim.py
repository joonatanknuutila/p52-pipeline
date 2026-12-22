from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re
import subprocess
from pathlib import Path

from .episode import EpisodeConfig, EpisodePaths
from .media import iter_raw_video_clips
from .state import hash_file, hash_obj, load_state, save_state
from .timeline import SourceSpan

_SILENCE_START_RE = re.compile(r"silence_start:\s*([\d.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([\d.]+)")
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):([\d.]+)")


@dataclass(frozen=True)
class SpeechSpan:
    clip: str
    clip_path: str
    start_s: float
    end_s: float
    source_fps: float = 0.0


def trim_episode(paths: EpisodePaths, cfg: EpisodeConfig, force: bool = False) -> list[SourceSpan]:
    state = load_state(paths)
    input_hash = _trim_input_hash(paths, cfg)
    if (
        not force
        and state.get("trim", {}).get("input_hash") == input_hash
        and paths.speech_spans_json.exists()
    ):
        return load_speech_spans(paths.speech_spans_json)

    clips = _iter_video_clips(paths.raw_dir)
    repo_root = paths.root.parents[1]
    spans: list[SpeechSpan] = []
    for clip_path in clips:
        duration = _probe_duration(clip_path)
        source_fps = _probe_fps(clip_path)
        silences = _detect_silences(clip_path, cfg.trim_silence_threshold_db, cfg.trim_min_silence_s)
        clip_spans = _silences_to_spans(
            clip=clip_path.name,
            clip_path=clip_path.relative_to(repo_root).as_posix(),
            silences=silences,
            duration=duration,
            source_fps=source_fps,
            pad_pre=cfg.trim_pad_pre_s,
            pad_post=cfg.trim_pad_post_s,
            min_span=cfg.trim_min_span_s,
        )
        spans.extend(clip_spans)

    payload = {
        "input_hash": input_hash,
        "config": {
            "threshold_db": cfg.trim_silence_threshold_db,
            "min_silence_s": cfg.trim_min_silence_s,
            "min_span_s": cfg.trim_min_span_s,
            "pad_pre_s": cfg.trim_pad_pre_s,
            "pad_post_s": cfg.trim_pad_post_s,
        },
        "spans": [asdict(span) for span in spans],
    }
    _write_json_atomic(paths.speech_spans_json, payload)
    state["trim"] = {"input_hash": input_hash, "span_count": len(spans)}
    save_state(paths, state)
    return [SourceSpan(clip=span.clip, start_s=span.start_s, end_s=span.end_s, source_fps=span.source_fps) for span in spans]


def load_speech_spans(path: Path) -> list[SourceSpan]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [
        SourceSpan(
            clip=str(item["clip"]),
            start_s=float(item["start_s"]),
            end_s=float(item["end_s"]),
            source_fps=float(item.get("source_fps", 0.0)),
        )
        for item in payload.get("spans", [])
    ]


def build_speech_spans(clips: list[tuple[str, str, float, list[tuple[float, float]]]], cfg: EpisodeConfig) -> list[SpeechSpan]:
    """Pure function for testing: accepts pre-computed silence intervals.
    clips: list of (clip_name, clip_path, duration_s, silences)
    silences: list of (silence_start_s, silence_end_s)
    """
    spans: list[SpeechSpan] = []
    for clip_name, clip_path, duration, silences in clips:
        spans.extend(
            _silences_to_spans(clip_name, clip_path, silences, duration,
                               cfg.trim_pad_pre_s, cfg.trim_pad_post_s, cfg.trim_min_span_s)
        )
    return spans





def _iter_video_clips(raw_dir: Path) -> list[Path]:
    return iter_raw_video_clips(raw_dir)


def _probe_duration(clip_path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(clip_path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def _probe_fps(clip_path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=r_frame_rate",
         "-of", "default=nw=1:nk=1", str(clip_path)],
        capture_output=True, text=True, check=True,
    )
    raw = result.stdout.strip()
    if "/" in raw:
        num, den = raw.split("/")
        return float(num) / float(den)
    return float(raw)


def _detect_silences(clip_path: Path, threshold_db: float, min_silence_s: float) -> list[tuple[float, float]]:
    result = subprocess.run(
        ["ffmpeg", "-nostats", "-hide_banner", "-i", str(clip_path),
         "-vn", "-af", f"silencedetect=noise={threshold_db}dB:d={min_silence_s}",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    output = result.stderr

    starts: list[float] = [float(m.group(1)) for m in _SILENCE_START_RE.finditer(output)]
    ends: list[float] = [float(m.group(1)) for m in _SILENCE_END_RE.finditer(output)]

    # pair starts with ends; trailing open silence extends to infinity (handled by caller via clip duration)
    silences: list[tuple[float, float]] = []
    for i, start in enumerate(starts):
        end = ends[i] if i < len(ends) else float("inf")
        silences.append((start, end))
    return silences


def _silences_to_spans(
    clip: str,
    clip_path: str,
    silences: list[tuple[float, float]],
    duration: float,
    pad_pre: float,
    pad_post: float,
    min_span: float,
    source_fps: float = 0.0,
) -> list[SpeechSpan]:
    speech = _invert_silences(silences, duration)
    padded = _apply_pad(speech, duration, pad_pre, pad_post)
    merged = _merge(padded)
    return [
        SpeechSpan(clip=clip, clip_path=clip_path,
                   start_s=_r(s), end_s=_r(e), source_fps=source_fps)
        for s, e in merged
        if (e - s) >= min_span
    ]


def _invert_silences(silences: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    speech: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in sorted(silences):
        s_end = min(s_end, duration)
        if s_start > cursor:
            speech.append((cursor, s_start))
        cursor = max(cursor, s_end)
    if cursor < duration:
        speech.append((cursor, duration))
    return speech


def _apply_pad(speech: list[tuple[float, float]], duration: float, pad_pre: float, pad_post: float) -> list[tuple[float, float]]:
    return [(max(0.0, s - pad_pre), min(duration, e + pad_post)) for s, e in speech]


def _merge(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not spans:
        return []
    ordered = sorted(spans)
    merged = [ordered[0]]
    for s, e in ordered[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _trim_input_hash(paths: EpisodePaths, cfg: EpisodeConfig) -> str:
    clip_hashes = {
        p.name: hash_file(p)
        for p in _iter_video_clips(paths.raw_dir)
    }
    payload = {
        "clips": clip_hashes,
        "config": {
            "threshold_db": cfg.trim_silence_threshold_db,
            "min_silence_s": cfg.trim_min_silence_s,
            "min_span_s": cfg.trim_min_span_s,
            "pad_pre_s": cfg.trim_pad_pre_s,
            "pad_post_s": cfg.trim_pad_post_s,
        },
    }
    return hash_obj(payload)


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f"{path.name}.tmp"
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def _r(value: float) -> float:
    return round(value, 3)
