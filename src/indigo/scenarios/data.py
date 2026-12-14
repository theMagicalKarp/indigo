"""Asset-backed scenarios: ``assets/levels/<name>/`` holds the level's
glTF scene (``level.gltf``) and ``scenario.toml``, the run that plays it:

    what = "one line for the report"
    frames = 500                  # VSyncs to run (default run.FRAMES)
    script = [[40, "up", 285]]    # (start VSync, buttons, hold VSyncs); default run.SCRIPT
    end_z = "Ledge.top"           # the floor the player ends standing on; default the spawn's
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
(``g_nTotalDragonsRescued``), ``vis_zone`` (ints),
``state`` (a ``SPYRO_ST_*`` name or number), ``airborne`` (bool),
``x_between`` / ``y_between`` / ``z_between`` (inclusive [low, high] on the
player's centre); ``seen_states`` (names) each some probe's state;
``seen_gamestates`` (``GS_*`` names, ``"DRAGON_RESCUE"``) each some probe's gamestate;
``gone`` (actor names) each despawned by the end: broken, collected, killed;
``intact`` ([actor name, VSync] pairs) each still there at that VSync's probe.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from functools import cache
from pathlib import Path

from indigo import game, run
from indigo.binio import FormatError, expect
from indigo.builder import PLAYER_RADIUS, Level
from indigo.gltf_import import Imported, import_level
from indigo.scenarios import Scenario

KEYS = {"what", "frames", "script", "end_z", "check"}
CHECKS = {"gems", "health", "lives", "key", "rescued", "vis_zone", "state", "airborne"}
CHECKS |= {"seen_states", "seen_gamestates", "gone", "intact"} | {f"{a}_between" for a in "xyz"}


def load(directory: Path) -> Scenario:
    """The scenario ``directory`` describes (its ``scenario.toml``; without
    one, the defaults)."""
    path = directory / "scenario.toml"
    try:
        doc = tomllib.loads(path.read_text()) if path.is_file() else {}
    except tomllib.TOMLDecodeError as e:
        raise FormatError(f"{path}: {e}") from e
    unknown = sorted(set(doc) - KEYS)
    expect(not unknown, f"{path}: unknown keys {unknown}")
    checks = dict(doc.get("check", {}))
    unknown = sorted(set(checks) - CHECKS)
    expect(not unknown, f"{path}: unknown checks {unknown}")
    scene = directory / "level.gltf"
    imported = cache(lambda: import_level(scene))

    def build() -> Level:
        return import_level(scene).level

    end_z = doc.get("end_z")
    end: int | Callable[[], int] | None = None
    if isinstance(end_z, str):
        end = lambda: imported().coord(end_z, 2) + PLAYER_RADIUS  # noqa: E731
    elif end_z is not None:
        end = int(end_z)
    script = doc.get("script")
    return Scenario(
        build,
        str(doc.get("what", directory.name)),
        script=[(int(v), str(b), int(h)) for v, b, h in script] if script is not None else None,
        frames=int(doc.get("frames", run.FRAMES)),
        end_z=end,
        check=(lambda r: verify(checks, r, imported())) if checks else None,
        source=directory,
    )


def verify(checks: dict, r: run.RunResult, imp: Imported) -> list[str]:
    """Problems with the run's last probe against ``checks`` (empty = pass)."""
    last = r.probes[-1]
    out = []
    names = run.player_state_names()
    for key, want in checks.items():
        if key == "seen_states":
            seen = {names.get(p.state, str(p.state)) for p in r.probes}
            out += [f"no probe in state {s}" for s in want if s not in seen]
            continue
        if key == "seen_gamestates":
            seen = {game.GAMESTATES.get(p.gamestate, str(p.gamestate)) for p in r.probes}
            out += [f"no probe in gamestate {s}" for s in want if s not in seen]
            continue
        if key == "gone":
            for name in want:
                expect(name in imp.actors, f"gone: {name!r} is not an actor")
                if not last.actor_gone(imp.actors[name]):
                    out.append(f"actor {name} is still there")
            continue
        if key == "intact":
            at = {p.vsync: p for p in r.probes}
            for name, vsync in want:
                expect(name in imp.actors, f"intact: {name!r} is not an actor")
                expect(vsync in at, f"intact: no probe at VSync {vsync} (every {run.PROBE_EVERY})")
                if at[vsync].actor_gone(imp.actors[name]):
                    out.append(f"actor {name} gone by VSync {vsync}")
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
        else:
            got = getattr(last, key)
            ok = got == want
        if not ok:
            out.append(f"{key} {got}, not {want}")
    return out
