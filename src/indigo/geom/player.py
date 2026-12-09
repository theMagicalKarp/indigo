"""A crude player: one box per body part, animated by whole-frame bobbing.

``RasterizeSpyroModel`` builds each frame's vertices with a running
accumulator over the frame's three body parts (``mesh.PlayerFrame``):

    byte op   acc += delta_table[i] + base[k]   (packed 11/11/10 word add)
    short op  acc += (x, y, z * 8) + base[k]
    long op   acc  = (x, y, z * 2)              (absolute; base unused)

with model axes x forward, y sideways, z up (the renderer negates y and z
for the camera). The box player uses long ops only, so its base vectors are
all zero and the EXE delta table is not involved.

Parts: 0 body, 1 head, 2 tail.

Every face must be textured (FACE_TEXTURED): ``RasterizeSpyroModel`` crashes
on an untextured one.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

from indigo import mesh, model
from indigo.binio import expect

Vec3 = tuple[int, int, int]
Rgb = tuple[int, int, int]


@dataclass
class Box:
    lo: Vec3
    hi: Vec3
    color: Rgb


# Model units; the player's centre is PLAYER_RADIUS (0x164) above its feet.
PLAYER_BOXES = (
    Box((-160, -110, -340), (160, 110, 60), (120, 60, 200)),  # body
    Box((100, -90, 40), (300, 90, 300), (150, 80, 230)),  # head
    Box((-400, -30, -240), (-160, 30, -160), (240, 180, 40)),  # tail
)
BOB = 24  # z amplitude of the per-frame bob


def box_verts(b: Box, dz: int = 0) -> list[Vec3]:
    (x0, y0, z0), (x1, y1, z1) = b.lo, b.hi
    return [(x, y, z + dz) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]


# Triangles of a box over box_verts' order (bit 0 x, bit 1 y, bit 2 z), wound
# counter-clockwise seen from outside.
_BOX_TRIS = (
    (0, 2, 1), (1, 2, 3),  # bottom (z0)
    (4, 5, 6), (5, 7, 6),  # top (z1)
    (0, 1, 4), (1, 5, 4),  # y0
    (2, 6, 3), (3, 6, 7),  # y1
    (0, 4, 2), (2, 4, 6),  # x0
    (1, 3, 5), (3, 7, 5),  # x1
)  # fmt: skip


def box_mesh(
    texture: mesh.FaceTexture, boxes: tuple[Box, ...] = PLAYER_BOXES
) -> tuple[list[mesh.Face], list[mesh.Rgba]]:
    """Faces over 8 vertices per box (box k's at 8k), one colour per box, all
    textured with ``texture`` (tinted by the colour)."""
    faces = []
    for k, _ in enumerate(boxes):
        for a, b, c in _BOX_TRIS:
            v = (8 * k + a, 8 * k + b, 8 * k + c)
            faces.append(mesh.Face(v, (k, k, k), mesh.FACE_TEXTURED, texture=texture))
    return faces, [(*b.color, 0) for b in boxes]


def _long(v: Vec3) -> mesh.LongOp:
    """An absolute vertex. The packed fields overlap: x's low bit is y's sign bit
    and y's low bit is z's sign bit, so those low bits follow the signs (off by
    at most one unit)."""
    x, y, z = v
    expect(z % 2 == 0, f"The player long-op z {z} must be even")
    z //= 2
    y = y & ~1 | int(z < 0)
    x = x & ~1 | int(y < 0)
    expect(-0x400 <= x < 0x400 and -0x400 <= y < 0x400 and -0x200 <= z < 0x200, f"{v} too far")
    return mesh.LongOp(x, y, z)


def frame(t: int, n: int, boxes: tuple[Box, ...] = PLAYER_BOXES) -> mesh.PlayerFrame:
    """Frame ``t`` of ``n``: every box raised by a sine bob (even z)."""
    dz = 2 * round(BOB / 2 * math.sin(2 * math.pi * t / max(n, 1)))
    parts: list[list[mesh.PlayerOp]] = [[_long(v) for v in box_verts(b, dz)] for b in boxes]
    return mesh.PlayerFrame((0, 0), (0, 0), parts)


def part_ends(boxes: tuple[Box, ...] = PLAYER_BOXES) -> tuple[int, int, int]:
    """AnimFields verts_near / verts_far / pad2: cumulative part vertex counts."""
    expect(len(boxes) == mesh.PLAYER_PARTS, "one box per the player body part")
    return 8, 16, 24


# ---- a whole player model ----------------------------------------------------

ANIM_COUNT = 46  # SPYRO_ANIMID_COUNT: the m_Animations slots
DESC_ADDR = 0x8006C4A0  # g_abSpyroAnimDescTable
DESC_FRAMES = 2  # SPYRO_ANIM_DESC_FRAMES


def frame_counts(ram: bytes) -> list[int]:
    """Frames per animation id from ``g_abSpyroAnimDescTable`` in a main RAM
    dump (a native run's ``--ram-dump``).

    The table's count is the last frame index the state machine plays; the
    disc's animations carry that many frames or one more (the loop's closing
    frame), so every animation gets count + 1.
    """
    return _frame_counts_at(ram, DESC_ADDR & 0x1FFFFF, "RAM dump")


def exe_frame_counts(exe: bytes) -> list[int]:
    """``frame_counts`` from an open-spyro EXE's ``g_abSpyroAnimDescTable``."""
    expect(exe[:8] == b"PS-X EXE", "not a PS-X EXE")
    t_addr = int.from_bytes(exe[0x18:0x1C], "little")
    return _frame_counts_at(exe, 0x800 + DESC_ADDR - t_addr, "EXE")


def _frame_counts_at(data: bytes, at: int, what: str) -> list[int]:
    expect(0 <= at and len(data) >= at + 4 * ANIM_COUNT, f"{what} too short")
    return [data[at + 4 * k + DESC_FRAMES] + 1 for k in range(ANIM_COUNT)]


def resident_model(texture: mesh.FaceTexture, counts: list[int]) -> model.Model:
    """The player's resident model (``pete`` slot 0) with every animation in it, so
    a level's animation stream can be empty. Laid out like the disc's: the
    animation headers, the face and colour lists (m_Data), then per animation
    its base vectors and frames."""
    expect(len(counts) == ANIM_COUNT, f"need {ANIM_COUNT} frame counts")
    faces, colors = box_mesh(texture)
    near, far, total = part_ends()
    fields = model.AnimFields(
        len(colors), is_player=1, verts_near=near, verts_far=far, pad2=total, depth_scale=1
    )
    blocks: list[model.Block] = []
    data = ANIM_COUNT
    tail: list[model.Block] = []
    anims: list[int | None] = []
    for k, n in enumerate(counts):
        base = data + 2 + len(tail)
        tail.append(model.BaseVectors([(0, 0, 0)] * total))
        refs = []
        for t in range(n):
            refs.append(model.PlayerFrameRef(data + 2 + len(tail)))
            tail.append(frame(t, n))
        blocks.append(model.PlayerAnim(copy.copy(fields), data, data + 1, base, refs))
        anims.append(k)
    blocks += [model.FaceList(faces), model.ColorList(colors), *tail]
    return model.Model(b"\xff" * 16, [None] * model.COLLISION_SLOTS, anims, data, blocks)
