"""``indigo world``: one blank disc holding a level for each of the game's 35 level ids.

A level is its own scene, ``assets/world/<id>/level.gltf``, or until it has one,
the scene (``assets/levels/<name>``) ``assets/world/world.toml`` names for it, with
the exit and the balloon it lacks put where it says (the scene's metres, as Blender
shows them):

    ending = "farewell"      # what the game's end goes on to
    [levels]
    21 = { scene = "spinners", exit = [-2, 2.5, 0], balloon = [-2, -2.5, 0] }

A level holds the wisps, gems and eggs the game counts it by (``indigo.quota``), or
the build of a world that ``complete`` lists fails:

    complete = [1]           # by its number: levels 10 to 15

Every level gets a sky dome unless it models a sky: a level transition waits on
drawing the arriving level's sky chunks.

``check`` boots the disc straight into each level in turn, leaves the pad alone
for ``FRAMES`` and passes a level that is in play, is the one asked for and has
the player standing where it spawned (or flying). What each scene does is its own
scenario's to check (``indigo check``).

``links`` plays the ways between levels, ``assets/world/links.toml``'s scripts:
through each portal from its hub's spawn (or, for one that must be earned, from the
level whose exit earns it, by way of the hub), back from each level's spawn, which
must bring the player out of that level's portal, and by balloon from level 60 to
each other hub.

``areas`` plays the scenes a level includes (``indigo.areas``): each one's own
``scenario.toml``, in the level, from the area's spawn. ``assets/world/<id>/areas.toml``
holds what a scenario does otherwise there:

    [first_flight]           # the area
    frames = 2700            # any of its scenario.toml's keys, in their place

``tour`` plays the game through a world at a time, ``assets/world/tour.toml``'s legs:
each one run from its world's hub, by the portals and with no warp, to the next hub,
having found what its ``check`` says. It starts a fresh game, or, with the worlds
``found`` lists, one that found all there is in them (``indigo.save_game``).

``test`` plays all four on one build, as open-spyro's CI does, and keeps only the log
and the last frame of a run that passes.

Every scenario is some level's area, or ``world.toml`` says why it is ``local``: played
only on its own disc (``indigo check``):

    [local]
    slopes = "tests the builder"
"""

from __future__ import annotations

import json
import math
import os
import sys
import tomllib
from collections.abc import Callable, Collection
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

from indigo import (
    actor_kinds,
    assets,
    budget,
    config,
    conventions,
    ending,
    game,
    gltf,
    iso,
    level,
    pete,
    quota,
    run,
    save_game,
    scenario,
)
from indigo.archive import Spawn
from indigo.binio import FormatError, expect
from indigo.builder import LEVEL_IDS, Built, Level
from indigo.gltf_import import Imported, import_gltf, node_role
from indigo.run import RunResult, run_level
from indigo.scenarios import Scenario, data

NAME = "world"
FRAMES = 300  # VSyncs a smoke run lasts
START = 10  # the level a new game starts in
LAST_HUB = 60  # its balloonist flies to every other hub
ENDING_LEVEL = 63  # left by the ending, not a way back through its portal
LINK_FRAMES = 700  # a link's run, unless links.toml says otherwise
AT_PORTAL = 4 * 1024  # how near its opening a player back through a portal is first seen
KEYS = {"ending", "complete", "levels", "local"}
WORLDS = range(1, 7)
LEG_KEYS = {"script", "frames", "to", "found", "but", "check"}
LEGS = range(1, 8)  # a world's each, and the way to the vault's ending, from the last hub
LEG_CHECKS = {"rescued", "gems", "eggs", "lives", "seen_levels", "seen_gamestates"}
ADDED = {
    "exit": actor_kinds.LEVEL_EXIT,
    "balloon": actor_kinds.BALLOON,
}  # what a scene may be given
Metres = tuple[float, float, float]


@dataclass
class Place:
    """Where a world level comes from: its scene's directory, and where actors
    (``ADDED``) are added to it (Blender's axes)."""

    scene: Path
    added: dict[str, Metres] = field(default_factory=dict)


@dataclass
class World:
    levels: dict[int, Place]  # by level id, in order
    ending: Path
    complete: list[int] = field(default_factory=list)  # the worlds that hold all they should
    local: dict[str, str] = field(default_factory=dict)  # scenarios no level includes, and why


def root() -> Path:
    return assets.root() / "world"


def _toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text())
    except (OSError, ValueError) as e:  # not TOML, or not text
        raise FormatError(f"{path}: {e}") from e


def load(path: Path | None = None) -> World:
    """The world ``path`` (default ``assets/world/world.toml``) describes."""
    path = path or root() / "world.toml"
    doc = _toml(path)
    unknown = sorted(set(doc) - KEYS)
    expect(not unknown, f"{path}: unknown keys {unknown}")
    own = {k for k in LEVEL_IDS if (root() / str(k) / "level.gltf").is_file()}
    places = {k: Place(root() / str(k)) for k in own}
    ids = {str(k): k for k in LEVEL_IDS}
    for key, entry in doc.get("levels", {}).items():
        expect(key in ids, f"{path}: levels: no level {key!r}")
        expect(ids[key] not in own, f"{path}: level {key} has its own scene, {root() / key}")
        places[ids[key]] = _place(path, key, entry)
    missing = sorted(LEVEL_IDS - set(places))
    expect(not missing, f"{path}: levels: no scene for {missing}")
    expect("ending" in doc, f"{path}: no ending")
    finale = assets.root() / "endings" / str(doc["ending"])
    expect((finale / "scene.gltf").is_file(), f"{path}: no asset ending {doc['ending']!r}")
    complete = doc.get("complete", [])
    expect(
        isinstance(complete, list)
        and all(isinstance(w, int) and not isinstance(w, bool) and w in WORLDS for w in complete),
        f"{path}: complete: want a list of worlds, 1 to 6",
    )
    local = doc.get("local", {})
    expect(isinstance(local, dict) and all(isinstance(v, str) and v for v in local.values()),
           f'{path}: local: want a reason for each scenario: name = "why"')  # fmt: skip
    return World(dict(sorted(places.items())), finale, complete, local)


def _place(path: Path, key: str, entry: object) -> Place:
    entry = {"scene": entry} if isinstance(entry, str) else entry
    expect(isinstance(entry, dict) and "scene" in entry and set(entry) <= {"scene", *ADDED},
           f"{path}: level {key}: want a scene's name, or {{ scene, exit, balloon }}")  # fmt: skip
    assert isinstance(entry, dict)
    scene = assets.level_dir(str(entry["scene"]))
    expect((scene / "level.gltf").is_file(), f"{path}: level {key}: no scene {scene.name!r}")
    added = {}
    for what in sorted(set(entry) & set(ADDED)):
        at = entry[what]
        expect(
            isinstance(at, list)
            and len(at) == 3
            and all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in at),
            f"{path}: level {key}: {what}: want [x, y, z]",
        )
        added[what] = (float(at[0]), float(at[1]), float(at[2]))
    return Place(scene, added)


def import_place(level_id: int, place: Place) -> Level:
    """A world level, imported."""
    return import_scene(level_id, place).level


def import_scene(level_id: int, place: Place) -> Imported:
    """A world level's scene, with the actors it is given and a sky."""
    g = gltf.load(place.scene / "level.gltf")
    hosted = int(conventions.LEVEL.get(g.extras))
    expect(hosted == level_id, f"world level {level_id}: scene {place.scene.name!r} is hosted by "
           f"level {hosted}")  # fmt: skip
    for what, (x, y, z) in place.added.items():
        extras = {conventions.ROLE.key: "actor", conventions.TYPE.key: ADDED[what]}
        g.scene.append(len(g.nodes))
        g.nodes.append(gltf.Node(f"World {what}", [], None, None, None, (x, z, -y),
                                 (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0), None, extras))  # fmt: skip
    if not any(node_role(g.nodes[k]) == "sky" for k in g.scene_nodes()):
        g.extras[conventions.SKY_DOME.key] = True
    return import_gltf(g, base=place.scene)


def import_levels(world: World) -> dict[int, Level]:
    """Every level's scene, imported."""
    return {k: import_place(k, place) for k, place in world.levels.items()}


def check_quotas(world: World, levels: dict[int, Level]) -> None:
    """Every level of a complete world holds what the game counts it by."""
    wrong = [
        msg
        for k in sorted(levels)
        if k // 10 in world.complete
        for msg in quota.problems(k, quota.count(k, levels[k].actors))
    ]
    expect(not wrong, "; ".join(wrong))


def out_dir() -> Path:
    return config.build_dir() / NAME


def build(levels: dict[int, Level] | None = None) -> Path:
    """Write the world's blank disc (of ``levels``, if already imported); returns
    its .cue."""
    try:
        world = load()
        levels = levels or import_levels(world)
        check_quotas(world, levels)
        first, *more = (levels[k] for k in sorted(levels, key=lambda k: k != START))
        sc = Scenario(
            lambda: first,
            NAME,
            more_levels=[lambda lvl=lvl: lvl for lvl in more],
            ending=lambda: ending.load(world.ending),
        )
        return scenario.write_disc(NAME, sc, None, out_dir())
    except FormatError as e:
        sys.exit(f"indigo world: {e}")


def require(level_ids: list[int]) -> None:
    """Exit unless each of ``level_ids`` is a level's."""
    unknown = [k for k in level_ids if k not in LEVEL_IDS]
    if unknown:
        sys.exit(f"indigo world: no level {unknown[0]}: ids are 10..64, the last digit 0..5")


@dataclass
class Play:
    """A run on the world disc, and what is wrong with how it went."""

    name: str
    cue: Path  # the disc
    start: int  # the level it boots into
    problems: Callable[[RunResult], list[str]]
    script: run.Script = field(default_factory=list)
    frames: int = FRAMES
    save: bytes | None = None  # the progress it starts with


def _tidy(out: Path) -> None:
    """Leave only the log and the last frame of a run in ``out``: its dumps, and a disc
    of its own, are over 100 MB."""
    for pattern in ("ram*.bin", "vram*.bmp", "capture-*.bmp", "synthetic.*"):
        for path in out.glob(pattern):
            path.unlink()


def _play(what: str, plays: list[Play], tidy: bool = False) -> None:
    """Run each of ``plays``, several at a time; exit unless all pass. ``tidy``: keep
    little of those that do."""

    def one(p: Play) -> tuple[RunResult, list[str]]:
        out = out_dir() / p.name
        r = run_level(p.cue, p.start, out, p.frames, script=p.script, save=p.save)
        wrong = scenario.checked(p.problems, r) + scenario.frame_problems(r)
        if tidy and not wrong:
            _tidy(out)
        return replace(r, ram=b"", probes=[]), wrong

    failed = []
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for p, (r, wrong) in zip(plays, pool.map(one, plays), strict=True):
            print(f"== {p.name}: {'FAIL' if wrong else 'PASS'} "
                  f"(in play at VSync {r.in_play}, ran {r.frames})")  # fmt: skip
            for msg in wrong:
                print(f"   FAIL: {msg}")
            if wrong:
                print(f"   log: {out_dir() / p.name / 'log.txt'}")
                failed.append(p.name)
    if failed:
        sys.exit(f"indigo world: {len(failed)} {what} FAILED: {', '.join(failed)}")
    print(f"indigo world: {len(plays)} {what} passed")


def print_budget() -> None:
    """Print what each level of the disc last built uses of its limits, and holds of
    what the game counts it by."""
    built = json.loads((out_dir() / "scenario.json").read_text())
    print(budget.table({int(k): use for k, use in built["used"].items()}))
    print()
    print(quota.table({int(k): quota.Finds(*found) for k, found in built["holds"].items()}))


def _spawn_z() -> dict[int, int]:
    """Each level's spawn height, from the disc last built."""
    spawns = json.loads((out_dir() / "scenario.json").read_text())["spawns"]
    return {int(k): pos[2] for k, pos in spawns.items()}


def ended_in(r: RunResult, level_id: int, spawn_z: int) -> list[str]:
    """What is wrong with a run meant to end in ``level_id``, on its spawn's floor
    (empty = it passed)."""
    out = scenario.verdict(r, spawn_z, level_id in game.FLIGHT_LEVELS)
    if r.probes and r.probes[-1].level != level_id:
        out.append(f"in level {r.probes[-1].level}, not {level_id}")
    return out


def check(level_ids: list[int]) -> None:
    """Build the world disc and boot it into each of ``level_ids`` (default: all)."""
    require(level_ids)
    config.resolve("native")
    _play("level(s)", _check_plays(build(), level_ids))


def _check_plays(cue: Path, level_ids: list[int]) -> list[Play]:
    z = _spawn_z()
    return [
        Play(str(k), cue, k, lambda r, k=k: ended_in(r, k, z[k]))
        for k in level_ids or sorted(LEVEL_IDS)
    ]


@dataclass
class Link:
    script: run.Script
    frames: int
    start: int | None  # the level it starts in, when not the one the link leads from


# what links.toml has: the kind of link, and the levels it may be to or from
LINKS = {
    "portals": {k for k in LEVEL_IDS if k % 10},
    "returns": {k for k in LEVEL_IDS if k % 10},
    "balloons": {k for k in LEVEL_IDS if k % 10 == 0 and k != LAST_HUB},
}


def load_links(path: Path | None = None) -> dict[str, dict[int, Link]]:
    """``links.toml``: each kind of ``LINKS``' links, by level id: the portal's
    far end, the level left or the hub flown to."""
    path = path or root() / "links.toml"
    doc = _toml(path)
    unknown = sorted(set(doc) - set(LINKS))
    expect(not unknown, f"{path}: unknown keys {unknown}")
    out: dict[str, dict[int, Link]] = {kind: {} for kind in LINKS}
    for kind, links in doc.items():
        expect(isinstance(links, dict), f"{path}: {kind}: want a table of links")
        levels = {str(k): k for k in LINKS[kind]}
        for key, link in links.items():
            expect(key in levels, f"{path}: {kind}: no such link to level {key!r}")
            allowed = {"script", "frames"} | ({"start"} if kind == "portals" else set())
            expect(isinstance(link, dict) and "script" in link and set(link) <= allowed,
                   f"{path}: {kind} {key}: want a script, at most {sorted(allowed)}")  # fmt: skip
            start = link.get("start")
            expect(
                start is None or (isinstance(start, int) and not isinstance(start, bool)),
                f"{path}: {kind} {key}: start: want a level id",
            )
            expect(start is None or start in LEVEL_IDS, f"{path}: {kind} {key}: no level {start}")
            frames = link.get("frames", LINK_FRAMES)
            expect(
                isinstance(frames, int) and not isinstance(frames, bool),
                f"{path}: {kind} {key}: frames: want an integer",
            )
            script = run.parse_script(link["script"], f"{path}: {kind} {key}")
            out[kind][levels[key]] = Link(script, frames, start)
    return out


def passed_through(r: RunResult, hub: int) -> list[str]:
    """What is wrong with a run meant to go by way of ``hub``."""
    seen = any((p.level, p.gamestate) == (hub, run.GS_GAMEPLAY) for p in r.probes)
    return [] if seen else [f"never in play in level {hub} on the way"]


def back_at(r: RunResult, level_id: int, hub: Level) -> list[str]:
    """What is wrong with where a run back from ``level_id`` first has the player in
    play in ``hub``: not at that level's portal."""
    arrived = [p for p in r.probes if (p.level, p.gamestate) == (hub.level_id, run.GS_GAMEPLAY)]
    if not arrived:
        return []  # ``ended_in`` says so
    x, y, _ = arrived[0].pos
    away: dict[int, float] = {}
    for p in hub.portals:
        n = len(p.points)
        at = (sum(q[0] for q in p.points) / n, sum(q[1] for q in p.points) / n)
        d = math.dist((x, y), at)
        if p.level_id not in away or d < away[p.level_id]:
            away[p.level_id] = d
    if level_id not in away:
        return [f"level {hub.level_id} has no portal to level {level_id}"]
    nearest = min(away, key=lambda k: away[k])
    if nearest != level_id or away[level_id] > AT_PORTAL:
        return [f"came back {away[level_id] / 1024:.1f} m from level {level_id}'s portal "
                f"(nearest: level {nearest}'s)"]  # fmt: skip
    return []


def links(level_ids: list[int]) -> None:
    """Build the world disc and play the portal to and the way back from each of
    ``level_ids`` (default: every one ``links.toml`` has)."""
    require(level_ids)
    config.resolve("native")
    try:
        levels = import_levels(load())
        plays = _link_plays(build(levels), levels, level_ids)
    except FormatError as e:
        sys.exit(f"indigo world: {e}")
    if not plays:
        sys.exit(f"indigo world: links.toml has no links for {level_ids}")
    _play("link(s)", plays)


def _link_plays(cue: Path, levels: dict[int, Level], level_ids: list[int]) -> list[Play]:
    scripts = load_links()
    z = _spawn_z()
    plays = []

    def add(name: str, start: int, link: Link, problems: Callable[[RunResult], list[str]]) -> None:
        plays.append(Play(name, cue, start, problems, link.script, link.frames))

    for k, link in scripts["portals"].items():
        hub = k // 10 * 10
        if link.start is None:
            add(f"{hub}-to-{k}", hub, link, lambda r, k=k: ended_in(r, k, z[k]))
        else:
            add(f"{link.start}-by-{hub}-to-{k}", link.start, link,
                lambda r, k=k, hub=hub: ended_in(r, k, z[k]) + passed_through(r, hub))  # fmt: skip
    for k, link in scripts["returns"].items():
        hub = k // 10 * 10
        if k == ENDING_LEVEL:
            add(f"{k}-to-{hub}", k, link, lambda r, hub=hub: ended_in(r, hub, z[hub]))
        else:
            add(f"{k}-to-{hub}", k, link, lambda r, k=k, hub=hub:
                ended_in(r, hub, z[hub]) + back_at(r, k, levels[hub]))  # fmt: skip
    for k, link in scripts["balloons"].items():
        add(f"{LAST_HUB}-fly-{k}", LAST_HUB, link, lambda r, k=k: ended_in(r, k, z[k]))
    if level_ids:
        wanted = {str(k) for k in level_ids}
        plays = [p for p in plays if wanted & {p.name.split("-")[0], p.name.split("-")[-1]}]
    return plays


def _changes(level_id: int, included: Collection[str]) -> dict[str, dict]:
    """``assets/world/<id>/areas.toml``: what the areas' scenarios do otherwise there
    than in their own scenes, by area."""
    path = root() / str(level_id) / "areas.toml"
    doc = _toml(path) if path.is_file() else {}
    unknown = sorted(set(doc) - set(included))
    expect(not unknown, f"{path}: level {level_id} includes no {unknown}")
    return doc


def _built(lvl: Level) -> tuple[Built, bytes]:
    built = lvl.build()
    return built, level.encode(built.slot)


def _area_disc(built: Built, spawn: Spawn, slots: dict[int, bytes], out: Path) -> Path:
    """A disc of ``slots`` with the level ``built`` started at ``spawn``, where a
    flight level's HUD starts too: it runs from the first time it is near."""
    actors = [
        replace(a, pos=spawn.pos) if a.type == actor_kinds.FLIGHT_HUD else a
        for a in built.slot.archive.actors
    ]
    archive = replace(built.slot.archive, spawn=spawn, actors=actors)
    moved = level.encode(replace(built.slot, archive=archive))
    return iso.write(None, iso.wad({**slots, game.data_slot(built.level_id): moved}), out)


def areas(level_ids: list[int], names: list[str] | None = None) -> None:
    """Play each area's scenario (all, or ``names``') in the levels that have some
    (default: all), the player starting at the area's own spawn. A disc holds the
    level, its hub and, for a balloonist's flights, way stations."""
    require(level_ids)
    config.resolve("native")
    try:
        plays = _area_plays(level_ids, names)
    except FormatError as e:
        sys.exit(f"indigo world: {e}")
    if not plays:
        sys.exit("indigo world: no such areas")
    _play("area(s)", plays)


def _area_plays(
    level_ids: list[int],
    names: list[str] | None = None,
    scenes: dict[int, Imported] | None = None,
) -> list[Play]:
    world = load()
    ids = level_ids or sorted(world.levels)
    wanted = {*ids, *(k // 10 * 10 for k in ids)}
    imported = (
        {k: scenes[k] for k in sorted(wanted)}
        if scenes is not None
        else {k: import_scene(k, world.levels[k]) for k in sorted(wanted)}
    )
    ids = [k for k in ids if imported[k].areas]
    kept = sorted({*ids, *(k // 10 * 10 for k in ids)})
    with ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        levels = dict(zip(kept, pool.map(_built, [imported[k].level for k in kept]),
                          strict=True))  # fmt: skip
    plays = []
    stations: dict[int, bytes] = {}
    for k in ids:
        built, _ = levels[k]
        slots = {game.PETE_SLOT: pete.encode(built.pete)}
        on_disc = {k, k // 10 * 10}
        for j in scenario.stops([levels[j][0] for j in on_disc]):
            if j not in stations:
                stations[j] = level.encode(scenario.way_station(j).build().slot)
            slots[game.data_slot(j)] = stations[j]
        slots |= {game.data_slot(j): levels[j][1] for j in on_disc}
        changes = _changes(k, imported[k].areas)
        for name in imported[k].areas:
            if names and name not in names:
                continue
            spawn = imported[k].spawn_points[name]
            sc = data.in_area(assets.level_dir(name), changes.get(name, {}),
                              imported[k].area(name))  # fmt: skip
            title = f"areas/{k}-{name}"
            cue = _area_disc(built, spawn, slots, out_dir() / title)
            script = run.SCRIPT if sc.script is None else sc.script
            plays.append(Play(title, cue, k, partial(_area_problems, sc, k, spawn.pos[2]),
                              script, sc.frames))  # fmt: skip
    return plays


def _area_problems(sc: Scenario, level_id: int, spawn_z: int, r: RunResult) -> list[str]:
    out = scenario.verdict(r, sc.end_height(spawn_z), level_id in game.FLIGHT_LEVELS)
    return out + (sc.check(r) if sc.check and r.ram else [])


@dataclass
class Leg:
    """A world of the game, played from its hub to where it goes on."""

    script: run.Script
    frames: int
    to: int  # the level it ends in
    found: list[int]  # the worlds it starts with all found of (none: a fresh game)
    but: list[int]  # the levels of those with all still to find
    check: dict  # as a scenario.toml's, of LEG_CHECKS


def load_tour(path: Path | None = None) -> dict[int, Leg]:
    """``tour.toml``: each leg, by its number (``LEGS``)."""
    path = path or root() / "tour.toml"
    doc = _toml(path)
    unknown = sorted(set(doc) - {"legs"})
    expect(not unknown, f"{path}: unknown keys {unknown}")
    out = {}
    numbers = {str(k): k for k in LEGS}
    legs_raw = doc.get("legs", {})
    expect(isinstance(legs_raw, dict), f"{path}: legs: want a table of legs")
    for key, leg in legs_raw.items():
        expect(key in numbers, f"{path}: legs: no leg {key!r}")
        expect(isinstance(leg, dict) and {"script", "frames", "to"} <= set(leg) <= LEG_KEYS,
               f"{path}: leg {key}: want a script, frames and to; found, but, check")  # fmt: skip
        to = leg["to"]
        expect(isinstance(to, int) and not isinstance(to, bool) and to in LEVEL_IDS,
               f"{path}: leg {key}: to: no level {to}")  # fmt: skip
        frames = leg["frames"]
        expect(isinstance(frames, int) and not isinstance(frames, bool),
               f"{path}: leg {key}: frames: want an integer")  # fmt: skip
        found = leg.get("found", [])
        expect(
            isinstance(found, list)
            and all(
                isinstance(w, int) and not isinstance(w, bool) and w in range(1, numbers[key])
                for w in found
            ),
            f"{path}: leg {key}: found: want a list of worlds before it",
        )
        but = leg.get("but", [])
        expect(
            isinstance(but, list)
            and all(
                isinstance(k, int)
                and not isinstance(k, bool)
                and k in LEVEL_IDS
                and k // 10 in found
                for k in but
            ),
            f"{path}: leg {key}: but: want a list of levels of the worlds found",
        )
        checks = leg.get("check", {})
        expect(isinstance(checks, dict), f"{path}: leg {key}: check: want a table")
        unknown = sorted(set(checks) - LEG_CHECKS)
        expect(not unknown, f"{path}: leg {key}: unknown checks {unknown}")
        script = run.parse_script(leg["script"], f"{path}: leg {key}")
        out[numbers[key]] = Leg(script, frames, to, found, but, checks)
    return out


def leg_start(number: int) -> int:
    """The hub a leg starts in."""
    return min(number * 10, LAST_HUB)


def tour(numbers: list[int]) -> None:
    """Build the world disc and play the legs ``numbers`` (default: every one
    ``tour.toml`` has), each from its hub."""
    config.resolve("native")
    try:
        missing = [k for k in numbers if k not in load_tour()]
        expect(not missing, f"tour.toml has no legs {missing}")
        plays = _leg_plays(build(), numbers)
    except FormatError as e:
        sys.exit(f"indigo world: {e}")
    _play("leg(s)", plays)


def _leg_plays(
    cue: Path, numbers: list[int], scenes: dict[int, Imported] | None = None
) -> list[Play]:
    legs = load_tour()
    levels = load().levels
    hubs = {
        k: scenes[leg_start(k)]
        if scenes is not None
        else import_scene(leg_start(k), levels[leg_start(k)])
        for k in numbers or sorted(legs)
    }
    z = _spawn_z()

    def problems(leg: Leg, hub: Imported, r: RunResult) -> list[str]:
        out = ended_in(r, leg.to, z[leg.to])
        return out + (data.verify(leg.check, r, hub) if r.probes else [])

    def save(k: int) -> bytes | None:
        leg = legs[k]
        return save_game.finished(leg.found, leg_start(k), leg.but) if leg.found else None

    return [
        Play(f"tour/{k}", cue, leg_start(k), partial(problems, legs[k], hub), legs[k].script,
             legs[k].frames, save(k))
        for k, hub in hubs.items()
    ]  # fmt: skip


def test() -> None:
    """Build the world disc once and play every suite: ``check``, ``links``, ``areas``
    and ``tour``."""
    config.resolve("native")
    try:
        world = load()
        scenes = {k: import_scene(k, place) for k, place in world.levels.items()}
        levels = {k: imp.level for k, imp in scenes.items()}
        cue = build(levels)
        plays = [
            *_leg_plays(cue, [], scenes),  # the longest first
            *_link_plays(cue, levels, []),
            *_check_plays(cue, []),
            *_area_plays([], scenes=scenes),
        ]
    except FormatError as e:
        sys.exit(f"indigo world: {e}")
    _play("run(s)", plays, tidy=True)


def play(level_id: int, args: list[str]) -> None:
    """Build the world disc and play it from ``level_id`` in the native build."""
    from indigo import workflow

    require([level_id])
    config.resolve("native")
    sys.exit(workflow.launch(build(), level_id, args).wait())
