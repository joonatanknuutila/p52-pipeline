from __future__ import annotations

from pathlib import Path

from p52.captions import _group_words_for_captions, apply_caption_overlay, copy_caption_to_episode


class FakeResolve:
    def __init__(self) -> None:
        self.imported: list[list[str]] = []
        self.appended: list[list[dict]] = []
        self.codes: list[str] = []

    def import_media(self, file_paths: list[str]) -> str:
        self.imported.append(file_paths)
        return "ok"

    def get_current_timeline_info(self) -> dict:
        return {"name": "selects", "start_frame": 86400}

    def append_to_timeline(self, clips: list[dict]) -> str:
        self.appended.append(clips)
        return "appended"

    def execute_resolve_code(self, code: str) -> str:
        self.codes.append(code)
        if "video_tracks" in code:
            return '{"video_tracks": 2}'
        return '{"ok": true}'


def test_copy_caption_to_episode_places_asset_under_episode_captions(tmp_path: Path) -> None:
    src = tmp_path / "engine" / "caption.mp4"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"mp4")

    target = copy_caption_to_episode(src, tmp_path / "episode")

    assert target == tmp_path / "episode" / "captions" / "caption.mp4"
    assert target.read_bytes() == b"mp4"


def test_apply_caption_overlay_imports_and_appends_to_v2_at_timeline_start(tmp_path: Path) -> None:
    caption = tmp_path / "caption.mp4"
    caption.write_bytes(b"mp4")
    client = FakeResolve()

    result = apply_caption_overlay(client, caption)

    assert client.imported == [[str(caption)]]
    assert client.appended == [[{
        "name": "caption.mp4",
        "mediaType": 1,
        "trackIndex": 2,
        "recordFrame": 86400,
    }]]
    assert "CompositeMode" in client.codes[-1]
    assert "append=appended" in result


def test_group_words_starts_capitalized_sentence_starter_in_new_caption() -> None:
    words = [
        {"word": "Diem", "start": 0.0, "end": 0.2},
        {"word": "This", "start": 0.21, "end": 0.4},
        {"word": "dramatically", "start": 0.41, "end": 0.8},
        {"word": "cuts", "start": 0.81, "end": 1.0},
    ]

    captions = _group_words_for_captions(words, max_words=7)

    assert [caption["words"] for caption in captions] == [
        ["Diem"],
        ["This", "dramatically", "cuts"],
    ]


def test_group_words_handles_contracted_sentence_starter() -> None:
    words = [
        {"word": "assets", "start": 0.0, "end": 0.2},
        {"word": "It's", "start": 0.21, "end": 0.4},
        {"word": "also", "start": 0.41, "end": 0.6},
    ]

    captions = _group_words_for_captions(words, max_words=7)

    assert [caption["words"] for caption in captions] == [
        ["assets"],
        ["It's", "also"],
    ]
