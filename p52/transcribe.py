from __future__ import annotations

import json
from pathlib import Path
import subprocess

from .episode import EpisodeConfig, EpisodePaths
from .media import iter_raw_video_clips
from .state import hash_file, load_state, save_state

WHISPER_REPOS = {"turbo": "mlx-community/whisper-large-v3-turbo"}


def transcribe_episode(paths: EpisodePaths, cfg: EpisodeConfig, force: bool = False) -> list[Path]:
    paths.transcripts_dir.mkdir(parents=True, exist_ok=True)
    state = load_state(paths)
    transcribe_state = state.setdefault("transcribe", {})
    created: list[Path] = []

    for clip_path in _iter_source_clips(paths.raw_dir):
        clip_hash = hash_file(clip_path)
        transcript_path = paths.transcripts_dir / f"{clip_path.name}.json"
        previous = transcribe_state.get(clip_path.name, {})
        if (
            not force
            and previous.get("src_hash") == clip_hash
            and previous.get("model") == cfg.whisper_model
            and transcript_path.exists()
        ):
            continue

        raw = _run_transcription(clip_path, cfg.whisper_model)
        duration_s = _get_duration_seconds(clip_path)
        transcript = {
            "clip": clip_path.name,
            "clip_path": _clip_path_for_json(paths, clip_path),
            "duration_s": duration_s,
            "model": cfg.whisper_model,
            "language": raw.get("language") or "unknown",
            "words": _normalize_words(_extract_words(raw)),
            "segments": _normalize_segments(raw.get("segments", [])),
        }
        _write_json_atomic(transcript_path, transcript)
        transcribe_state[clip_path.name] = {
            "src_hash": clip_hash,
            "model": cfg.whisper_model,
            "transcript": transcript_path.name,
        }
        created.append(transcript_path)

    save_state(paths, state)
    return created


def _iter_source_clips(raw_dir: Path) -> list[Path]:
    return iter_raw_video_clips(raw_dir)


def _clip_path_for_json(paths: EpisodePaths, clip_path: Path) -> str:
    repo_root = paths.root.parents[1]
    return clip_path.relative_to(repo_root).as_posix()


def _normalize_words(words: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for word in words:
        token = word.get("word") or word.get("w")
        if token is None:
            continue
        normalized.append(
            {
                "w": str(token),
                "start": float(word["start"]),
                "end": float(word["end"]),
            }
        )
    return normalized


def _extract_words(raw: dict) -> list[dict]:
    top_level_words = raw.get("words")
    if top_level_words:
        return list(top_level_words)

    extracted: list[dict] = []
    for segment in raw.get("segments", []):
        extracted.extend(segment.get("words", []) or [])
    return extracted


def _normalize_segments(segments: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for segment in segments:
        normalized.append(
            {
                "start": float(segment["start"]),
                "end": float(segment["end"]),
                "text": str(segment.get("text", "")).strip(),
            }
        )
    return normalized


def _write_json_atomic(path: Path, payload: dict) -> None:
    tmp_path = path.parent / f"{path.name}.tmp"
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(path)


def _run_transcription(audio_path: Path, model: str) -> dict:
    try:
        import mlx_whisper
    except ImportError as exc:
        raise ImportError("Transcription needs mlx-whisper, which requires an Apple Silicon Mac.") from exc
    return mlx_whisper.transcribe(
        str(audio_path),
        path_or_hf_repo=WHISPER_REPOS.get(model, model),
        word_timestamps=True,
    )


def _get_duration_seconds(audio_path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(audio_path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())
