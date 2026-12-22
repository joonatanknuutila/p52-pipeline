"""Runs the real FFmpeg analysis on a generated clip: tone, silence, tone."""

import json
import shutil
import subprocess

from click.testing import CliRunner
import pytest

from p52 import __main__ as cli_module

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def test_plan_only_cuts_the_silent_middle(tmp_path, monkeypatch):
    raw = tmp_path / "episodes" / "EP99" / "raw"
    raw.mkdir(parents=True)
    subprocess.run(
        ["ffmpeg", "-v", "error",
         "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=6",
         "-f", "lavfi", "-i", "aevalsrc='if(between(t,2,4),0,0.5*sin(880*PI*t))':d=6",
         "-c:v", "libx264", "-c:a", "aac", str(raw / "take01.mp4")],
        check=True,
    )
    monkeypatch.setattr(cli_module, "_repo_root", lambda: tmp_path)

    result = CliRunner().invoke(cli_module.cli, ["trim-silence", "--episode", "EP99", "--plan-only"])

    assert result.exit_code == 0, result.output
    clips = json.loads((raw.parent / "timeline.plan.json").read_text())["clips"]
    assert len(clips) == 2
    # Speech ends at 2.0 s (+0.12 s pad) and resumes at 4.0 s (-0.10 s pad), at 25 fps.
    assert clips[0]["startFrame"] == 0
    assert clips[0]["endFrame"] == pytest.approx(53, abs=2)
    assert clips[1]["startFrame"] == pytest.approx(98, abs=2)
