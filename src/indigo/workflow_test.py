"""``indigo play --watch``: what triggers a rebuild."""

import base64
import json
import os
import shutil
from pathlib import Path

import pytest

from indigo import assets, config, run, workflow
from indigo.gltf_doc_test import Doc


class _Proc:
    def poll(self) -> int:
        return 0


def _save(f: Path, mtime: int) -> None:
    f.write_text(str(mtime))
    os.utime(f, (mtime, mtime))


def test_watch_rebuilds_for_saves_during_a_build_and_new_destinations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    level, linked = tmp_path / "level", tmp_path / "linked"
    level.mkdir()
    linked.mkdir()
    gltf, other = level / "level.gltf", linked / "level.gltf"
    _save(gltf, 1)
    _save(other, 1)
    dirs = [level]
    builds: list[str] = []
    idle = 0

    def build(d: Path, out: Path) -> tuple[Path, int]:
        builds.append(gltf.read_text())
        if len(builds) == 2:
            _save(gltf, 3)  # saved again while the second save builds
            dirs.append(linked)
        return tmp_path / "disc.cue", 0

    def sleep(_: float) -> None:
        nonlocal idle
        idle += 1
        if idle == 1:
            _save(gltf, 2)
        elif idle == 10:
            _save(other, 2)  # in the directory the second build added
        elif idle == 20:
            raise KeyboardInterrupt

    monkeypatch.setattr(run, "binary", lambda: gltf)
    monkeypatch.setattr(config, "build_dir", lambda: tmp_path / "build")
    monkeypatch.setattr(assets, "root", lambda: tmp_path / "assets")
    monkeypatch.setattr(workflow, "_build", build)
    monkeypatch.setattr(workflow, "launch", lambda *a: _Proc())
    monkeypatch.setattr(workflow, "_watched", lambda d: list(dirs))
    monkeypatch.setattr(workflow.time, "sleep", sleep)
    workflow.play(str(level), True, [])
    assert builds == ["1", "2", "3", "3"]


def test_restamp_drops_directories_no_longer_watched(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    seen = {a / "level.gltf": 1.0, b / "level.gltf": 1.0}
    assert workflow._restamp(seen, [a, b], [a]) == {a / "level.gltf": 1.0}


def test_watched_covers_areas_and_the_ending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scenes the level and its linked levels include, and the ending's folder."""
    monkeypatch.setattr(assets, "root", lambda: tmp_path)
    levels = tmp_path / "levels"
    for name, area in (("level", "boars"), ("hub", "trains")):
        doc = Doc()
        doc.node(name="Area", extras={"indigo": "area", "scene": area})
        doc.mesh([(0, 0, 0), (1, 0, 0), (0, 0, 1)], [(0, 1, 2)])
        uri = "data:application/octet-stream;base64," + base64.b64encode(doc.buf).decode()
        d = {**doc.d, "buffers": [{"byteLength": len(doc.buf), "uri": uri}]}
        (levels / name).mkdir(parents=True)
        (levels / name / "level.gltf").write_text(json.dumps(d))
    finale = tmp_path / "endings" / "farewell"
    finale.mkdir(parents=True)
    (finale / "scene.gltf").write_text("{}")
    (levels / "level" / "scenario.toml").write_text('levels = ["hub"]\nending = "farewell"\n')
    own = [levels / "level", levels / "hub", finale]
    assert workflow._watched(levels / "level") == [
        *own, levels / "boars", levels / "trains", tmp_path / "textures"
    ]  # fmt: skip
    # a scene caught half-written names no areas, and does not stop the watch
    (levels / "level" / "level.gltf").write_text("")
    assert workflow._watched(levels / "level") == [*own, levels / "trains", tmp_path / "textures"]


@pytest.mark.parametrize(
    ("file", "kept"),
    [("level.gltf", 0), ("level.gltf", 900), ("level.bin", 500), ("textures/stone.png", 60),
     ("level.gltf", None), ("level.bin", None), ("scenario.toml", 0)],
)  # fmt: skip
def test_a_file_caught_half_written_does_not_stop_the_watch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
    file: str,
    kept: int | None,  # noqa: ANN001
) -> None:
    level = tmp_path / "levels" / "boars"
    shutil.copytree("assets/levels/boars", level)
    data = (level / file).read_bytes()
    (level / file).unlink()
    if file == "scenario.toml":
        (level / file).write_bytes(b'what = "\xe2')  # cut inside a character
    elif kept is not None:
        (level / file).write_bytes(data[:kept])
    assert workflow._build(level, tmp_path / "out") is None
    assert "boars does not build" in capsys.readouterr().out
    assert workflow._watched(level)[0] == level
