"""What level data needs per actor type, so a scene can place one by type alone.

``KINDS[type]`` gives the record fields the type wants unless the scene says
otherwise, its model's animation count (the scene's model is padded to it
with rest poses) and, for path actors, how a path becomes its state block.
Types not listed take only what the scene gives (``state`` as hex bytes).
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass, field

Vec3 = tuple[int, int, int]
# path nodes (world units) -> state block, its pointer words (offset -> target)
PathState = Callable[[list[Vec3]], tuple[bytes, dict[int, int]]]

PATH_ENEMY = 114  # ACTOR_TYPE_PATH_ENEMY (level 10's overlay)
GROUND_VALID = -0x80000000  # ACTOR_GROUND_VALID: settles onto the ground below at load


def walker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """WalkerState (path, timer, tgtIdx = -1: no partner, heading, speeds)
    followed by its PathData (count, cur, pad, dir -1, 0x10-byte nodes)."""
    head = struct.pack("<6i", 0, 0, -1, 0, 0, 0)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0: len(head)}


@dataclass(frozen=True)
class Kind:
    name: str
    anims: int  # model animations the type's code plays (0..anims-1)
    fields: dict[str, int] = field(default_factory=dict)
    path: PathState | None = None  # None: the type takes no path


KINDS: dict[int, Kind] = {
    PATH_ENEMY: Kind(
        "path enemy",
        anims=10,  # the PENEMY_* poses
        fields=dict(render_list=0x20, cull_radius=32, update_dist=96, ground_code=GROUND_VALID),
        path=walker_state,
    ),
}
