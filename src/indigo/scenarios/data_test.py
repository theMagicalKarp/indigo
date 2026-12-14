"""Scenarios as data: scenario.toml and its end-of-run checks."""

from pathlib import Path

import pytest

from indigo.binio import FormatError
from indigo.gltf_doc_test import actor_doc
from indigo.gltf_import import ORIGIN, SCALE, import_gltf
from indigo.run import Probe, RunResult
from indigo.scenarios import data


def _probe(pos: tuple[int, int, int], gems: int, vsync: int = 500, modes: bytes = b"") -> Probe:
    return Probe(vsync, 0, pos, 0, 0, 3, gems, -1, b"", 4, 0, modes)


def test_scenario_checks() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    ox = ORIGIN[0]
    r = RunResult(0, 500, 9, probes=[_probe(pos=(ox + 2 * SCALE, 0, 0), gems=31)])
    ok = {"gems": 31, "x_between": ["P1", "Ground.max"], "airborne": False, "health": 3}
    assert data.verify(ok, r, imp) == []
    bad = {"gems": 30, "x_between": ["Ground.min", ox], "airborne": True}
    assert len(data.verify(bad, r, imp)) == 3


def test_scenario_toml(tmp_path: Path) -> None:
    (tmp_path / "scenario.toml").write_text(
        'what = "w"\nframes = 10\nscript = [[1, "up", 2]]\nend_z = 100\n[check]\ngems = 1\n'
    )
    sc = data.load(tmp_path)
    assert (sc.what, sc.frames, sc.script, sc.end_height(0)) == ("w", 10, [(1, "up", 2)], 100)
    (tmp_path / "scenario.toml").write_text("[check]\ngem = 1\n")
    with pytest.raises(FormatError, match="unknown checks"):
        data.load(tmp_path)


def test_actor_and_state_checks() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    walker = imp.actors["Walker"]
    alive, gone = bytes(64), bytes([0x80] * 64)
    early = _probe((0, 0, 0), 0, vsync=25, modes=alive)
    r = RunResult(0, 500, 9, probes=[early, _probe((0, 0, 0), 0, modes=gone)])
    ok = {"gone": ["Walker"], "intact": [["Walker", 25]], "seen_states": ["IDLE"], "lives": 4}
    assert data.verify(ok, r, imp) == []
    bad = {"intact": [["Walker", 500]], "seen_states": ["SUPERCHARGE"], "key": 3}
    assert data.verify(bad, r, imp) == [
        "actor Walker gone by VSync 500",
        "no probe in state SUPERCHARGE",
        "key 0, not 3",
    ]
    assert walker == 0
    with pytest.raises(FormatError, match="no probe at VSync 30"):
        data.verify({"intact": [["Walker", 30]]}, r, imp)


def test_rescue_checks() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    rescuing = Probe(25, 8, (0, 0, 0), 0, 0, 3, 0, -1, b"", 4, 0, b"", rescued=1)
    r = RunResult(0, 500, 9, probes=[rescuing, _probe((0, 0, 0), 0)])
    assert data.verify({"seen_gamestates": ["DRAGON_RESCUE"], "rescued": 0}, r, imp) == []
    assert data.verify({"seen_gamestates": ["SAVE_MENU"], "rescued": 1}, r, imp) == [
        "no probe in gamestate SAVE_MENU",
        "rescued 0, not 1",
    ]
