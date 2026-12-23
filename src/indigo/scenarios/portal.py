"""Portal: a portal in front of the player leads to a second synthetic level
(hosted by level 11's overlay). The player runs into it, its guide actor flies
it through, the level transition streams the second level in from the disc
and it ends standing in it. The second level's sky is a dome with a band of
cloud over it, modelled (one triangle, too wide for a sky chunk: cut to fit);
the portal shows it as the player goes through.

The first level is hosted by level 10's overlay, the second by level 11's:
the disc carries both overlays and both data slots.
"""

from __future__ import annotations

from indigo import run
from indigo.builder import PLAYER_RADIUS, STONE_HILL, Level
from indigo.geom.collision import CELL
from indigo.geom.sky import SkyTri
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
CENTRE = 0x10000
PORTAL_X = CENTRE + 2 * CELL
HALF = 0x7C0  # the ring's half width (a triangle spans at most 4080 units)
RING_H = CELL * 3 // 4
DEST_Z = 0x2000  # the second level's floor


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    swirl = lvl.texture(checker((240, 200, 60), (200, 120, 240), cells=8))
    lo, hi = CENTRE - 4 * CELL, CENTRE + 4 * CELL
    lvl.floor(lo, lo, hi, hi, FLOOR_Z, tile)
    # the portal: a square ring standing on the floor across the player's path,
    # facing it (-x); its opening is the trigger region
    top = FLOOR_Z + RING_H
    ring = [
        (PORTAL_X, CENTRE - HALF, FLOOR_Z),
        (PORTAL_X, CENTRE - HALF, top),
        (PORTAL_X, CENTRE + HALF, top),
        (PORTAL_X, CENTRE + HALF, FLOOR_Z),
    ]
    mid = FLOOR_Z + RING_H // 2
    code = lvl.portal(
        ring, (-4096, 0, 0), STONE_HILL,
        through=((PORTAL_X - 0x800, CENTRE, mid), (PORTAL_X + 0x800, CENTRE, mid)),
        sky_color=(200, 120, 60),
    )  # fmt: skip
    a, b, c, d = ring
    # the opening, both faces (the player and the camera reach it from the front)
    lvl.quad((d, c, b, a), swirl, (240, 200, 60), ground_code=code)
    lvl.quad((a, b, c, d), swirl, (200, 120, 240), ground_code=code)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


def destination() -> Level:
    lvl = Level(level_id=STONE_HILL, sky_color=(200, 120, 60), sky_dome=True)
    grass = lvl.texture(checker((90, 170, 90), (60, 130, 60)))
    lo, hi = CENTRE - 6 * CELL, CENTRE + 6 * CELL
    lvl.floor(lo, lo, hi, hi, DEST_Z, grass)
    cloud, edge = (250, 240, 230), (200, 120, 60)
    lvl.sky_mesh("cloud", [SkyTri(((1, -1, 0.2), (1, 1, 0.2), (1, 0, 1)), (edge, edge, cloud))])
    lvl.spawn_on(CENTRE, CENTRE, DEST_Z)
    return lvl


SCRIPT = [(40, "up", 160)]
FRAMES = 1200


def _arrived(r: run.RunResult) -> list[str]:
    got = r.word("g_nActiveLevelId")
    return [] if got == STONE_HILL else [f"ended in level {got}, not {STONE_HILL}"]


SCENARIO = Scenario(
    build,
    "a portal into a second synthetic level (level 11's overlay): the player lands in it",
    script=SCRIPT,
    frames=FRAMES,
    end_z=DEST_Z + PLAYER_RADIUS,
    check=_arrived,
    more_levels=[destination],
)
