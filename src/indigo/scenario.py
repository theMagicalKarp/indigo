"""``indigo disc`` / ``indigo check``: build a scenario's synthetic disc and play it.

A scenario (``synth.scenarios``) is a builder script for one level. Its disc
holds only what the direct boot reads: ``pete`` (slot 8), the host level's
overlay (``--overlays``, ``indigo.config``) and the scenario's data slot, plus
the EXE (``--exe``). Nothing comes from the original disc. A blank disc has
zeros where the EXE and overlays go (``fill`` writes them in later), so it
carries nothing but indigo's own data.

``check`` boots the disc headless and deterministic straight into the level,
plays ``run.SCRIPT`` (jump, glide, run, charge, flame, turn) and passes when
the level reached gameplay, the run neither crashed nor hung, it ends in
gameplay and the player ends standing on the floor it spawned on. Screenshots and
RAM dumps stay in the output directory.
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


def default_exe() -> Path:
    return config.resolve("exe")


def default_overlays() -> Path:
    return config.resolve("overlays")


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


def exe_bytes(exe: Path | None) -> bytes:
    """The EXE input, or (None) zeros the size of open-spyro's."""
    if exe is None:
        return bytes(game.EXE_SIZE)
    data = _need(exe, "the --exe input")
    if geom_player.frame_counts(data) != list(game.PLAYER_ANIM_FRAMES):
        sys.exit(f"indigo: {exe}: player animation frame counts differ from game.py's")
    return data


def overlay_bytes(overlays: Path | None, index: int) -> bytes:
    """Level index ``index``'s overlay, or (None) zeros the size of open-spyro's."""
    if overlays is None:
        return bytes(game.OVERLAY_SIZES[index])
    return overlay_file(overlays, index).read_bytes()


def build_disc(name: str, exe: Path | None, overlays: Path | None, out_dir: Path) -> Path:
    """Write the scenario's disc to ``out_dir`` (blank where ``exe`` / ``overlays``
    are None); returns its .cue."""
    scenarios = scenarios_or_exit()
    if name not in scenarios:
        sys.exit(f"indigo: unknown scenario {name!r}; known: {', '.join(scenarios)}")
    return write_disc(name, scenarios[name], exe, overlays, out_dir)


def scenarios_or_exit() -> dict[str, Scenario]:
    """Every scenario level, or exit with why one does not load."""
    try:
        return registry()
    except FormatError as e:
        sys.exit(f"indigo: {e}")


def write_disc(
    name: str, sc: Scenario, exe: Path | None, overlays: Path | None, out_dir: Path
) -> Path:
    """Write scenario ``sc``'s disc to ``out_dir`` (blank where ``exe`` /
    ``overlays`` are None); returns its .cue."""
    exe_data = exe_bytes(exe)
    built = sc.build().build()
    slots = {game.PETE_SLOT: pete.encode(built.pete)}
    for b in [built] + [more().build() for more in sc.more_levels]:
        slot = game.data_slot(b.level_id)
        expect(slot not in slots, f"two levels with id {b.level_id}")
        slots[slot - 1] = overlay_bytes(overlays, game.level_index(b.level_id))
        slots[slot] = level.encode(b.slot)
    cue = iso.write(exe_data, iso.wad(slots), out_dir)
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


def check(names: list[str], exe: Path, overlays: Path) -> None:
    player_strip()
    failed = []
    scenarios = scenarios_or_exit()
    for name in names or list(scenarios):
        out = out_root() / name
        cue = build_disc(name, exe, overlays, out)
        meta = json.loads((out / "scenario.json").read_text())
        sc = scenarios[name]
        r = run_level(cue, meta["level_id"], out, sc.frames, sc.script)
        problems = verdict(r, sc.end_height(meta["spawn"][2]))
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
