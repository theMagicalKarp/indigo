"""What a built level uses of what a level may hold (``indigo world build`` prints it).

Most of these fail a build over the limit; RAM does not, and a level past it
writes over the render buffers above the level's work area.
"""

from __future__ import annotations

import struct

from indigo import level
from indigo.builder import (
    ACTIVATION_GROUPS,
    NO_GROUP,
    TRIGGER_REGION_NONE,
    Built,
)
from indigo.geom.chunks import MAX_CHUNKS
from indigo.geom.uvbake import WORLD_TEXTURES

# From where the largest overlay leaves the level's data to start (0x8008E608, level
# 30's) to the primitive buffers (0x8018D414): g_pLevelDataBuffer and
# g_pRenderScratchRegionBase in native runs.
RAM_ROOM = 0x8018D414 - 0x8008E608

LIMITS: dict[str, int | None] = {
    "chunks": MAX_CHUNKS,
    "triggers": TRIGGER_REGION_NONE,
    "textures": WORLD_TEXTURES,
    "groups": ACTIVATION_GROUPS,
    "cutscenes": level.DRAGON_CHUNKS_MAX,
    "models": level.MODELS_MAX - 1,
    "actors": None,  # RAM
    "RAM KiB": RAM_ROOM // 1024,
}


def used(built: Built, slot: bytes) -> dict[str, int]:
    """What ``built`` (encoded as ``slot``) uses, by ``LIMITS``' keys."""
    s = built.slot
    sizes = struct.unpack_from("<8I", slot)[1::2]  # texture, bundle, data-ext, archive chunks
    groups = {a.bytes_.get("group", NO_GROUP) for a in s.archive.actors} - {NO_GROUP}
    return {
        "chunks": len(s.bundle.chunks),
        "triggers": len(s.bundle.triggers),
        "textures": len(s.bundle.textures),
        "groups": len(groups),
        "cutscenes": len(s.dragon_chunks),
        "models": len(s.data_ext.models),
        "actors": len(s.archive.actors),
        "RAM KiB": -(-sum(sizes[1:]) // 1024),
    }


def over(use: dict[str, int]) -> list[str]:
    """The limits ``use`` is past."""
    return [k for k, most in LIMITS.items() if most is not None and use[k] > most]


def table(uses: dict[int, dict[str, int]]) -> str:
    """Each level's use beside the limits, a ``!`` by what is over."""
    rows = [["level", *LIMITS], ["limit", *(str(v or "") for v in LIMITS.values())]]
    for k, use in sorted(uses.items()):
        past = over(use)
        rows.append([str(k), *(f"{use[c]}{'!' if c in past else ''}" for c in LIMITS)])
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    return "\n".join("  ".join(v.rjust(w) for v, w in zip(r, widths, strict=True)) for r in rows)
