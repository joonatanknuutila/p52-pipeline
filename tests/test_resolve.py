import json

import pytest

from p52.resolve import ResolveClient, ResolveError, resolve_timeline_fps


class Clip:
    def __init__(self, name):
        self.name = name

    def GetName(self):
        return self.name


class Folder:
    def __init__(self, clips=(), folders=()):
        self.clips, self.folders = list(clips), list(folders)

    def GetClipList(self):
        return self.clips

    def GetSubFolderList(self):
        return self.folders


class Pool:
    def __init__(self, root):
        self.root, self.appended, self.accept = root, [], True

    def GetRootFolder(self):
        return self.root

    def ImportMedia(self, paths):
        items = [Clip(p.rsplit("/", 1)[-1]) for p in paths]
        self.root.clips.extend(items)
        return items

    def AppendToTimeline(self, infos):
        self.appended.extend(infos)
        return [object()] if self.accept else [None]


class Project:
    def __init__(self, pool):
        self.pool = pool

    def GetMediaPool(self):
        return self.pool

    def GetCurrentTimeline(self):
        return None

    def GetSetting(self, name):
        return {"timelineFrameRate": "23.976"}[name]


class App:
    def __init__(self, project):
        self.project = project

    def GetProjectManager(self):
        return self

    def GetCurrentProject(self):
        return self.project


def make_client(*names, folders=()):
    pool = Pool(Folder([Clip(n) for n in names], folders))
    return ResolveClient(App(Project(pool))), pool


def test_import_skips_clips_already_in_the_pool():
    client, _ = make_client("a.mov")
    assert client.import_media(["/raw/a.mov", "/raw/b.mov"]) == ["b.mov"]


def test_append_finds_nested_clips_and_keeps_timing():
    client, pool = make_client(folders=[Folder([Clip("take.mov")])])
    client.append_to_timeline([{"name": "take.mov", "trackIndex": 1, "startFrame": 10, "endFrame": 50}])
    info = pool.appended[0]
    assert info["mediaPoolItem"].GetName() == "take.mov"
    assert (info["startFrame"], info["endFrame"], info["trackIndex"]) == (10, 50, 1)


def test_append_raises_when_the_clip_is_missing_or_refused():
    client, pool = make_client("a.mov")
    with pytest.raises(ResolveError, match="not found"):
        client.append_to_timeline([{"name": "missing.mov"}])
    pool.accept = False
    with pytest.raises(ResolveError, match="refused"):
        client.append_to_timeline([{"name": "a.mov"}])


def test_execute_returns_the_result_variable_or_printed_output():
    client, _ = make_client()
    assert json.loads(client.execute_resolve_code("import json\nresult = json.dumps({'ok': True})")) == {"ok": True}
    assert client.execute_resolve_code("print('hello')") == "hello\n"


def test_fps_falls_back_to_the_project_setting():
    client, _ = make_client()
    assert resolve_timeline_fps(client) == 23.976
