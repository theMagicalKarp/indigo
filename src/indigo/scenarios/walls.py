"""Walls and ledges: the player jumps onto a ledge, runs on into a wall too tall to
jump and ends standing on the ledge, stopped by the wall.

    x:  spawn | floor | ledge (LEDGE high) ... | wall (WALL high)
"""

from __future__ import annotations

from indigo import run
from indigo.builder import PLAYER_RADIUS, Level
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
LEDGE = 0x180  # below the player's jump (~0x240 at its top)
WALL = 0x1000
CENTRE = 0x10000
LEDGE_X0 = CENTRE + 3 * CELL
WALL_X = LEDGE_X0 + 3 * CELL
Y0, Y1 = CENTRE - 4 * CELL, CENTRE + 4 * CELL


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    stone = lvl.texture(checker((170, 150, 120), (130, 110, 90), cells=2))
    lvl.floor(CENTRE - 4 * CELL, Y0, LEDGE_X0, Y1, FLOOR_Z, tile)
    lvl.box(LEDGE_X0, Y0, WALL_X, Y1, FLOOR_Z, FLOOR_Z + LEDGE, stone)
    # the wall: its face towards the spawn point (-x), standing on the ledge
    lvl.wall((WALL_X, Y1), (WALL_X, Y0), FLOOR_Z + LEDGE, FLOOR_Z + LEDGE + WALL, stone)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


# Run forward (+x), jump onto the ledge on the way, keep running into the wall,
# then jump against it.
SCRIPT = [(40, "up", 500), (200, "cross", 10), (480, "cross", 10)]


def _stopped(r: run.RunResult) -> list[str]:
    reach = max(p.pos[0] for p in r.probes)
    if reach > WALL_X - PLAYER_RADIUS // 2:
        return [f"The player went through the wall (x {reach}, wall at {WALL_X})"]
    if reach < WALL_X - 2 * PLAYER_RADIUS:
        return [f"The player never reached the wall (x {reach}, wall at {WALL_X})"]
    return []


SCENARIO = Scenario(
    build,
    "a ledge to jump onto, a wall to run into: the player ends on the ledge, against the wall",
    script=SCRIPT,
    end_z=FLOOR_Z + LEDGE + PLAYER_RADIUS,
    check=_stopped,
)
