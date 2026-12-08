"""Ground codes: a strip of hazard ground (a trigger region, like the real
levels' water) across the player's run. It runs into the strip, is caught (loses
health), jumps out onto the far side and ends standing there.

    x:  spawn | floor | hazard strip (ground code -> TRIGGER_HAZARD) | floor
"""

from __future__ import annotations

from indigo import run
from indigo.builder import TRIGGER_HAZARD, Level
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
CENTRE = 0x10000
HAZARD_X0 = CENTRE + 3 * CELL
HAZARD_X1 = HAZARD_X0 + CELL
Y0, Y1 = CENTRE - 4 * CELL, CENTRE + 4 * CELL


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    water = lvl.texture(checker((40, 80, 200), (60, 110, 230), cells=8))
    hazard = lvl.trigger(TRIGGER_HAZARD, 0, 0)  # not instant death, hazard kind 0
    lvl.floor(CENTRE - 4 * CELL, Y0, HAZARD_X0, Y1, FLOOR_Z, tile)
    lvl.surface(
        HAZARD_X0, Y0, HAZARD_X1, Y1, lambda x, y: FLOOR_Z, water,
        ((60, 90, 200), (60, 90, 200)), ground_code=hazard,
    )  # fmt: skip
    lvl.floor(HAZARD_X1, Y0, HAZARD_X1 + 6 * CELL, Y1, FLOOR_Z, tile)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


# Run forward (+x) into the strip; once caught, hold Cross and forward to jump out.
SCRIPT = [(40, "up", 560), (260, "cross", 30), (300, "cross", 30), (340, "cross", 30)]


def _caught(r: run.RunResult) -> list[str]:
    first, last = r.probes[0].health, r.probes[-1].health
    out = []
    if last >= first:
        out.append(f"the hazard did not cost health ({first} -> {last})")
    if last < 0:
        out.append("the hazard killed the player")
    if r.probes[-1].pos[0] < HAZARD_X1:
        out.append(f"The player did not get out past the strip (x {r.probes[-1].pos[0]})")
    return out


SCENARIO = Scenario(
    build,
    "a hazard ground strip: the player is caught, loses health, jumps out to the far side",
    script=SCRIPT,
    check=_caught,
)
