"""Resolve project bootstrap for an episode.

Opens (or creates) the episode's DaVinci Resolve project and forces a vertical
1080x1920 timeline format so that timelines built afterward inherit it.

Requires DaVinci Resolve to be running with external scripting enabled.
"""

from __future__ import annotations

from .resolve import connect

VERTICAL_WIDTH = "1080"
VERTICAL_HEIGHT = "1920"
DEFAULT_FPS = "25"


def project_name_for(slug: str) -> str:
    """Resolve project name for an episode slug, e.g. EP08 -> 'P52 EP08'."""
    return f"P52 {slug}"


def ensure_vertical_project(
    slug: str,
    width: str = VERTICAL_WIDTH,
    height: str = VERTICAL_HEIGHT,
    fps: str = DEFAULT_FPS,
) -> str:
    """Open or create the episode project and set a vertical timeline format.

    Returns the project name. Raises if Resolve is not reachable.
    """
    pm = connect().GetProjectManager()
    name = project_name_for(slug)

    project = pm.LoadProject(name)
    if project is None:
        project = pm.CreateProject(name)
    if project is None:
        raise RuntimeError(f"Could not open or create Resolve project {name!r}.")

    project.SetSetting("timelineResolutionWidth", str(width))
    project.SetSetting("timelineResolutionHeight", str(height))
    project.SetSetting("timelineFrameRate", str(fps))
    project.SetSetting("timelinePlaybackFrameRate", str(fps))
    return name


# Timeline-item "Scaling" property constants (DaVinci Resolve scripting README).
SCALE_USE_PROJECT = 0
SCALE_CROP = 1
SCALE_FIT = 2
SCALE_FILL = 3  # "Scale full frame with crop" — fills the frame, crops the sides
SCALE_STRETCH = 4


def fill_vertical_frame(client) -> str:
    """Make every V1 clip on the current timeline fill the vertical frame.

    Sets the timeline-item ``Scaling`` property to ``SCALE_FILL`` so a landscape
    source fills the 1080x1920 frame (cropping the sides) instead of being
    letterboxed. This is the image-sizing property, independent of the transform
    Zoom that the ``zoom`` step animates later, so the two do not conflict.
    """
    code = f"""
import json
tl = project.GetCurrentTimeline()
count = 0
if tl is not None:
    for item in (tl.GetItemListInTrack("video", 1) or []):
        if item.SetProperty("Scaling", {SCALE_FILL}):
            count += 1
result = json.dumps(count)
"""
    return client.execute_resolve_code(code)
