from __future__ import annotations

from pathlib import Path


VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v", ".mxf", ".mts", ".mkv", ".avi"}

_DERIVED_NAME_MARKERS = (
    ".gemini.",
    "_captions",
    "captions_",
    "_thumb",
    "youtube_thumb",
    "x_thumb",
    "_proxy",
    "proxy_",
    "_render",
    "render_",
)

_DERIVED_NAME_PREFIXES = (
    "p52ep",
    "project52ep",
    "project-52-ep",
)

_DERIVED_DIRS = {
    "animations",
    "captions",
    "final",
    "thumbnails",
    "output",
    "exports",
    "assets",
}


def iter_raw_video_clips(raw_dir: Path) -> list[Path]:
    """Return camera/source-like video clips under an episode raw directory."""
    if not raw_dir.exists():
        return []
    return sorted(
        path
        for path in raw_dir.rglob("*")
        if is_raw_video_clip(path, raw_dir)
    )


def is_raw_video_clip(path: Path, raw_dir: Path) -> bool:
    if not path.is_file() or path.name.startswith("."):
        return False
    if path.suffix.lower() not in VIDEO_SUFFIXES:
        return False

    try:
        rel = path.relative_to(raw_dir)
    except ValueError:
        rel = path

    parts = {part.lower() for part in rel.parts[:-1]}
    if parts & _DERIVED_DIRS:
        return False

    lower_name = path.name.lower()
    lower_stem = path.stem.lower()
    if any(lower_stem.startswith(prefix) for prefix in _DERIVED_NAME_PREFIXES):
        return False
    if any(marker in lower_name for marker in _DERIVED_NAME_MARKERS):
        return False

    return True
