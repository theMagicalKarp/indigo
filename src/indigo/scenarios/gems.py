"""Gems: one of each value lies along the player's run; it
collects them all.

The gem actors are level data in the runtime archive (types 83..87, models
resident in ``pete``); the host overlay's pickup code settles them onto the
ground, spins them and collects them on contact.
"""

from __future__ import annotations

from indigo import run
from indigo.builder import Level
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
CENTRE = 0x10000
VALUES = (1, 2, 5, 10, 25)
SPACING = 0x1000


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    lvl.floor(
        CENTRE - 4 * CELL, CENTRE - 4 * CELL, CENTRE + 8 * CELL, CENTRE + 4 * CELL, FLOOR_Z, tile
    )
    for k, v in enumerate(VALUES):
        lvl.gem(CENTRE + (k + 2) * SPACING, CENTRE, FLOOR_Z, v)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


SCRIPT = [(40, "up", 380)]
FRAMES = 500


def _collected(r: run.RunResult) -> list[str]:
    got = r.probes[-1].gems
    return [] if got == sum(VALUES) else [f"collected {got} gems' worth, not {sum(VALUES)}"]


SCENARIO = Scenario(
    build,
    "gems worth 1, 2, 5, 10 and 25 on the player's run: all collected",
    script=SCRIPT,
    frames=FRAMES,
    check=_collected,
)
