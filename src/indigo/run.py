"""Scripted headless native runs of a level, and the game state they end in.

A run boots straight into the level (``debug.start.direct``) under
``--deterministic --headless --fast``, plays a fixed input script (idle, run,
jump, glide, flame) and dumps main RAM (``--ram-dump``) every ``PROBE_EVERY``
VSyncs. ``Probe`` reads the game state the scenario checks need out of a
dump through the symbol files.
"""

from __future__ import annotations

import re
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from indigo import config, game
from indigo.binio import expect

RAM_BASE = 0x80000000
RAM_SIZE = 0x200000
PROBE_EVERY = 25
GS_GAMEPLAY = 0
ACTOR_SIZE = 0x58  # an actor record
ACTOR_MODE = 0x48  # Actor.mode
ACTOR_MODE_DORMANT = 0x80  # and above: despawned
PROBE_ACTORS = 64  # the actors a probe reads the mode of

Script = list[tuple[int, str, int]]  # (VSync, buttons, hold VSyncs)

# The input script: (VSync, buttons, hold). Jump and glide in place, run (back,
# away from the spawn point's view, which in level 10 faces a statue),
# charge, flame, turn.
SCRIPT: Script = [
    (60, "cross", 4),
    (78, "cross", 40),
    (160, "down", 140),
    (330, "square", 40),
    (420, "circle", 20),
    (470, "left", 60),
]
FRAMES = 700
TIMEOUT_S = 120


def player_state_names() -> dict[int, str]:
    return dict(game.PLAYER_STATES)


@dataclass
class Probe:
    vsync: int
    gamestate: int
    pos: tuple[int, int, int]
    state: int
    airborne: int
    health: int
    gems: int  # g_nTotalTreasureCollected
    vis_zone: int  # g_nCameraVisZone (-1: none, every chunk drawn)
    drawn: bytes  # g_abWorldChunkDrawn: per world chunk, drawn this frame
    lives: int  # g_nExtraLives
    key: int  # g_nLevelKeyState: 0 none, 1 carried, 2 its chest opened, 3 reward taken
    modes: bytes  # Actor.mode of the level's first PROBE_ACTORS actors
    rescued: int = 0  # g_nTotalDragonsRescued

    def actor_gone(self, index: int) -> bool:
        """Whether actor ``index`` of the level's list is despawned (broken,
        collected, killed)."""
        expect(index < len(self.modes), f"actor {index}: only the first {PROBE_ACTORS} are probed")
        return self.modes[index] >= ACTOR_MODE_DORMANT

    @classmethod
    def read(cls, vsync: int, ram: bytes, syms: dict[str, int]) -> Probe:
        def word(name: str, off: int = 0) -> int:
            return struct.unpack_from("<i", ram, syms[name] - RAM_BASE + off)[0]

        player = "g_anSpyroWorldPosBlock"
        actors = word("g_pActorListBase") & (RAM_SIZE - 1)
        modes = bytes(ram[actors + k * ACTOR_SIZE + ACTOR_MODE] for k in range(PROBE_ACTORS))
        return cls(
            vsync,
            word("g_nGamestate"),
            (word(player, 0), word(player, 4), word(player, 8)),
            word(player, 0x78),
            word(player, 0x9C),
            word(player, 0x164),
            word("g_nTotalTreasureCollected"),
            word("g_nCameraVisZone"),
            ram[syms["g_abWorldChunkDrawn"] - RAM_BASE :][:0x100],
            word("g_nExtraLives"),
            word("g_nLevelKeyState"),
            modes,
            word("g_nTotalDragonsRescued"),
        )

    def describe(self, names: dict[int, str]) -> str:
        x, y, z = self.pos
        st = names.get(self.state, str(self.state))
        return f"VSync {self.vsync:4d}: gs {self.gamestate} pos ({x}, {y}, {z}) {st}"


@dataclass
class RunResult:
    returncode: int
    frames: int  # VSyncs run
    in_play: int | None  # VSync the level was in play at
    probes: list[Probe] = field(default_factory=list)
    log: str = ""
    timed_out: bool = False
    ram: bytes = b""  # the final RAM dump (empty if the run made none)
    syms: dict[str, int] = field(default_factory=dict)

    def word(self, addr: int | str, off: int = 0, fmt: str = "<i") -> int:
        """A value in the final RAM dump at a symbol or PS1 address."""
        a = self.syms[addr] if isinstance(addr, str) else addr
        return struct.unpack_from(fmt, self.ram, (a & 0x1FFFFF) + off)[0]

    @property
    def crashed(self) -> bool:
        return self.timed_out or self.returncode != 0


def binary() -> Path:
    return config.resolve("native")


def run_level(
    cue: Path, level_id: int, out_dir: Path, frames: int = FRAMES, script: Script | None = None
) -> RunResult:
    """Boot ``cue`` straight into ``level_id``, play ``script`` (default SCRIPT),
    probe the RAM dumps."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("ram*.bin"):
        old.unlink()
    shots = list(range(PROBE_EVERY, frames, PROBE_EVERY))
    cmd = [
        str(binary()),
        "--no-config",
        "--disc",
        str(cue),
        "--set",
        f"debug.start.level={level_id}",
        "--set",
        "debug.start.direct=true",
        "--headless",
        "--deterministic",
        "--fast",
        "--frames",
        str(frames),
        "--screenshot",
        str(out_dir / "vram.bmp"),
        "--capture",
        str(out_dir / "capture.bmp"),
        "--ram-dump",
        str(out_dir / "ram.bin"),
    ]
    for vsync, buttons, hold in SCRIPT if script is None else script:
        cmd += ["--press", f"{vsync}:{buttons}:{hold}"]
    for s in shots:
        cmd += ["--shot", str(s)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S)
        log, rc, timed_out = proc.stdout + proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as e:
        out = e.stdout or b""
        err = e.stderr or b""
        log = (out if isinstance(out, str) else out.decode(errors="replace")) + (
            err if isinstance(err, str) else err.decode(errors="replace")
        )
        rc, timed_out = -1, True
    (out_dir / "log.txt").write_text(log)
    m = re.search(r"in play at VSync (\d+)", log)
    ran = re.search(r"exit \d+ after (\d+) frames", log)
    result = RunResult(rc, int(ran[1]) if ran else 0, int(m[1]) if m else None, log=log)
    result.timed_out = timed_out
    syms = result.syms = dict(game.SYMBOLS)
    dumps = [(s, out_dir / f"ram-{s}.bin") for s in shots] + [(frames, out_dir / "ram.bin")]
    for vsync, path in dumps:
        if path.is_file() and path.stat().st_size == RAM_SIZE:
            ram = path.read_bytes()
            result.probes.append(Probe.read(vsync, ram, syms))
            if vsync == frames:
                result.ram = ram
    return result
