"""Thin client for DaVinci Resolve Studio's Python scripting API.

Resolve must be running with external scripting enabled
(Preferences > System > General > External scripting using: Local).
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys

_MACOS_API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
_MACOS_LIB = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"


class ResolveError(RuntimeError):
    pass


def connect():
    """Return the running Resolve application object."""
    api_root = os.environ.setdefault("RESOLVE_SCRIPT_API", _MACOS_API)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", _MACOS_LIB)
    modules = str(Path(api_root) / "Modules")
    if modules not in sys.path:
        sys.path.append(modules)
    try:
        import DaVinciResolveScript as dvr
    except ImportError as exc:
        raise ResolveError(f"DaVinci Resolve scripting module not found in {modules}") from exc
    app = dvr.scriptapp("Resolve")
    if app is None:
        raise ResolveError("Could not reach Resolve. Is it running with external scripting set to Local?")
    return app


class ResolveClient:
    def __init__(self, app=None) -> None:
        self.app = app if app is not None else connect()

    @property
    def project(self):
        project = self.app.GetProjectManager().GetCurrentProject()
        if project is None:
            raise ResolveError("No project is open in Resolve.")
        return project

    def import_media(self, file_paths: list[str]) -> list[str]:
        """Import files that are not in the media pool yet. Returns the imported names."""
        pool = self.project.GetMediaPool()
        missing = [p for p in file_paths if _find_clip(pool.GetRootFolder(), Path(p).name) is None]
        if not missing:
            return []
        items = pool.ImportMedia(missing) or []
        if len(items) != len(missing):
            raise ResolveError(f"Resolve imported {len(items)} of {len(missing)} files.")
        return [item.GetName() for item in items]

    def create_timeline(self, name: str) -> str:
        timeline = self.project.GetMediaPool().CreateEmptyTimeline(name)
        if timeline is None:
            raise ResolveError(f"Could not create timeline {name!r}.")
        self.project.SetCurrentTimeline(timeline)
        return name

    def append_to_timeline(self, clips: list[dict]) -> int:
        """Append clips one by one so trackIndex and recordFrame are honoured for each."""
        pool = self.project.GetMediaPool()
        root = pool.GetRootFolder()
        for clip in clips:
            item = _find_clip(root, clip["name"])
            if item is None:
                raise ResolveError(f"Clip not found in the media pool: {clip['name']}")
            info = {"mediaPoolItem": item}
            info.update({k: v for k, v in clip.items() if k != "name" and v is not None})
            result = pool.AppendToTimeline([info])
            if not result or result[0] is None:
                raise ResolveError(f"Resolve refused to append {clip['name']}.")
        return len(clips)

    def get_current_timeline_info(self) -> dict:
        timeline = self.project.GetCurrentTimeline()
        if timeline is None:
            return {}
        return {
            "name": timeline.GetName(),
            "start_frame": timeline.GetStartFrame(),
            "end_frame": timeline.GetEndFrame(),
            "timelineFrameRate": timeline.GetSetting("timelineFrameRate"),
        }

    def get_timeline_items(self, timeline_name: str | None = None) -> list[dict]:
        """Return video track 1 clips from the named (or current) timeline.

        source_left_offset is the source in point; every value is in frames.
        """
        project = self.project
        if timeline_name:
            for timeline in self._timelines():
                if timeline.GetName() == timeline_name:
                    project.SetCurrentTimeline(timeline)
                    break
            else:
                raise ResolveError(f"Timeline not found: {timeline_name}")
        timeline = project.GetCurrentTimeline()
        if timeline is None:
            return []
        return [
            {
                "name": item.GetName(),
                "record_start": item.GetStart(),
                "record_end": item.GetEnd(),
                "source_left_offset": item.GetLeftOffset(),
                "duration_frames": item.GetDuration(),
            }
            for item in timeline.GetItemListInTrack("video", 1) or []
        ]

    def list_timeline_names(self) -> list[str]:
        return [timeline.GetName() for timeline in self._timelines()]

    def execute_resolve_code(self, code: str) -> str:
        """Run a snippet with Resolve objects in scope.

        Returns the snippet's `result` variable, or whatever it printed.
        """
        project = self.project
        scope = {
            "resolve": self.app,
            "project": project,
            "mediaPool": project.GetMediaPool(),
            "timeline": project.GetCurrentTimeline(),
        }
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            exec(code, scope)
        result = scope.get("result")
        return str(result) if result is not None else printed.getvalue()

    def _timelines(self) -> list:
        project = self.project
        found = (project.GetTimelineByIndex(i) for i in range(1, project.GetTimelineCount() + 1))
        return [timeline for timeline in found if timeline]


def resolve_timeline_fps(client: ResolveClient) -> float:
    fps = client.get_current_timeline_info().get("timelineFrameRate")
    if not fps:
        fps = client.project.GetSetting("timelineFrameRate")
    if not fps:
        raise ResolveError("Could not determine the timeline frame rate.")
    return float(fps)


def _find_clip(folder, name: str):
    for clip in folder.GetClipList() or []:
        if clip.GetName() == name:
            return clip
    for sub in folder.GetSubFolderList() or []:
        found = _find_clip(sub, name)
        if found:
            return found
    return None
