"""``indigo disc`` / ``indigo check``: build a scenario's synthetic disc and play it.

A scenario (``synth.scenarios``) is a builder script for one level. Its disc
holds only what the direct boot reads: ``pete`` (slot 8) and the scenario's
data slot. Nothing comes from the original disc. That is a blank disc: no EXE
and empty overlay slots, so it carries nothing but indigo's own data, and the
native build (which carries the game's code and data) plays it as is. An
emulator disc also carries open-spyro's EXE and each level's overlay (the
``exe`` and ``overlays`` inputs, ``indigo.config``), laid out for their sizes.

``check`` boots the disc headless and deterministic straight into the level,
plays ``run.SCRIPT`` (jump, glide, run, charge, flame, turn) and passes when
the level reached gameplay, the run neither crashed nor hung, it ends in
gameplay and the player ends standing on the floor it spawned on, and the native
build's player animation frame counts are the ones the level data was built
with (``game.PLAYER_ANIM_FRAMES``). Screenshots and RAM dumps stay in the
output directory.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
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
)
from indigo.binio import FormatError, expect
from indigo.builder import Built, Level
from indigo.geom import player as geom_player
from indigo.gltf_import import import_gltf
from indigo.run import GS_GAMEPLAY, RunResult, player_state_names, run_level
from indigo.scenarios import Scenario, registry

GROUND_SLACK = 64  # world units the player's final height may differ from the spawn height


Emulator = tuple[Path, Path]  # the exe and overlays inputs


def emulator_inputs(blank: bool = False) -> Emulator | None:
    """The exe and overlays inputs, or None (blank discs) if neither is set
    or ``blank``; exits if only one is."""
    if blank:
        return None
    exe, overlays = config.optional("exe"), config.optional("overlays")
    if exe is None and overlays is None:
        return None
    return config.resolve("exe"), config.resolve("overlays")


def out_root() -> Path:
    return config.build_dir() / "disc"


def overlay_file(overlays: Path, index: int) -> Path:
    """Level index ``index``'s overlay in ``overlays``: ``level_<index>_<name>.ovl``."""
    found = sorted(overlays.glob(f"level_{index}_*.ovl"))
    if len(found) != 1:
        sys.exit(
            f"indigo: want one overlay for level index {index} in {overlays} "
            f"(the --overlays input), found {len(found)}"
        )
    return found[0]


def _need(path: Path, hint: str) -> bytes:
    if not path.is_file():
        sys.exit(f"indigo: {path} missing ({hint})")
    return path.read_bytes()


def exe_bytes(exe: Path) -> bytes:
    data = _need(exe, "the --exe input")
    if data[:8] != b"PS-X EXE":
        sys.exit(f"indigo: {exe}: not a PS-X EXE (the --exe input)")
    if geom_player.exe_frame_counts(data) != list(game.PLAYER_ANIM_FRAMES):
        sys.exit(f"indigo: {exe}: player animation frame counts differ from game.py's")
    return data


def overlay_bytes(overlays: Path, index: int | None) -> bytes:
    """Level index ``index``'s overlay, or the credits' (None)."""
    if index is None:
        return _need(overlays / "credits.ovl", "the --overlays input: the credits' overlay")
    return overlay_file(overlays, index).read_bytes()


def build_disc(name: str, emulator: Emulator | None, out_dir: Path) -> Path:
    """Write the scenario's disc to ``out_dir`` (blank, or with ``emulator``'s
    EXE and overlays); returns its .cue."""
    scenarios = scenarios_or_exit()
    if name not in scenarios:
        sys.exit(f"indigo: unknown scenario {name!r}; known: {', '.join(scenarios)}")
    return write_disc(name, scenarios[name], emulator, out_dir)


def scenarios_or_exit() -> dict[str, Scenario]:
    """Every scenario level, or exit with why one does not load."""
    try:
        return registry()
    except FormatError as e:
        sys.exit(f"indigo: {e}")


def way_stations(levels: list[Built]) -> list[Built]:
    """A level for each of ``stops``."""
    return [way_station(k).build() for k in stops(levels)]


def stops(levels: list[Built]) -> list[int]:
    """The id of every level a balloonist could fly to that a disc of
    ``levels`` lacks, where the game would hang: once goals or level 60's
    balloonist unlock them, any hub, and from level 30 an egg thief's level."""
    if not any(_is_balloonist(a.type) for b in levels for a in b.slot.archive.actors):
        return []
    carried = {b.level_id for b in levels}
    return [k for k in (*actor_kinds.HUBS, *actor_kinds.HINT_LEVELS) if k not in carried]


def _is_balloonist(actor_type: int) -> bool:
    return actor_type - actor_kinds.BALLOONIST in range(len(actor_kinds.HUBS))


def way_station(level_id: int) -> Level:
    """The ``way_station`` scene as level ``level_id``: with its hub's own
    balloonist, or none where no overlay runs one."""
    directory = assets.level_dir("way_station")
    g = gltf.load(directory / "level.gltf")
    for n in g.nodes:
        if n.extras.get(conventions.TYPE.key) == actor_kinds.BALLOONIST:
            if level_id in actor_kinds.HUBS:
                n.extras[conventions.TYPE.key] += actor_kinds.HUBS.index(level_id)
            else:
                n.extras.clear()
    return import_gltf(g, level_id, directory).level


def _ending_slots(name: str, e: ending.Ending, levels: list[Built]) -> dict[int, bytes]:
    """The slots of what the disc's warlord or vault timer goes on to."""
    types = {a.type for b in levels for a in b.slot.archive.actors}
    ids = {b.level_id for b in levels}
    warlord, loot = actor_kinds.WARLORD in types, actor_kinds.VAULT_TIMER in types
    expect(warlord or loot, f"{name}: an ending, but nothing that starts one: place the "
           f"warlord (type {actor_kinds.WARLORD}) or a vault timer "
           f"({actor_kinds.VAULT_TIMER})")  # fmt: skip
    for plays, hub in ((warlord, ending.WARLORD_HUB), (loot, ending.LOOT_HUB)):
        expect(not plays or hub in ids, f"{name}: the credits return to level {hub}, which the "
               "disc does not carry (scenario.toml levels)")  # fmt: skip
    return ending.slots(e, warlord=warlord, loot=loot)


def write_disc(name: str, sc: Scenario, emulator: Emulator | None, out_dir: Path) -> Path:
    """Write scenario ``sc``'s disc to ``out_dir`` (blank, or with ``emulator``'s
    EXE and overlays); returns its .cue."""
    lvls = [sc.build()] + [more() for more in sc.more_levels]
    # a portal shows its destination's sky, when the disc carries it
    skies = {lv.level_id: lv.built_sky() for lv in lvls if lv.has_sky_chunks}
    for lv in lvls:
        lv.destination_skies = skies
    levels = [lv.build() for lv in lvls]
    levels += way_stations(levels)
    built = levels[0]
    slots = {game.PETE_SLOT: pete.encode(built.pete)}
    for b in levels:
        slot = game.data_slot(b.level_id)
        expect(slot not in slots, f"two levels with id {b.level_id}")
        slots[slot] = level.encode(b.slot)
    for b in levels:
        hub = b.level_id // 10 * 10
        exits = any(a.type == actor_kinds.LEVEL_EXIT for a in b.slot.archive.actors)
        expect(not exits or game.data_slot(hub) in slots,
               f"{name}: level {b.level_id}'s exit returns to level {hub}, which the disc does "
               "not carry (scenario.toml levels)")  # fmt: skip
    ports = {b.level_id for b in levels if any(a.type == actor_kinds.BALLOON
                                                for a in b.slot.archive.actors)}  # fmt: skip
    for b in levels:
        for a in b.slot.archive.actors:
            if not _is_balloonist(a.type):
                continue
            for hub in actor_kinds.balloon_flights(b.level_id):
                expect(game.data_slot(hub) not in slots or hub in ports,
                       f"{name}: level {b.level_id}'s balloonist flies to level {hub}, which "
                       "places no balloon: a level a flight lands in is placed by its spawn only "
                       "with one")  # fmt: skip
    if sc.ending is not None:
        slots |= _ending_slots(name, sc.ending(), levels)
    if emulator is None:
        cue = iso.write(None, iso.wad(slots), out_dir)
    else:
        exe, overlays = emulator
        full = iso.with_overlays(slots, lambda index: overlay_bytes(overlays, index))
        cue = iso.write(exe_bytes(exe), iso.wad(full), out_dir)
    (out_dir / "scenario.json").write_text(
        json.dumps(
            {
                "scenario": name,
                "level_id": built.level_id,
                "spawn": built.slot.archive.spawn.pos,
                "spawns": {b.level_id: b.slot.archive.spawn.pos for b in levels},
                "used": {
                    b.level_id: budget.used(b, slots[game.data_slot(b.level_id)]) for b in levels
                },
                "holds": {
                    b.level_id: quota.count(b.level_id, b.slot.archive.actors) for b in levels
                },
            }
        )
        + "\n"
    )
    return cue


FLYING = frozenset({"FLY", "FLY_CLIMB", "FLY_DIVE"})  # SPYRO_ST_* of a flying player


def verdict(r: RunResult, end_z: int, flight: bool = False) -> list[str]:
    """Problems with a scenario run (empty = it passed): ``end_z`` is the height
    the player's centre must end at, standing (in a ``flight`` level, or
    flying anywhere)."""
    out = []
    if r.timed_out:
        out.append("hung (timeout)")
    elif r.returncode != 0:
        out.append(f"crashed: exit code {r.returncode} after {r.frames} VSyncs")
    if r.in_play is None:
        out.append("never reached gameplay")
    last = r.probes[-1] if r.probes else None
    if last is None:
        out.append("no RAM dump at the end of the run")
        return out
    if last.gamestate != GS_GAMEPLAY:
        out.append(f"ended in gamestate {last.gamestate} at VSync {last.vsync}, not gameplay")
    names = player_state_names()
    if flight and names.get(last.state) in FLYING:
        return out
    if last.airborne or abs(last.pos[2] - end_z) > GROUND_SLACK:
        state = names.get(last.state, str(last.state))
        out.append(
            f"player not standing on the floor at VSync {last.vsync}: z {last.pos[2]} "
            f"(floor + radius {end_z}), state {state}, airborne {last.airborne}"
        )
    return out


def player_strip() -> None:
    """Write the player asset's per-action review strip next to the discs."""
    from indigo import player_asset

    s = player_asset.load(game.PLAYER_ANIM_FRAMES)
    if s is None:
        return
    out = out_root() / "player-actions.png"
    shown = player_asset.strip(s, out)
    print(f"indigo: the player's actions ({', '.join(shown)}): {out}")


def frame_problems(r: RunResult) -> list[str]:
    """The native build's player animation frame counts (from the run's RAM)
    against the ones the level data was built with."""
    if not r.ram:
        return []
    got = geom_player.frame_counts(r.ram)
    if got == list(game.PLAYER_ANIM_FRAMES):
        return []
    diff = [k for k, (a, b) in enumerate(zip(got, game.PLAYER_ANIM_FRAMES, strict=True)) if a != b]
    return [
        f"the native build's player animation frame counts differ from game.py's "
        f"(animation ids {diff}): update game.PLAYER_ANIM_FRAMES"
    ]


def checked(check: Callable[[RunResult], list[str]], r: RunResult) -> list[str]:
    """``check``'s problems with a run; one that cannot be made (no probe at its VSync,
    no such actor, a value of the wrong kind) is the run's failure, not the end of the
    others."""
    try:
        return check(r)
    except FormatError as e:
        return [str(e)]
    except (ValueError, TypeError, LookupError) as e:
        return [f"a check could not be made: {type(e).__name__}: {e}"]


def check(names: list[str]) -> None:
    """Build each scenario's blank disc and play it in the native build."""
    player_strip()
    failed = []
    scenarios = scenarios_or_exit()
    for name in names or list(scenarios):
        out = out_root() / name
        cue = build_disc(name, None, out)
        meta = json.loads((out / "scenario.json").read_text())
        sc = scenarios[name]
        r = run_level(cue, meta["level_id"], out, sc.frames, sc.script)
        flight = meta["level_id"] in game.FLIGHT_LEVELS
        problems = verdict(r, sc.end_height(meta["spawn"][2]), flight) + frame_problems(r)
        if sc.check and r.ram:
            problems += checked(sc.check, r)
        state_names = player_state_names()
        print(f"== {name}: {'PASS' if not problems else 'FAIL'} ({sc.what})")
        print(f"   in play at VSync {r.in_play}, ran {r.frames} VSyncs; output {out}")
        for p in r.probes:
            print(f"   {p.describe(state_names)} health {p.health} gems {p.gems}")
        for msg in problems:
            print(f"   FAIL: {msg}")
        if problems:
            tail = [ln for ln in r.log.splitlines() if "native:" in ln or "rror" in ln][-12:]
            for ln in tail:
                print(f"   | {ln}")
            failed.append(name)
    if failed:
        sys.exit(f"indigo check: {len(failed)} scenario(s) FAILED: {', '.join(failed)}")
