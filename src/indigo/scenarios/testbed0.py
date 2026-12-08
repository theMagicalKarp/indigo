"""Testbed 0: a flat checkered floor, the player in the middle.
Hosted by level 10's overlay."""

from __future__ import annotations

from indigo.builder import Level
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
HALF = 8 * CELL  # the floor reaches this far from the spawn point each way
CENTRE = 0x10000


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    lo, hi = CENTRE - HALF, CENTRE + HALF
    lvl.floor(lo, lo, hi, hi, FLOOR_Z, tile)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


SCENARIO = Scenario(build, "flat checkered floor; the player and HUD")
