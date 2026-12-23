"""Scenarios as data: scenario.toml and its end-of-run checks."""

import base64
import json
from dataclasses import replace
from pathlib import Path

import pytest

from indigo.binio import FormatError
from indigo.gltf_doc_test import actor_doc, sphere
from indigo.gltf_import import ORIGIN, SCALE, import_gltf
from indigo.run import PROBE_ACTORS, Probe, RunResult
from indigo.scenarios import data

LEVEL = import_gltf(actor_doc(path=["P1"]).gltf()).level.level_id


def _probe(pos: tuple[int, int, int], gems: int, vsync: int = 500, modes: bytes = b"") -> Probe:
    return Probe(vsync, 0, pos, 0, 0, 3, gems, -1, b"", 4, 0, modes, level=LEVEL)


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


def _save(doc, directory: Path, **scene: object) -> None:
    """``doc`` as ``directory/level.gltf``, with ``scene`` custom properties."""
    doc.d["scenes"][0]["extras"] = {"indigo_level": 10, **scene}
    uri = "data:application/octet-stream;base64," + base64.b64encode(doc.buf).decode()
    directory.mkdir()
    (directory / "level.gltf").write_text(
        json.dumps({**doc.d, "buffers": [{"byteLength": len(doc.buf), "uri": uri}]})
    )


def test_a_destination_asks_for_sky_chunks(tmp_path: Path) -> None:
    (tmp_path / "start").mkdir()
    (tmp_path / "start" / "scenario.toml").write_text('levels = ["flat", "domed", "modelled"]\n')
    _save(actor_doc(path=["P1"]), tmp_path / "flat")
    _save(actor_doc(path=["P1"]), tmp_path / "domed", indigo_sky_dome=True)
    modelled = actor_doc(path=["P1"])
    modelled.node(name="Sky", mesh=sphere(modelled, 50.0), extras={"indigo": "sky"})
    _save(modelled, tmp_path / "modelled")
    flat, domed, sky = data.load(tmp_path / "start").more_levels
    with pytest.raises(
        FormatError, match="set the scene's `indigo_sky_dome = true`, or model a sky"
    ):
        flat()
    assert domed().sky_dome  # as when booted directly
    assert data.load(tmp_path / "domed").build().sky_dome
    assert sky().has_sky_chunks and not sky().sky_dome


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


def test_actor_checks_read_their_own_levels_probes() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    home = replace(_probe((0, 0, 0), 0, vsync=25, modes=bytes(1)), anims=bytes(1),
                   voices=b"\x7f", places=(imp.points["Walker"],))  # fmt: skip
    # another level's actor 0: in mode 1, playing animation 1, heard, elsewhere
    away = replace(_probe((0, 0, 0), 0, vsync=50, modes=b"\1"), level=LEVEL + 1, anims=b"\1",
                   voices=b"\0", places=((0, 0, 0),))  # fmt: skip
    r = RunResult(0, 75, 9, probes=[home, away])
    ok = {"seen_modes": [["Walker", 0]], "seen_anims": [["Walker", 0]], "silent": ["Walker"],
          "stood_at": [["Walker", "Walker", 25]], "health_at": [[50, 3]]}  # fmt: skip
    assert data.verify(ok, r, imp) == []
    bad = {"seen_modes": [["Walker", 1]], "seen_anims": [["Walker", 1]], "heard": ["Walker"]}
    assert len(data.verify(bad, r, imp)) == 3
    for check in ({"gone": ["Walker"]}, {"intact": [["Walker", 50]]}):
        with pytest.raises(FormatError, match="level"):
            data.verify(check, r, imp)


@pytest.mark.parametrize(
    "check",
    [{"seen_anims": [["Walker", 0]]}, {"silent": ["Walker"]}, {"stood_at": [["Walker", "P1", 25]]}],
)
def test_an_actor_past_those_probed_cannot_be_checked(check: dict) -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    imp.actors["Walker"] = PROBE_ACTORS
    full = replace(_probe((0, 0, 0), 0, vsync=25), anims=bytes(PROBE_ACTORS),
                   voices=bytes(PROBE_ACTORS), places=((0, 0, 0),) * PROBE_ACTORS)  # fmt: skip
    with pytest.raises(FormatError, match="only the first 256 are probed"):
        data.verify(check, RunResult(0, 50, 9, probes=[full]), imp)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ('script = [[40, "up"]]', "script: want"),
        ("script = 4", "script: want"),
        (f"script = {[[40, 'up', 1]] * 65}", "65 presses: at most 64"),
        ("frames = [1]", "scenario.toml"),
        ("check = 3", "scenario.toml"),
        ("levels = 3", "scenario.toml"),
    ],
)
def test_a_misshapen_scenario_is_a_format_error(tmp_path: Path, text: str, why: str) -> None:
    (tmp_path / "scenario.toml").write_text(text)
    with pytest.raises(FormatError, match=why):  # what `play --watch` reports and outlives
        data.load(tmp_path)


def test_health_at_checks_a_probe() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    r = RunResult(0, 500, 9, probes=[_probe((0, 0, 0), 0, vsync=25), _probe((0, 0, 0), 0)])
    assert data.verify({"health_at": [[25, 3], [500, 3]]}, r, imp) == []
    assert data.verify({"health_at": [[25, 2]]}, r, imp) == ["health 3 at VSync 25, not 2"]
    with pytest.raises(FormatError, match="health_at: no probe at VSync 30"):
        data.verify({"health_at": [[30, 3]]}, r, imp)


def test_rescue_checks() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    rescuing = Probe(25, 8, (0, 0, 0), 0, 0, 3, 0, -1, b"", 4, 0, b"", rescued=1)
    r = RunResult(0, 500, 9, probes=[rescuing, _probe((0, 0, 0), 0)])
    assert data.verify({"seen_gamestates": ["DRAGON_RESCUE"], "rescued": 0}, r, imp) == []
    here = r.probes[-1].level
    assert data.verify({"seen_levels": [here]}, r, imp) == []
    assert data.verify({"seen_levels": [here + 1]}, r, imp) == [f"no probe in level {here + 1}"]
    assert data.verify({"seen_gamestates": ["SAVE_MENU"], "rescued": 1}, r, imp) == [
        "no probe in gamestate SAVE_MENU",
        "rescued 0, not 1",
    ]


def test_core_loop_checks() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    home = Probe(500, 0, (0, 0, 0), 0, 0, 3, 0, -1, b"", 4, 0, b"", eggs=1, food=2, level=10)
    r = RunResult(0, 500, 9, probes=[home])
    assert data.verify({"eggs": 1, "food": 2, "level": 10}, r, imp) == []
    assert data.verify({"eggs": 2, "level": 11}, r, imp) == ["eggs 1, not 2", "level 10, not 11"]


def test_superflame_check() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    lit = Probe(500, 0, (0, 0, 0), 0, 0, 3, 0, -1, b"", 4, 0, b"", superflame=0x300)
    r = RunResult(0, 500, 9, probes=[lit])
    assert data.verify({"superflame": True}, r, imp) == []
    assert data.verify({"superflame": False}, r, imp) == ["superflame True, not False"]


def test_scenario_levels(tmp_path: Path) -> None:
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "level.gltf").write_text("{}")
    (tmp_path / "here").mkdir()
    (tmp_path / "here" / "scenario.toml").write_text('levels = ["home"]\n')
    sc = data.load(tmp_path / "here")
    assert sc.linked == [tmp_path / "home"] and len(sc.more_levels) == 1
    (tmp_path / "here" / "scenario.toml").write_text('levels = ["away"]\n')
    with pytest.raises(FormatError, match="no asset level 'away'"):
        data.load(tmp_path / "here")
    (tmp_path / "here" / "scenario.toml").write_text("frames = 3300\n")
    with pytest.raises(FormatError, match="frames 3300, at most 3200"):
        data.load(tmp_path / "here")


def test_flight_checks() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    p = Probe(
        500, 0, (0, 0, 0), 0, 0, 3, 0, -1, b"", 4, 0, b"", tally=(2, 1, 0, 0), clock=15 * 60 + 30
    )
    r = RunResult(0, 500, 9, probes=[p])
    assert data.verify({"tally": [2, 1], "clock": [14, 15]}, r, imp) == []
    assert data.verify({"tally": [2, 1, 1], "clock": [16, 18]}, r, imp) == [
        "tally [2, 1, 0, 0], not [2, 1, 1]",
        "clock 15, not [16, 18]",
    ]


def test_sky_chunks_check() -> None:
    doc = actor_doc(path=["P1"])
    doc.node(name="Sky", mesh=sphere(doc, 50.0), extras={"indigo": "sky"})
    imp = import_gltf(doc.gltf())
    n = len(imp.level.built_sky().chunks)
    drawn = Probe(500, 0, (0, 0, 0), 0, 0, 3, 0, -1, b"", 4, 0, b"", sky_chunks=n)
    r = RunResult(0, 500, 9, probes=[drawn])
    assert n > 1 and data.verify({"sky_chunks": True}, r, imp) == []
    assert data.verify({"sky_chunks": n + 1}, r, imp) == [f"sky_chunks {n}, not {n + 1}"]
    r.probes[-1].sky_chunks = 0  # the flat colour
    assert data.verify({"sky_chunks": True}, r, imp) == [f"sky_chunks 0, not {n}"]
