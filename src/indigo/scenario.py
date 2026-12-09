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
from pathlib import Path

from indigo import config, game, iso, level, pete
from indigo.binio import FormatError, expect
from indigo.geom import player as geom_player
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


def overlay_bytes(overlays: Path, index: int) -> bytes:
    """Level index ``index``'s overlay."""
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


def write_disc(name: str, sc: Scenario, emulator: Emulator | None, out_dir: Path) -> Path:
    """Write scenario ``sc``'s disc to ``out_dir`` (blank, or with ``emulator``'s
    EXE and overlays); returns its .cue."""
    built = sc.build().build()
    slots = {game.PETE_SLOT: pete.encode(built.pete)}
    for b in [built] + [more().build() for more in sc.more_levels]:
        slot = game.data_slot(b.level_id)
        expect(slot not in slots, f"two levels with id {b.level_id}")
        slots[slot] = level.encode(b.slot)
    if emulator is None:
        cue = iso.write(None, iso.wad(slots), out_dir)
    else:
        exe, overlays = emulator
        full = iso.with_overlays(slots, lambda index: overlay_bytes(overlays, index))
        cue = iso.write(exe_bytes(exe), iso.wad(full), out_dir)
    (out_dir / "scenario.json").write_text(
        json.dumps(
            {"scenario": name, "level_id": built.level_id, "spawn": built.slot.archive.spawn.pos}
        )
        + "\n"
    )
    return cue


def verdict(r: RunResult, end_z: int) -> list[str]:
    """Problems with a scenario run (empty = it passed): ``end_z`` is the height
    the player's centre must end at, standing."""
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
        problems = verdict(r, sc.end_height(meta["spawn"][2])) + frame_problems(r)
        if sc.check and r.ram:
            problems += sc.check(r)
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
