from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class EpisodePaths:
    slug: str
    root: Path
    raw_dir: Path
    transcripts_dir: Path
    speech_spans_json: Path
    timeline_plan_json: Path
    state_json: Path


@dataclass(frozen=True)
class EpisodeConfig:
    whisper_model: str = "turbo"
    trim_silence_threshold_db: float = -30.0
    trim_min_silence_s: float = 0.6
    trim_min_span_s: float = 0.60
    trim_pad_pre_s: float = 0.10
    trim_pad_post_s: float = 0.12
    zoom_standard_start: float = 1.03
    zoom_standard_end: float = 1.08
    zoom_impact_start: float = 1.08
    zoom_impact_end: float = 1.15
    zoom_open_start: float = 1.30
    zoom_open_frames: int = 20
    zoom_skip_every: int = 4


def resolve_paths(slug: str, repo_root: Path) -> EpisodePaths:
    root = repo_root / "episodes" / slug
    return EpisodePaths(
        slug=slug,
        root=root,
        raw_dir=root / "raw",
        transcripts_dir=root / "transcripts",
        speech_spans_json=root / "speech_spans.json",
        timeline_plan_json=root / "timeline.plan.json",
        state_json=root / ".p52edit-state.json",
    )


def load_config(paths: EpisodePaths) -> EpisodeConfig:
    return EpisodeConfig()
