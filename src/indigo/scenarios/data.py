"""Asset-backed scenarios: ``assets/levels/<name>/`` holds the level's
glTF scene (``level.gltf``) and ``scenario.toml``, the run that plays it:

    what = "one line for the report"
    frames = 500                  # VSyncs to run (default run.FRAMES, at most run.MAX_FRAMES);
                                  # past half that, probes are every 50, not 25
    script = [[40, "up", 285]]    # (start VSync, buttons, hold VSyncs); default run.SCRIPT
    end_z = "Ledge.top"           # the floor the player ends standing on; default the spawn's
    levels = ["hub"]              # more asset levels the disc carries (a portal's or exit's
                                  # destination), each with sky chunks (a dome or modelled)
    ending = "farewell"           # assets/endings/<name>: the cutscene and credits the
                                  # warlord's fall or a vault timer goes on to
    [check]
    gems = 31
    x_between = ["Ledge.min", "Ledge.max"]

The level id is the scene's ``indigo_level``. Named references: ``<node>.min``
/ ``.max`` (also ``.bottom`` / ``.top``) are a mesh object's world bounds on
the axis the key reads, a bare ``<node>`` any object's origin; numbers are
world units. ``end_z`` names a floor: a reference there adds PLAYER_RADIUS
(the player's centre stands that far above it), a number is the player's centre as is.

Checks read the last probe of the run (``run.Probe``): ``gems``,
``health``, ``lives``, ``key`` (``g_nLevelKeyState``), ``rescued``
(``g_nTotalDragonsRescued``), ``eggs`` (``g_nTotalEggsRecovered``), ``food``
(``g_nSparxFoodCount``), ``level``
(``g_nActiveLevelId``), ``vis_zone`` (ints),
``state`` (a ``SPYRO_ST_*`` name or number), ``airborne`` (bool),
``superflame`` (bool: a superflame runs, ``g_nSpyroSuperflameTimer``),
``tally`` (a flight level's targets taken per HUD class, ``g_anFlightTargetTally``),
``clock`` (inclusive [low, high]: a flight level's clock, whole seconds left),
``sky_chunks`` (true: the active sky has the chunks the level was built with,
``g_nSkyChunkCount``; or a count),
``x_between`` / ``y_between`` / ``z_between`` (inclusive [low, high] on the
player's centre); ``seen_states`` (names) each some probe's state;
``seen_gamestates`` (``GS_*`` names, ``"DRAGON_RESCUE"``) each some probe's gamestate;
``seen_levels`` (level ids) each some probe's level;
``gone`` (actor names) each despawned by the end: broken, collected, killed;
``intact`` ([actor name, VSync] pairs) each still there at that VSync's probe;
``gone_at`` (likewise) each gone at that VSync's probe;
``seen_modes`` ([actor name, mode] pairs) each actor in that ``Actor.mode`` at
some probe; ``seen_anims`` (likewise) each actor playing that ``Actor.anim`` at
some probe; ``heard`` and ``silent`` (actor names) each having a sound's voice at
some probe, or at none; ``stood_at`` ([actor name, object name, VSync]) each actor
within a metre (across) of the object's origin at that VSync's probe; ``health_at``
([VSync, health] pairs) the health at that VSync's probe.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from functools import cache
from pathlib import Path

from indigo import actor_kinds, conventions, ending, game, run
from indigo.binio import FormatError, expect
from indigo.builder import PLAYER_RADIUS, Level
from indigo.gltf_import import Imported, import_level
from indigo.scenarios import Scenario

KEYS = {"what", "frames", "script", "end_z", "levels", "ending", "check"}
CHECKS = {"gems", "health", "lives", "key", "rescued", "eggs", "food", "level", "vis_zone"}
CHECKS |= {"state", "airborne", "superflame", "tally", "clock", "sky_chunks"}
CHECKS |= {
    "seen_states",
    "seen_gamestates",
    "seen_levels",
    "seen_modes",
    "seen_anims",
    "heard",
    "silent",
    "gone",
    "intact",
    "gone_at",
    "health_at",
    "stood_at",
} | {f"{a}_between" for a in "xyz"}

STOOD_NEAR = 1024  # ``stood_at``: a metre


def load(directory: Path) -> Scenario:
    """The scenario ``directory`` describes (its ``scenario.toml``; without
    one, the defaults)."""
    scene = directory / "level.gltf"
    return _scenario(directory, read(directory), cache(lambda: import_level(scene)))


def read(directory: Path) -> dict:
    """``directory``'s ``scenario.toml`` (empty without one)."""
    path = directory / "scenario.toml"
    try:
        return tomllib.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError) as e:  # not TOML, or not text
        raise FormatError(f"{path}: {e}") from e


def ending_dir(directory: Path, doc: dict) -> Path | None:
    """The asset ending ``directory``'s ``scenario.toml`` (``doc``) names."""
    return directory.parent.parent / "endings" / str(doc["ending"]) if "ending" in doc else None


def in_area(directory: Path, changes: dict, imp: Imported) -> Scenario:
    """The scenario ``directory`` describes with ``changes`` to its keys, on the scene
    as the area ``imp`` (``Imported.area``) of a level."""
    return _scenario(directory, {**read(directory), **changes}, lambda: imp, imp.moved[2])


def _scenario(
    directory: Path, doc: dict, imported: Callable[[], Imported], up: int = 0
) -> Scenario:
    """``_parsed``, a value of the wrong kind being the file's error too."""
    try:
        return _parsed(directory, doc, imported, up)
    except FormatError:
        raise
    except (ValueError, TypeError) as e:
        raise FormatError(f"{directory / 'scenario.toml'}: {e}") from e


def _parsed(directory: Path, doc: dict, imported: Callable[[], Imported], up: int) -> Scenario:
    """``doc``'s scenario; ``up``: how far above its own scene it stands."""
    path, scene = directory / "scenario.toml", directory / "level.gltf"
    unknown = sorted(set(doc) - KEYS)
    expect(not unknown, f"{path}: unknown keys {unknown}")
    checks = dict(doc.get("check", {}))
    unknown = sorted(set(checks) - CHECKS)
    expect(not unknown, f"{path}: unknown checks {unknown}")

    def build() -> Level:
        return import_level(scene).level

    frames = int(doc.get("frames", run.FRAMES))
    expect(frames <= run.MAX_FRAMES, f"{path}: frames {frames}, at most {run.MAX_FRAMES}")
    linked = [directory.parent / str(n) for n in doc.get("levels", [])]
    for d in linked:
        expect((d / "level.gltf").is_file(), f"{path}: levels: no asset level {d.name!r}")
    finale = ending_dir(directory, doc)
    expect(finale is None or (finale / "scene.gltf").is_file(),
           f"{path}: ending: no asset ending {doc.get('ending')!r}")  # fmt: skip
    end_z = doc.get("end_z")
    end: int | Callable[[], int] | None = None
    if isinstance(end_z, str):
        end = lambda: imported().coord(end_z, 2) + PLAYER_RADIUS  # noqa: E731
    elif end_z is not None:
        end = int(end_z) + up
    script = doc.get("script")
    return Scenario(
        build,
        str(doc.get("what", directory.name)),
        script=run.parse_script(script, str(path)) if script is not None else None,
        frames=frames,
        end_z=end,
        check=(lambda r: verify(checks, r, imported())) if checks else None,
        more_levels=[lambda d=d: _destination(d) for d in linked],
        ending=(lambda: ending.load(finale)) if finale else None,
        source=directory,
        linked=linked,
    )


def _destination(directory: Path) -> Level:
    """A level the disc carries besides the one the run boots into, reached
    through a portal or an exit: a level transition waits on the arriving
    level's sky, which needs chunks, so its scene must ask for a dome or model
    a sky (it then looks the same booted directly)."""
    lvl = import_level(directory / "level.gltf").level
    expect(
        lvl.has_sky_chunks,
        f"{directory / 'level.gltf'}: another level leads here, and a level transition "
        f"waits on drawing the arriving level's sky chunks: set the scene's "
        f"`{conventions.SKY_DOME.key} = true`, or model a sky "
        f'(`{conventions.ROLE.key} = "sky"` meshes)',
    )
    return lvl


def verify(checks: dict, r: run.RunResult, imp: Imported) -> list[str]:
    """Problems with the run's last probe against ``checks`` (empty = pass)."""
    last = r.probes[-1]
    out = []
    names = run.player_state_names()
    # the probes whose actor list is the one the names index: not another level's
    here = [p for p in r.probes if p.level == imp.level.level_id]

    def actor(name: str) -> int:
        expect(name in imp.actors, f"{key}: {name!r} is not an actor")
        expect(bool(here), f"{key}: no probe in {name}'s level, {imp.level.level_id}")
        return imp.actors[name]

    def at(vsync: int, probes: list[run.Probe]) -> run.Probe:
        found = [p for p in probes if p.vsync == vsync]
        where = "" if probes is r.probes else f" in level {imp.level.level_id}"
        expect(bool(found), f"{key}: no probe at VSync {vsync}{where} "
               f"(every {run.probe_every(r.frames)})")  # fmt: skip
        return found[0]

    for key, want in checks.items():
        if key == "seen_states":
            seen = {names.get(p.state, str(p.state)) for p in r.probes}
            out += [f"no probe in state {s}" for s in want if s not in seen]
            continue
        if key == "seen_gamestates":
            seen = {game.GAMESTATES.get(p.gamestate, str(p.gamestate)) for p in r.probes}
            out += [f"no probe in gamestate {s}" for s in want if s not in seen]
            continue
        if key == "seen_levels":
            seen = {p.level for p in r.probes}
            out += [f"no probe in level {k}" for k in want if k not in seen]
            continue
        if key == "gone":
            for name in want:
                k = actor(name)
                expect(last.level == imp.level.level_id, f"gone: the run ends in level "
                       f"{last.level}, not {name}'s")  # fmt: skip
                if not last.actor_gone(k):
                    out.append(f"actor {name} is still there")
            continue
        if key == "seen_modes":
            for name, mode in want:
                k = actor(name)
                seen = {p.mode(k) for p in here}
                if mode not in seen:
                    out.append(f"actor {name} never in mode {mode} (seen {sorted(seen)})")
            continue
        if key == "seen_anims":
            for name, anim in want:
                k = actor(name)
                seen = {p.anim(k) for p in here}
                if anim not in seen:
                    out.append(f"actor {name} never playing animation {anim} (seen {sorted(seen)})")
            continue
        if key in ("heard", "silent"):
            for name in want:
                k = actor(name)
                heard = [p.heard(k) for p in here]
                if any(heard) != (key == "heard"):
                    out.append(f"actor {name} was {'heard' if any(heard) else 'never heard'}")
            continue
        if key == "intact":
            for name, vsync in want:
                if at(vsync, here).actor_gone(actor(name)):
                    out.append(f"actor {name} gone by VSync {vsync}")
            continue
        if key == "gone_at":
            for name, vsync in want:
                if not at(vsync, here).actor_gone(actor(name)):
                    out.append(f"actor {name} still there at VSync {vsync}")
            continue
        if key == "stood_at":
            for name, place, vsync in want:
                got, there = at(vsync, here).place(actor(name)), imp.ref(place)
                if max(abs(got[0] - there[0]), abs(got[1] - there[1])) > STOOD_NEAR:
                    out.append(f"actor {name} at {got[:2]} at VSync {vsync}, not by {place}")
            continue
        if key == "health_at":
            for vsync, health in want:
                got = at(vsync, r.probes).health
                if got != health:
                    out.append(f"health {got} at VSync {vsync}, not {health}")
            continue
        if key.endswith("_between"):
            axis = "xyz".index(key[0])
            lo, hi = (imp.coord(v, axis) for v in want)
            got = last.pos[axis]
            if not lo <= got <= hi:
                out.append(f"The player's {key[0]} {got}, not within {want} ({lo}..{hi})")
            continue
        if key == "state":
            got = names.get(last.state, str(last.state))
            ok = got == str(want) if isinstance(want, str) else last.state == want
        elif key == "airborne":
            got = bool(last.airborne)
            ok = got == bool(want)
        elif key == "superflame":
            got = last.superflame > 0
            ok = got == bool(want)
        elif key == "tally":
            got = list(last.tally)
            ok = got == list(want) + [0] * (len(got) - len(want))
        elif key == "sky_chunks":
            got = last.sky_chunks
            if want is True:  # the level's own
                want = len(imp.level.built_sky().chunks)
            ok = got == want
        elif key == "clock":
            got = last.clock // actor_kinds.TICKS_PER_SECOND
            ok = want[0] <= got <= want[1]
        else:
            got = getattr(last, key)
            ok = got == want
        if not ok:
            out.append(f"{key} {got}, not {want}")
    return out
