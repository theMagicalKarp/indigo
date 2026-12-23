"""The world disc."""

import math
from pathlib import Path

import pytest

from indigo import actor_kinds, assets, disc, ending, game, gltf, run, world
from indigo.binio import FormatError
from indigo.builder import LEVEL_IDS
from indigo.gltf_import import import_level, node_role
from indigo.run import Probe, RunResult
from indigo.scenarios import data, registry

TOML = """ending = "farewell"
complete = [1]

[levels]
62 = "causeway"
"""


def _toml(tmp_path: Path, monkeypatch, old: str, new: str) -> Path:  # noqa: ANN001
    """A world.toml with ``old`` in it made ``new``, by levels of which 62 has no own scene."""
    own = world.root()
    for k in LEVEL_IDS - {62}:
        (tmp_path / str(k)).symlink_to(own / str(k))
    monkeypatch.setattr(world, "root", lambda: tmp_path)
    assert old in TOML
    path = tmp_path / "world.toml"
    path.write_text(TOML.replace(old, new))
    return path


def test_the_world_disc_holds_every_level(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(world, "out_dir", lambda: tmp_path)
    toc = disc.wad_toc(disc.cue_bin(world.build()))
    held = {game.level_index_of_slot(k) for k, (_, size) in enumerate(toc) if size} - {None}
    assert held == set(range(game.LEVEL_COUNT)) and len(LEVEL_IDS) == game.LEVEL_COUNT
    assert toc[ending.WARLORD_SLOT][1] and toc[ending.LOOT_SLOT][1]


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('62 = "causeway"\n', "", "no scene for \\[62\\]"),
        ('62 = "causeway"\n', '62 = "causeway"\n36 = "causeway"\n', "no level '36'"),
        ("[levels]\n", '[levels]\n10 = "hub"\n', "level 10 has its own scene"),
        ('"causeway"', '"nowhere"', "level 62: no scene 'nowhere'"),
        ('"causeway"', '{ scene = "causeway", exits = 1 }', "level 62: want a scene's name"),
        ('"causeway"', '{ scene = "causeway", exit = [1, 2] }', "level 62: exit: want"),
        ('"farewell"', '"nowhere"', "no asset ending 'nowhere'"),
        ("ending =", "finale =", "unknown keys \\['finale'\\]"),
        ("complete = [1]", "complete = [7]", "complete: want a list of worlds"),
        ("[levels]", '[local]\nslopes = ""\n\n[levels]', "local: want a reason"),
    ],
)
def test_world_toml_names_a_scene_for_each_level(
    tmp_path: Path,
    monkeypatch,  # noqa: ANN001
    old: str,
    new: str,
    why: str,
) -> None:
    path = _toml(tmp_path, monkeypatch, old, new)
    with pytest.raises(FormatError, match=why):
        world.load(path)


def test_a_level_without_a_scene_of_its_own_borrows_one(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    path = _toml(tmp_path, monkeypatch, "[levels]", "[levels]")
    assert world.load(path).levels[62].scene == assets.level_dir("causeway")


def test_a_scene_stays_on_its_own_level_id() -> None:
    with pytest.raises(FormatError, match="world level 35: scene 'bankers' is hosted by level 15"):
        world.import_place(35, world.Place(assets.level_dir("bankers")))


def test_a_level_is_given_its_exit_and_a_sky() -> None:
    scene = assets.level_dir("followers")
    lvl = world.import_place(12, world.Place(scene, {"exit": (-2.0, 2.5, 0.0)}))
    (exit_,) = [a for a in lvl.actors if a.type == actor_kinds.LEVEL_EXIT]
    x, y, z = import_level(scene / "level.gltf").origin
    assert exit_.pos == (x - 2048, y + 2560, z - actor_kinds.EXIT_SINK)
    assert lvl.has_sky_chunks


def test_a_level_given_a_balloon_stands_where_a_flight_lands() -> None:
    lvl = world.import_place(21, world.load().levels[21])
    assert any(a.type == actor_kinds.BALLOON for a in lvl.actors)
    at = lvl.build().slot.archive.spawn.pos
    assert math.dist(at[:2], game.BALLOON_LANDING[21]) < 16  # on the collision's grid


@pytest.mark.parametrize("hub_id", [10, 20, 30, 40, 50, 60])
def test_a_hub_leads_to_its_levels_and_back(hub_id: int) -> None:
    hub = world.import_place(hub_id, world.load().levels[hub_id])
    levels = [k for k in sorted(LEVEL_IDS) if k // 10 * 10 == hub_id != k]
    assert [p.level_id for p in hub.portals] == levels
    links = world.load_links()
    assert set(levels) <= set(links["portals"]) and set(levels) <= set(links["returns"])


def _probe(level: int, pos: tuple[int, int, int] = (0, 0, 4096)) -> Probe:
    return Probe(300, 0, pos, 0, 0, 3, 0, -1, b"", 4, 0, b"", level=level)


def test_a_run_must_end_in_its_level() -> None:
    assert world.ended_in(RunResult(0, 300, 9, [_probe(12)]), 12, 4096) == []
    assert world.ended_in(RunResult(0, 300, 9, [_probe(10)]), 12, 4096) == ["in level 10, not 12"]


def test_a_way_back_comes_out_of_its_levels_portal() -> None:
    hub = world.import_place(10, world.load().levels[10])
    x, y, z = next(p for p in hub.portals if p.level_id == 12).points[0]
    r = RunResult(0, 300, 9, [_probe(12), _probe(10, (x, y, z)), _probe(10, (x - 8000, y, z))])
    assert world.back_at(r, 12, hub) == []
    (wrong,) = world.back_at(r, 13, hub)
    assert "level 13's portal (nearest: level 12's)" in wrong
    assert world.back_at(r, 22, hub) == ["level 10 has no portal to level 22"]


def test_every_hub_is_flown_to() -> None:
    assert set(world.load_links()["balloons"]) == {10, 20, 30, 40, 50}


def test_a_way_by_the_hub_passes_through_it() -> None:
    assert world.passed_through(RunResult(0, 300, 9, [_probe(61), _probe(60)]), 60) == []
    assert world.passed_through(RunResult(0, 300, 9, [_probe(61), _probe(62)]), 60)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("[ways]\n", "unknown keys"),
        ("[portals]\n10 = { script = [] }\n", "portals: no such link to level '10'"),
        ("[balloons]\n60 = { script = [] }\n", "balloons: no such link to level '60'"),
        ("[returns]\n11 = { script = [], start = 12 }\n", "returns 11: want a script"),
        ("[portals]\n62 = { script = [], start = 66 }\n", "portals 62: no level 66"),
    ],
)
def test_links_toml_names_what_can_be_linked(tmp_path: Path, text: str, why: str) -> None:
    path = tmp_path / "links.toml"
    path.write_text(text)
    with pytest.raises(FormatError, match=why):
        world.load_links(path)


WORLD_1 = {
    10: "arena ferns flocks garden gated_hall hub pads playground skies sunk_gate",
    11: "ambience annex checkpoint gated_updraft idle_updraft meadow objects patrollers saves "
    "sentries updraft wisps",
    12: "boars brutes followers lamps post_guards respawns",
    13: "pods squires wards",
    14: "alarm_post_guards beetles lungers",
    15: "bankers first_flight trains",
}


@pytest.mark.parametrize("level_id", sorted(WORLD_1))
def test_a_level_of_world_1_holds_its_scenes(level_id: int) -> None:
    imp = world.import_scene(level_id, world.load().levels[level_id])
    assert sorted(imp.areas) == WORLD_1[level_id].split()
    for name, changes in world._changes(level_id, imp.areas).items():
        data.in_area(assets.level_dir(name), changes, imp.area(name))


def test_every_scenario_is_an_area_or_says_why_not() -> None:
    own = world.load()
    areas = {
        n.extras["scene"]
        for place in own.levels.values()
        for n in gltf.load(place.scene / "level.gltf").nodes
        if node_role(n) == "area"
    }
    assert set(registry()) - areas == set(own.local)


def test_a_run_that_passes_leaves_its_log_and_last_frame(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    kept = {"log.txt", "capture.bmp"}

    def run_level(cue: Path, level_id: int, out: Path, *_: object, **__: object) -> RunResult:
        out.mkdir(parents=True)
        for name in (*kept, "ram.bin", "ram-25.bin", "vram.bmp", "capture-25.bmp", cue.name):
            (out / name).touch()
        return RunResult(0, 300, 9, [_probe(level_id)])

    monkeypatch.setattr(world, "out_dir", lambda: tmp_path)
    monkeypatch.setattr(world, "run_level", run_level)
    cue = Path("synthetic.cue")
    good = world.Play("good", cue, 12, lambda r: world.ended_in(r, 12, 4096))
    bad = world.Play("bad", cue, 12, lambda r: world.ended_in(r, 13, 4096))
    with pytest.raises(SystemExit, match="1 run\\(s\\) FAILED: bad"):
        world._play("run(s)", [good, bad], tidy=True)
    assert {p.name for p in (tmp_path / "good").iterdir()} == kept
    assert len(list((tmp_path / "bad").iterdir())) == 7


def test_a_check_that_cannot_be_made_fails_its_run_alone(
    tmp_path: Path,
    monkeypatch,
    capsys,  # noqa: ANN001
) -> None:
    def broken(_: RunResult) -> list[str]:
        raise FormatError("no probe at VSync 475")

    monkeypatch.setattr(world, "out_dir", lambda: tmp_path)
    monkeypatch.setattr(world, "run_level", lambda *_, **__: RunResult(0, 300, 9, [_probe(12)]))
    cue = Path("synthetic.cue")
    good = world.Play("good", cue, 12, lambda r: world.ended_in(r, 12, 4096))
    with pytest.raises(SystemExit, match="1 run\\(s\\) FAILED: bad"):
        world._play("run(s)", [world.Play("bad", cue, 12, broken), good])
    out = capsys.readouterr().out
    assert "FAIL: no probe at VSync 475" in out and "== good: PASS" in out


def test_areas_toml_names_areas(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(world, "root", lambda: tmp_path)
    (tmp_path / "11").mkdir()
    (tmp_path / "11/areas.toml").write_text("[boars]\nframes = 100\n")
    assert world._changes(11, {"boars"}) == {"boars": {"frames": 100}}
    with pytest.raises(FormatError, match="level 11 includes no \\['boars'\\]"):
        world._changes(11, {"meadow"})


def test_the_tour_goes_from_hub_to_hub() -> None:
    legs = world.load_tour()
    assert list(legs) == list(world.LEGS)
    # each world's to the next hub; the last to the first ending, and the vault's to the second
    assert [leg.to for leg in legs.values()] == [20, 30, 40, 50, 60, 60, 10]
    assert all(len(leg.script) <= run.MAX_PRESSES for leg in legs.values())


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("[leg]\n", "unknown keys"),
        ("[legs]\n8 = { script = [], frames = 1, to = 20 }\n", "legs: no leg '8'"),
        ("[legs]\n1 = { script = [], frames = 1 }\n", "leg 1: want a script, frames and to"),
        ("[legs]\n4 = { script = [], frames = 1, to = 50, found = [4] }\n", "leg 4: found: want"),
        (
            "[legs]\n4 = { script = [], frames = 1, to = 50, found = [1], but = [21] }\n",
            "leg 4: but: want",
        ),
        ("[legs]\n1 = { script = [], frames = 1, to = 26 }\n", "leg 1: to: no level 26"),
        (
            "[legs]\n1 = { script = [], frames = 1, to = 20, check = { gone = [] } }\n",
            "leg 1: unknown checks \\['gone'\\]",
        ),
    ],
)
def test_tour_toml_names_worlds(tmp_path: Path, text: str, why: str) -> None:
    path = tmp_path / "tour.toml"
    path.write_text(text)
    with pytest.raises(FormatError, match=why):
        world.load_tour(path)


def test_a_long_run_is_probed_within_the_shots_there_are() -> None:
    assert [run.probe_every(n) for n in (700, 1600, 1601, 3200, 3201, 12000)] == [
        25, 25, 50, 50, 100, 200
    ]  # fmt: skip
