from __future__ import annotations

from pathlib import Path

from p52.media import iter_raw_video_clips


def test_iter_raw_video_clips_excludes_generated_derivatives(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    (raw / "footage").mkdir(parents=True)
    (raw / "assets").mkdir()
    (raw / "captions").mkdir()

    keep = raw / "footage" / "P1300157.MOV"
    keep.write_bytes(b"camera")

    for rel in [
        "footage/P1300157.gemini.mp4",
        "footage/EP05_youtube_thumb.mp4",
        "footage/EP05_x_thumb.mp4",
        "footage/p52ep5.mp4",
        "assets/logo.mp4",
        "captions/render_captions_portrait.mp4",
        ".hidden.mov",
        "notes.txt",
    ]:
        path = raw / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"derived")

    assert iter_raw_video_clips(raw) == [keep]


def test_iter_raw_video_clips_allows_direct_raw_camera_files(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    clip = raw / "take01.mp4"
    clip.write_bytes(b"camera")

    assert iter_raw_video_clips(raw) == [clip]
