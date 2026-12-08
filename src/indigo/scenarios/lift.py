"""World-chunk animations: the player starts on a lift, a platform that rises and
sinks forever (chunk vertex keyframes for its detail and LOD meshes, plus a
collision morph of its triangles). It carries the player up to a ledge, where it
steps off and ends standing. The floor round it uses an animated texture
(texture-frames animation).

    x:  floor | lift (LIFT_RISE up and down) | ledge at the lift's top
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
HALF = CELL // 2  # the lift's half width
LEDGE_X0 = CENTRE + HALF
HOLD = 100
Y0, Y1 = CENTRE - 4 * CELL, CENTRE + 4 * CELL


def build() -> Level:
    lvl = Level()
    tile = lvl.animated_texture(
        [checker((150, 150, 150), (110, 110, 110)), checker((110, 110, 110), (150, 150, 150))]
    )
    stone = lvl.texture(checker((170, 150, 120), (130, 110, 90), cells=2))
    platform = lvl.texture(checker((200, 160, 240), (150, 110, 200), cells=2))
    lvl.floor(CENTRE - 4 * CELL, Y0, CENTRE - HALF, Y1, FLOOR_Z, tile)
    lvl.floor(CENTRE - HALF, Y0, LEDGE_X0, CENTRE - HALF, FLOOR_Z, tile)
    lvl.floor(CENTRE - HALF, CENTRE + HALF, LEDGE_X0, Y1, FLOOR_Z, tile)
    lvl.lift(
        CENTRE - HALF, CENTRE - HALF, LEDGE_X0, CENTRE + HALF, FLOOR_Z, FLOOR_Z + RISE, platform
    )
    lvl.box(LEDGE_X0, Y0, LEDGE_X0 + 4 * CELL, Y1, FLOOR_Z, FLOOR_Z + RISE, stone)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


# The lift holds HOLD ticks (a tick a VSync) low, rises over 60, holds HOLD
# high: step off forward (+x) while it is up.
SCRIPT = [(140, "up", 60)]
FRAMES = 500


def _rode(r: run.RunResult) -> list[str]:
    top = FLOOR_Z + RISE + PLAYER_RADIUS
    if not any(abs(p.pos[2] - top) < 64 and p.pos[0] < LEDGE_X0 for p in r.probes):
        return ["The player was never carried up on the lift"]
    if r.probes[-1].pos[0] < LEDGE_X0:
        return [f"The player did not step off onto the ledge (x {r.probes[-1].pos[0]})"]
    return []


SCENARIO = Scenario(
    build,
    "a lift (chunk keyframes + collision morph) carries the player up to a ledge; animated floor",
    script=SCRIPT,
    frames=FRAMES,
    end_z=FLOOR_Z + RISE + PLAYER_RADIUS,
    check=_rode,
)
