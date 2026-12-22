from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from .episode import EpisodePaths


def hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def hash_obj(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"sha256:{sha256(payload.encode('utf-8')).hexdigest()}"


def load_state(paths: EpisodePaths) -> dict:
    if not paths.state_json.exists():
        return {}
    return json.loads(paths.state_json.read_text(encoding="utf-8"))


def save_state(paths: EpisodePaths, state: dict) -> None:
    paths.root.mkdir(parents=True, exist_ok=True)
    tmp_path = paths.state_json.parent / f"{paths.state_json.name}.tmp"
    tmp_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(paths.state_json)
