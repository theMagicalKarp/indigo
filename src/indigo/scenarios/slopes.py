"""Slopes: the player runs up a ramp onto a plateau, on into a slope too steep to
climb, slides back down it and ends standing on the plateau.

    x:  spawn | flat | ramp up RISE over 3 cells | plateau | steep face
"""

from __future__ import annotations

from indigo import run
from indigo.builder import PLAYER_RADIUS, Level
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
RISE = 0x800
CENTRE = 0x10000
RAMP_X0 = CENTRE + 2 * CELL
RAMP_X1 = RAMP_X0 + 3 * CELL
STEEP_X0 = RAMP_X1 + 2 * CELL
# Over one cell: ~39 degrees, between SLOPE_STEEP (0x17, ~32: too steep to
# stand on) and a wall (0x21, ~46).
STEEP = 0xD00
Y0, Y1 = CENTRE - 4 * CELL, CENTRE + 4 * CELL


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    grass = lvl.texture(checker((90, 160, 90), (60, 120, 60)))
    lvl.floor(CENTRE - 4 * CELL, Y0, RAMP_X0, Y1, FLOOR_Z, tile)
    lvl.ramp(RAMP_X0, Y0, RAMP_X1, Y1, FLOOR_Z, FLOOR_Z + RISE, grass)
    lvl.floor(RAMP_X1, Y0, STEEP_X0, Y1, FLOOR_Z + RISE, tile)
    lvl.ramp(STEEP_X0, Y0, STEEP_X0 + CELL, Y1, FLOOR_Z + RISE, FLOOR_Z + RISE + STEEP, grass)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


# Run forward (+x, the spawn point's heading) up the ramp to the foot of the
# steep face (the player stops there, teetering) and jump onto it: it lands on a
# slope too steep to stand on and slides back down.
SCRIPT = [(40, "up", 540), (520, "cross", 4)]
FRAMES = 700


def _slid(r: run.RunResult) -> list[str]:
    top = max(p.pos[2] for p in r.probes)
    if top > FLOOR_Z + RISE + PLAYER_RADIUS + STEEP // 2:
        return [f"The player climbed the steep face (z {top})"]
    if not any(p.pos[0] > STEEP_X0 for p in r.probes):
        return ["The player never got onto the steep face"]
    return []


SCENARIO = Scenario(
    build,
    "a ramp up to a plateau, a face too steep to stand on: the player slides back, ends on top",
    script=SCRIPT,
    frames=FRAMES,
    check=_slid,
    end_z=FLOOR_Z + RISE + PLAYER_RADIUS,
)
