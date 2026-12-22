from __future__ import annotations

import json
from pathlib import Path

from p52.episode import EpisodeConfig, resolve_paths
from p52.state import hash_obj, load_state, save_state
from p52.transcribe import transcribe_episode


def test_hash_obj_is_canonical() -> None:
    left = {"b": 2, "a": [3, {"x": 1, "y": 2}]}
    right = {"a": [3, {"y": 2, "x": 1}], "b": 2}

    assert hash_obj(left) == hash_obj(right)


def test_transcribe_episode_is_idempotent_and_forceable(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    episode_root = repo_root / "episodes" / "EP99"
    raw_dir = episode_root / "raw"
    raw_dir.mkdir(parents=True)
    clip_path = raw_dir / "take01.mp4"
    clip_path.write_bytes(b"fake-media")
    (episode_root / "script.md").write_text("# EP99\n", encoding="utf-8")

    calls: list[str] = []

    def fake_run_transcription(audio_path: Path, model: str) -> dict:
        calls.append(f"{audio_path.name}:{model}")
        return {
            "language": "en",
            "segments": [{"start": 0.5, "end": 1.2, "text": "Hello world"}],
            "words": [{"word": "Hello", "start": 0.5, "end": 0.8}, {"word": "world", "start": 0.8, "end": 1.2}],
        }

    monkeypatch.setattr("p52.transcribe._run_transcription", fake_run_transcription)
    monkeypatch.setattr("p52.transcribe._get_duration_seconds", lambda path: 1.2)

    paths = resolve_paths("EP99", repo_root)
    cfg = EpisodeConfig()

    created = transcribe_episode(paths, cfg)
    assert [path.name for path in created] == ["take01.mp4.json"]
    assert calls == ["take01.mp4:turbo"]

    transcript = json.loads((paths.transcripts_dir / "take01.mp4.json").read_text(encoding="utf-8"))
    assert transcript["clip"] == "take01.mp4"
    assert transcript["clip_path"] == "episodes/EP99/raw/take01.mp4"
    assert transcript["duration_s"] == 1.2
    assert transcript["words"] == [{"w": "Hello", "start": 0.5, "end": 0.8}, {"w": "world", "start": 0.8, "end": 1.2}]

    skipped = transcribe_episode(paths, cfg)
    assert skipped == []
    assert calls == ["take01.mp4:turbo"]

    forced = transcribe_episode(paths, cfg, force=True)
    assert [path.name for path in forced] == ["take01.mp4.json"]
    assert calls == ["take01.mp4:turbo", "take01.mp4:turbo"]

    state = load_state(paths)
    assert state["transcribe"]["take01.mp4"]["model"] == "turbo"
    assert state["transcribe"]["take01.mp4"]["transcript"] == "take01.mp4.json"


def test_save_state_writes_atomically(tmp_path: Path) -> None:
    paths = resolve_paths("EP42", tmp_path)
    paths.root.mkdir(parents=True)
    payload = {"transcribe": {"clip.mov": {"src_hash": "sha256:123"}}}

    save_state(paths, payload)

    assert load_state(paths) == payload
    assert not (paths.state_json.parent / f"{paths.state_json.name}.tmp").exists()


def test_transcribe_episode_flattens_segment_words(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    episode_root = repo_root / "episodes" / "EP98"
    raw_dir = episode_root / "raw"
    raw_dir.mkdir(parents=True)
    clip_path = raw_dir / "take02.mov"
    clip_path.write_bytes(b"fake-media")
    (episode_root / "script.md").write_text("# EP98\n", encoding="utf-8")

    def fake_run_transcription(audio_path: Path, model: str) -> dict:
        return {
            "language": "en",
            "segments": [
                {
                    "start": 0.0,
                    "end": 1.0,
                    "text": "Hello world",
                    "words": [
                        {"word": "Hello", "start": 0.0, "end": 0.4},
                        {"word": "world", "start": 0.4, "end": 1.0},
                    ],
                }
            ],
        }

    monkeypatch.setattr("p52.transcribe._run_transcription", fake_run_transcription)
    monkeypatch.setattr("p52.transcribe._get_duration_seconds", lambda path: 1.0)

    paths = resolve_paths("EP98", repo_root)
    created = transcribe_episode(paths, EpisodeConfig())

    assert [path.name for path in created] == ["take02.mov.json"]
    transcript = json.loads((paths.transcripts_dir / "take02.mov.json").read_text(encoding="utf-8"))
    assert transcript["words"] == [
        {"w": "Hello", "start": 0.0, "end": 0.4},
        {"w": "world", "start": 0.4, "end": 1.0},
    ]
