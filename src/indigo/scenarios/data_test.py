"""Scenarios as data: scenario.toml and its end-of-run checks."""

from pathlib import Path

import pytest

from indigo.binio import FormatError
from indigo.gltf_doc_test import actor_doc
from indigo.gltf_import import ORIGIN, SCALE, import_gltf
from indigo.run import Probe, RunResult
from indigo.scenarios import data


def _probe(pos: tuple[int, int, int], gems: int) -> Probe:
    return Probe(500, 0, pos, 0, 0, 3, gems, -1, b"")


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
