from __future__ import annotations

from pathlib import Path
from typing import Iterable

import click

from .captions import build_captions_for_timeline
from .episode import load_config, resolve_paths
from .qa import build_qa_report
from .resolve import ResolveClient, resolve_timeline_fps
from .semantic import ClipText, detect_impacts
from .state import hash_file, load_state
from .project import ensure_vertical_project, fill_vertical_frame
from .timeline import build_plan_from_spans, emit_to_resolve, write_plan
from .trim import _trim_input_hash, trim_episode
from .transcribe import _iter_source_clips, transcribe_episode
from .zoom import apply_zoom_plan, compute_zoom_plan, extract_clip_text, load_clip_transcripts


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@click.group()
def cli() -> None:
    """P52 video editing workflow."""


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP04.")
def status(episode: str) -> None:
    paths = resolve_paths(episode, _repo_root())
    cfg = load_config(paths)
    state = load_state(paths)

    transcribe_state = state.get("transcribe", {})
    clip_paths = _iter_source_clips(paths.raw_dir)
    transcribe_fresh = bool(clip_paths)
    for clip_path in clip_paths:
        transcript_path = paths.transcripts_dir / f"{clip_path.name}.json"
        entry = transcribe_state.get(clip_path.name, {})
        if (
            entry.get("src_hash") != hash_file(clip_path)
            or entry.get("model") != cfg.whisper_model
            or not transcript_path.exists()
        ):
            transcribe_fresh = False
            break

    trim_fresh = (
        paths.speech_spans_json.exists()
        and paths.timeline_plan_json.exists()
        and state.get("trim", {}).get("input_hash") == _trim_input_hash(paths, cfg)
    )

    click.echo(f"Episode root: {paths.root}")
    click.echo(_format_status_line("transcribe", transcribe_fresh, clip_paths))
    click.echo(
        _format_status_line(
            "trim-silence",
            trim_fresh,
            [path for path in (paths.speech_spans_json, paths.timeline_plan_json) if path.exists()],
        )
    )


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP04.")
@click.option("--force", is_flag=True, help="Reserved for future steps.")
def transcribe(episode: str, force: bool) -> None:
    paths = resolve_paths(episode, _repo_root())
    created = transcribe_episode(paths, load_config(paths), force=force)
    if created:
        click.echo("\n".join(str(path) for path in created))
        return
    click.echo("No transcripts changed.")


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP04.")
@click.option("--force", is_flag=True, help="Recompute speech spans and emit a new timeline version.")
@click.option("--save-project", is_flag=True, help="Save the Resolve project after building the timeline.")
@click.option("--plan-only", is_flag=True, help="Write the edit plan as JSON without opening Resolve.")
@click.option("--fps", default=25.0, show_default=True, help="Fallback frame rate for --plan-only.")
def trim_silence(episode: str, force: bool, save_project: bool, plan_only: bool, fps: float) -> None:
    """Cut silence out of the raw footage and build a Resolve timeline."""
    paths = resolve_paths(episode, _repo_root())

    spans = trim_episode(paths, load_config(paths), force=force)
    if not spans:
        raise click.ClickException("No speaking spans were detected in the audio.")

    if plan_only:
        write_plan(build_plan_from_spans(spans, fps), paths.timeline_plan_json)
        click.echo(build_qa_report(paths).format())
        return

    client = ResolveClient()
    fps = resolve_timeline_fps(client)
    plan = build_plan_from_spans(spans, fps)
    result = emit_to_resolve(plan, client, episode, paths, force=force, save_project=save_project)
    click.echo(result)
    click.echo(build_qa_report(paths).format())


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP08.")
@click.option("--force", is_flag=True, help="Recompute speech spans and emit a new timeline version.")
def autobuild(episode: str, force: bool) -> None:
    """One-shot: ensure a vertical Resolve project, then trim silence.

    Opens (or creates) the 'P52 EPxx' project as a vertical 1080x1920 @ 25fps
    timeline, imports the episode footage, builds a silence-trimmed timeline, and
    saves the project. Requires Resolve running with scripting enabled.
    """
    paths = resolve_paths(episode, _repo_root())

    project_name = ensure_vertical_project(episode)
    click.echo(f"Project ready (vertical 1080x1920): {project_name}")

    spans = trim_episode(paths, load_config(paths), force=force)
    if not spans:
        raise click.ClickException("No speaking spans were detected in the audio.")

    client = ResolveClient()
    fps = resolve_timeline_fps(client)
    plan = build_plan_from_spans(spans, fps)
    result = emit_to_resolve(plan, client, episode, paths, force=force, save_project=False)
    click.echo(result)
    filled = fill_vertical_frame(client)
    click.echo(f"Filled vertical frame on clips: {filled}")
    client.execute_resolve_code("project.SaveProject()")
    click.echo(build_qa_report(paths).format())


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP05.")
def qa(episode: str) -> None:
    """Report basic health checks for the latest P52 edit artifacts."""
    paths = resolve_paths(episode, _repo_root())
    click.echo(build_qa_report(paths).format())


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP05.")
@click.option("--timeline", default=None, help="Resolve timeline name. Defaults to currently active timeline.")
@click.option("--dry-run", is_flag=True, help="Print plan without applying to Resolve.")
def zoom(episode: str, timeline: str | None, dry_run: bool) -> None:
    """Apply semantic zoom + punch to a selects timeline in Resolve."""
    from dotenv import load_dotenv
    load_dotenv()

    paths = resolve_paths(episode, _repo_root())
    cfg = load_config(paths)

    client = ResolveClient()

    clips = client.get_timeline_items(timeline)
    if not clips:
        raise click.ClickException("No clips found. Is Resolve open with the right timeline active?")
    click.echo(f"Found {len(clips)} clips in timeline.")

    fps = resolve_timeline_fps(client)

    clip_names = list(dict.fromkeys(_resolve_clip_name(c["name"]) for c in clips))
    transcripts = load_clip_transcripts(paths.transcripts_dir, clip_names)

    clip_texts: list[ClipText] = []
    for i, clip in enumerate(clips):
        transcript = transcripts.get(_resolve_clip_name(clip["name"]), {})
        words = transcript.get("words", [])
        source_fps = transcript.get("source_fps") or fps
        source_start_s = clip["source_left_offset"] / source_fps
        source_end_s = source_start_s + clip["duration_frames"] / source_fps
        text = extract_clip_text(words, source_start_s, source_end_s)
        clip_texts.append(ClipText(
            index=i,
            clip_name=clip["name"],
            source_start_s=source_start_s,
            source_end_s=source_end_s,
            text=text,
        ))

    click.echo("Detecting semantic impact moments via Gemini on Vertex AI…")
    impact_indices = detect_impacts(clip_texts)
    click.echo(f"Impact clips ({len(impact_indices)}): {sorted(impact_indices)}")

    plan = compute_zoom_plan(
        clips=clips,
        impact_indices=impact_indices,
        zoom_standard_start=cfg.zoom_standard_start,
        zoom_standard_end=cfg.zoom_standard_end,
        zoom_impact_start=cfg.zoom_impact_start,
        zoom_impact_end=cfg.zoom_impact_end,
        zoom_open_start=cfg.zoom_open_start,
        zoom_open_frames=cfg.zoom_open_frames,
        zoom_skip_every=cfg.zoom_skip_every,
    )

    if dry_run:
        for instr in plan:
            if instr.is_opening:
                tag = "OPENING"
                zoom_desc = f"{instr.open_start_zoom}->1.0 over {instr.open_frames}f"
            elif not instr.animate:
                tag = "std"
                zoom_desc = "1.0"
            elif instr.end_zoom == cfg.zoom_impact_end:
                tag = "IMPACT"
                zoom_desc = f"{instr.start_zoom}->{instr.end_zoom}"
            else:
                tag = "std"
                zoom_desc = f"{instr.start_zoom}->{instr.end_zoom}"
            click.echo(f"  [{tag}] {instr.clip_name}  zoom={zoom_desc}  rec={instr.record_start}-{instr.record_end}")
        return

    click.echo("Applying zoom to Resolve…")
    result = apply_zoom_plan(plan, client, fps)
    click.echo(f"Applied: {result['applied']}/{len(plan)} clips.")
    if result["errors"]:
        for err in result["errors"]:
            click.echo(f"  WARNING: {err}", err=True)


@cli.command()
@click.option("--episode", required=True, help="Episode slug, e.g. EP05.")
@click.option("--style", default=None, help="Caption engine style preset.")
@click.option("--from-cues", is_flag=True, help="Reuse existing caption-engine cues for this exported audio.")
def captions(episode: str, style: str | None, from_cues: bool) -> None:
    """Export timeline audio, render caption MP4, and place it on V2."""
    paths = resolve_paths(episode, _repo_root())
    client = ResolveClient()
    result = build_captions_for_timeline(
        paths=paths,
        client=client,
        repo_root=_repo_root(),
        style=style,
        from_cues=from_cues,
    )
    click.echo(f"Audio export: {result.audio_path}")
    click.echo(f"Caption engine output: {result.caption_mp4}")
    click.echo(f"Episode caption asset: {result.episode_caption_mp4}")
    click.echo(f"Resolve apply: {result.apply_result}")


def _resolve_clip_name(resolve_name: str) -> str:
    """Strip Resolve-appended copy suffixes: 'clip.mov copy 2' → 'clip.mov'."""
    import re
    return re.sub(r"\s+copy(\s+\d+)?$", "", resolve_name, flags=re.IGNORECASE)


def _format_status_line(step: str, fresh: bool, paths: Iterable[Path]) -> str:
    state = "fresh" if fresh else "stale"
    targets = ", ".join(str(path) for path in paths) if paths else "missing artifact"
    return f"{step}: {state} ({targets})"


if __name__ == "__main__":
    cli()
