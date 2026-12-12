"""Vis zones: two rooms joined by a doorway. Room A (zone 0) sees both rooms;
room B (zone 1) sees only itself. The player runs from A through the doorway deep
into B: the camera's zone (the vis-zone byte of the collision triangle below
it) switches to 1 and room A's chunks stop being drawn.

    x:  room A (zone 0) | wall with a doorway | room B (zone 1)
"""

from __future__ import annotations

from indigo import run
from indigo.builder import Level
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

FLOOR_Z = 0x1000
CENTRE = 0x10000
WALL_X = CENTRE + 3 * CELL
DOOR = CELL // 2  # half the doorway's width
Y0, Y1 = CENTRE - 4 * CELL, CENTRE + 4 * CELL
WALL_H = 0x1000


def build() -> Level:
    lvl = Level()
    a = lvl.texture(checker((170, 140, 110), (130, 100, 80)))
    b = lvl.texture(checker((110, 140, 170), (80, 100, 130)))
    lvl.vis_zone(0, sees=[0, 1])
    lvl.floor(CENTRE - 4 * CELL, Y0, WALL_X, Y1, FLOOR_Z, a)
    # the dividing wall (facing room A), a doorway on the player's line
    lvl.wall((WALL_X, Y1), (WALL_X, CENTRE + DOOR), FLOOR_Z, FLOOR_Z + WALL_H, a)
    lvl.wall((WALL_X, CENTRE - DOOR), (WALL_X, Y0), FLOOR_Z, FLOOR_Z + WALL_H, a)
    lvl.vis_zone(1, sees=[1])
    lvl.floor(WALL_X, Y0, WALL_X + 10 * CELL, Y1, FLOOR_Z, b)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    return lvl


SCRIPT = [(40, "up", 360)]
FRAMES = 500


def _zones(r: run.RunResult) -> list[str]:
    _, zones, _ = build().split_chunks()
    assert zones is not None
    room_a = set(zones.zones[0]) - set(zones.zones[1])
    start, end = r.probes[0], r.probes[-1]
    out = []
    if start.vis_zone != 0:
        out.append(f"camera zone {start.vis_zone} in room A, not 0")
    elif not any(start.drawn[c] for c in room_a):  # those behind the camera are culled
        out.append("room A not drawn from inside it")
    if end.vis_zone != 1:
        out.append(f"camera zone {end.vis_zone} deep in room B, not 1")
    elif any(end.drawn[c] for c in room_a):
        out.append("room A still drawn from zone 1, which does not see it")
    elif not any(end.drawn[c] for c in zones.zones[1]):
        out.append("no room B chunk drawn")
    return out


SCENARIO = Scenario(
    build,
    "two rooms in two vis zones: the camera's zone follows the player through a doorway",
    script=SCRIPT,
    frames=FRAMES,
    check=_zones,
)
