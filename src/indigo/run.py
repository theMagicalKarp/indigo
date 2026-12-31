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
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from indigo import config, game
from indigo.binio import FormatError, expect

RAM_BASE = 0x80000000
RAM_SIZE = 0x200000
PROBE_EVERY = 25
GS_GAMEPLAY = 0
ACTOR_SIZE = 0x58  # an actor record
ACTOR_MODE = 0x48  # Actor.mode
ACTOR_ANIM = 0x3C  # Actor.anim
ACTOR_POS = 0x0C
ACTOR_VOICE = 0x54  # Actor.voiceRow: the voice playing its sound
VOICE_ROW_NONE = 0x7F  # none
ACTOR_MODE_DORMANT = 0x80  # and above: despawned
PROBE_ACTORS = 256  # the actors a probe reads the mode of
MAX_SHOTS = 64  # the native build's --shot limit (MAX_SCRIPT)
MAX_PRESSES = 64  # and its --press limit
MAX_FRAMES = 2 * MAX_SHOTS * PROBE_EVERY  # the longest run of a scenario


def parse_script(rows: object, what: str) -> Script:
    """A TOML file's input script: ``[[start VSync, buttons, hold VSyncs], ...]``."""
    try:
        out = [(int(v), str(b), int(h)) for v, b, h in rows]  # ty: ignore[not-iterable]
    except (TypeError, ValueError) as e:
        raise FormatError(f"{what}: script: want [[VSync, buttons, hold VSyncs], ...]") from e
    expect(len(out) <= MAX_PRESSES, f"{what}: a script of {len(out)} presses: at most "
           f"{MAX_PRESSES}")  # fmt: skip
    return out


def probe_every(frames: int) -> int:
    """VSyncs between a run's probes: PROBE_EVERY, doubled until a run this long
    has no more than MAX_SHOTS of them."""
    every = PROBE_EVERY
    while frames > MAX_SHOTS * every:
        every *= 2
    return every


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
TIMEOUT_S = 120  # how long a run may take
MIN_RATE = 60  # or a long one, at this many VSyncs a second: the console's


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
    eggs: int = 0  # g_nTotalEggsRecovered
    food: int = 0  # g_nSparxFoodCount: companion food toward the next 1-up
    level: int = 0  # g_nActiveLevelId
    superflame: int = 0  # g_nSpyroSuperflameTimer: superflame frames left (0: none)
    tally: tuple[int, ...] = (0, 0, 0, 0)  # g_anFlightTargetTally: flight targets taken per class
    clock: int = 0  # g_nFlightTimeRemaining: a flight level's clock, ticks (60 a second)
    sky_chunks: int = 0  # g_nSkyChunkCount: the active sky's chunks
    anims: bytes = b""  # Actor.anim of the level's first PROBE_ACTORS actors
    voices: bytes = b""  # Actor.voiceRow of the same
    places: tuple[tuple[int, int, int], ...] = ()  # Actor.posX/Y/Z of the same

    def actor_gone(self, index: int) -> bool:
        """Whether actor ``index`` of the level's list is despawned (broken,
        collected, killed)."""
        return self.mode(index) >= ACTOR_MODE_DORMANT

    def mode(self, index: int) -> int:
        """Actor ``index``'s ``Actor.mode``."""
        return self._of(self.modes, index)

    def anim(self, index: int) -> int:
        """Actor ``index``'s ``Actor.anim``."""
        return self._of(self.anims, index)

    def heard(self, index: int) -> bool:
        """Whether a voice plays actor ``index``'s sound."""
        return self._of(self.voices, index) != VOICE_ROW_NONE

    def place(self, index: int) -> tuple[int, int, int]:
        """Where actor ``index`` is."""
        return self._of(self.places, index)

    @staticmethod
    def _of[T](values: Sequence[T], index: int) -> T:
        expect(index < len(values), f"actor {index}: only the first {PROBE_ACTORS} are probed")
        return values[index]

    @classmethod
    def read(cls, vsync: int, ram: bytes, syms: dict[str, int]) -> Probe:
        def word(name: str, off: int = 0) -> int:
            return struct.unpack_from("<i", ram, syms[name] - RAM_BASE + off)[0]

        player = "g_anSpyroWorldPosBlock"
        actors = word("g_pActorListBase") & (RAM_SIZE - 1)
        modes = bytes(ram[actors + k * ACTOR_SIZE + ACTOR_MODE] for k in range(PROBE_ACTORS))
        anims = bytes(ram[actors + k * ACTOR_SIZE + ACTOR_ANIM] for k in range(PROBE_ACTORS))
        voices = bytes(ram[actors + k * ACTOR_SIZE + ACTOR_VOICE] for k in range(PROBE_ACTORS))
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
            word("g_nTotalEggsRecovered"),
            word("g_nSparxFoodCount"),
            word("g_nActiveLevelId"),
            word("g_nSpyroSuperflameTimer"),
            tuple(word("g_anFlightTargetTally", 4 * k) for k in range(4)),
            word("g_nFlightTimeRemaining"),
            word("g_nSkyChunkCount"),
            anims,
            voices,
            tuple(
                struct.unpack_from("<3i", ram, actors + k * ACTOR_SIZE + ACTOR_POS)
                for k in range(PROBE_ACTORS)
            ),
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
    cue: Path,
    level_id: int,
    out_dir: Path,
    frames: int = FRAMES,
    script: Script | None = None,
    save: bytes | None = None,
) -> RunResult:
    """Boot ``cue`` straight into ``level_id``, with a fresh game or ``save``'s
    progress (``indigo.save_game``), play ``script`` (default SCRIPT), probe the RAM
    dumps."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("ram*.bin"):
        old.unlink()
    script = SCRIPT if script is None else script
    expect(len(script) <= MAX_PRESSES, f"a script of {len(script)} presses: at most {MAX_PRESSES}")
    every = probe_every(frames)
    shots = list(range(every, frames, every))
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
    if save is not None:
        (out_dir / "start.sav").write_bytes(save)
        cmd += ["--set", f"debug.start.save={out_dir / 'start.sav'}"]
    for vsync, buttons, hold in script:
        cmd += ["--press", f"{vsync}:{buttons}:{hold}"]
    for s in shots:
        cmd += ["--shot", str(s)]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=max(TIMEOUT_S, frames / MIN_RATE)
        )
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
