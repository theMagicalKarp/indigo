"""World collision (bundle section 5, ``WorldCollisionHeader``).

Read only by hand-written asm (``UnpackWorldCollisionTri`` and the ray /
sphere / floor probes). The payload after the section's size word:

    0x00  triangle count
    0x04  ground-code count (triangles [0, n) carry a ground code)
    0x08  -> cell index tree (ushorts)        offsets are from payload start
    0x0C  -> cell triangle lists (ushorts)
    0x10  -> triangles, 3 words each
    0x14  -> per-triangle vis-zone bytes, zero-padded to 4
    0x18  -> per-triangle ground-code bytes, zero-padded to 4

Triangle words (coordinates in 1/16 world units): x and y words are
``base:14 | d1:9 signed | d2:9 signed`` (vertex k = base + dk), the z word is
``base:14 | flags:2 | d1:8 | d2:8`` with unsigned deltas, so vertex 0 is the
lowest. Flag 0x4000 makes the floor probes skip the triangle.

The cell index is a sparse z -> y -> x tree of 256-unit (4096 world unit)
cells (the probes index it with pos >> 12 per axis). Each table is
``[count, entry...]`` and every entry is either 0xFFFF (empty) or a byte offset
from the tree start (z and y levels) / a ushort index into the triangle lists
(x level). Tables are laid out breadth first (z table, then every y table, then
every x table), padded to 4. A cell's list is its triangle indices with bit 15
set on the first; lists follow in tree order and end with a lone 0x8000,
padded to 4. On the real disc a cell lists (in descending index order) the
triangles that actually cross it: a subset of the triangles whose bounding
box touches it.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo.binio import Spans, align, expect, expect_zero, pack_words, pad_to, words

COORD_SHIFT = 4  # world units per collision unit = 1 << 4
CELL_SHIFT = 8  # collision units per cell = 1 << 8
EMPTY = 0xFFFF
LIST_START = 0x8000
FLAG_NO_FLOOR = 0x4000  # z-word bit: FindGroundHeightBelow / ray / sphere probes skip it
HEADER_BYTES = 0x1C

Vec3 = tuple[int, int, int]
# grid[cz][cy][cx] -> triangle indices; None is an empty (0xFFFF) entry.
Grid = list[list[list[list[int] | None] | None] | None]


@dataclass
class CollisionTri:
    verts: tuple[Vec3, Vec3, Vec3]  # world units (multiples of 16); verts[0] has the lowest z
    flags: int = 0  # z-word bits 14..15 (FLAG_NO_FLOOR)
    vis_zone: int = 0
    ground_code: int | None = None  # only a prefix of the triangles has one


@dataclass
class Collision:
    tris: list[CollisionTri] = field(default_factory=list)
    grid: Grid = field(default_factory=list)


def _sext(v: int, bits: int) -> int:
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def _unpack_tri(wx: int, wy: int, wz: int) -> tuple[tuple[Vec3, Vec3, Vec3], int]:
    def xy(w: int) -> tuple[int, int, int]:
        b = w & 0x3FFF
        return b, b + _sext((w >> 14) & 0x1FF, 9), b + _sext(w >> 23, 9)

    xs, ys = xy(wx), xy(wy)
    zb = wz & 0x3FFF
    zs = (zb, zb + ((wz >> 16) & 0xFF), zb + (wz >> 24))

    def vert(k: int) -> Vec3:
        return xs[k] << COORD_SHIFT, ys[k] << COORD_SHIFT, zs[k] << COORD_SHIFT

    return (vert(0), vert(1), vert(2)), (wz >> 14) & 3


def _pack_tri(verts: tuple[Vec3, Vec3, Vec3], flags: int) -> list[int]:
    u = []
    for v in verts:
        expect(all(c % (1 << COORD_SHIFT) == 0 for c in v), f"vertex {v} not a multiple of 16")
        u.append(tuple(c >> COORD_SHIFT for c in v))
    out = []
    for axis in (0, 1):
        b = u[0][axis]
        d1, d2 = u[1][axis] - b, u[2][axis] - b
        expect(0 <= b < 0x4000, f"coordinate {b} out of range")
        expect(-256 <= d1 < 256 and -256 <= d2 < 256, f"triangle too large on axis {axis}")
        out.append((b | (d1 & 0x1FF) << 14 | (d2 & 0x1FF) << 23) & 0xFFFFFFFF)
    b = u[0][2]
    d1, d2 = u[1][2] - b, u[2][2] - b
    expect(0 <= b < 0x4000, f"coordinate {b} out of range")
    expect(0 <= d1 < 256 and 0 <= d2 < 256, "z deltas must be 0..255 (vertex 0 lowest)")
    expect(flags & ~3 == 0, "flags are two bits")
    out.append(b | flags << 14 | d1 << 16 | d2 << 24)
    return [v - (1 << 32) if v & 0x80000000 else v for v in out]


def _unpack_morph_tri(wx: int, wy: int, wz: int) -> tuple[Vec3, Vec3, Vec3]:
    """A collision morph keyframe's triangle: three words like a triangle's x
    word (``base:14 | d1:9 signed | d2:9 signed``), z included, so any corner
    may be lowest; the engine writes it back as a triangle (lowest corner
    first, no flags: ``ResetWorldChunkAnimations``)."""

    def axis(w: int) -> tuple[int, int, int]:
        b = w & 0x3FFF
        return b, b + _sext((w >> 14) & 0x1FF, 9), b + _sext((w >> 23) & 0x1FF, 9)

    xs, ys, zs = axis(wx), axis(wy), axis(wz)

    def vert(k: int) -> Vec3:
        return xs[k] << COORD_SHIFT, ys[k] << COORD_SHIFT, zs[k] << COORD_SHIFT

    return vert(0), vert(1), vert(2)


def _pack_morph_tri(verts: tuple[Vec3, Vec3, Vec3]) -> list[int]:
    """``_unpack_morph_tri``'s words."""
    out = []
    for axis in range(3):
        u = []
        for v in verts:
            expect(v[axis] % (1 << COORD_SHIFT) == 0, f"vertex {v} not a multiple of 16")
            u.append(v[axis] >> COORD_SHIFT)
        b, d1, d2 = u[0], u[1] - u[0], u[2] - u[0]
        expect(0 <= b < 0x4000, f"coordinate {b} out of range")
        expect(-256 <= d1 < 256 and -256 <= d2 < 256, f"triangle too large on axis {axis}")
        w = (b | (d1 & 0x1FF) << 14 | (d2 & 0x1FF) << 23) & 0xFFFFFFFF
        out.append(w - (1 << 32) if w & 0x80000000 else w)
    return out


def _ushorts(data: bytes, off: int, n: int) -> list[int]:
    return list(struct.unpack_from(f"<{n}H", data, off))


def decode(data: bytes, spans: Spans | None = None) -> Collision:
    spans = spans or Spans()
    ntri, gcount, io, lo, to, vo, go = words(data, 0, 7)
    spans.add("header", 0, HEADER_BYTES)
    expect(io == HEADER_BYTES, "collision: index tree does not follow the header")
    spans.add("index", io, lo)
    spans.add("lists", lo, to)
    spans.add("tris", to, vo)
    spans.add("vis_zones", vo, go)
    spans.add("ground_codes", go, len(data))
    expect(vo - to == ntri * 12, "collision: triangle block size")
    expect(go - vo == align(ntri, 4) and len(data) - go == align(gcount, 4), "byte tables")
    expect(gcount <= ntri, "more ground codes than triangles")
    expect_zero(data[vo + ntri : go] + data[go + gcount :], "collision byte-table padding")

    tris = []
    for k in range(ntri):
        verts, flags = _unpack_tri(*struct.unpack_from("<3I", data, to + 12 * k))
        gc = data[go + k] if k < gcount else None
        tris.append(CollisionTri(verts, flags, data[vo + k], gc))

    tree = data[io:lo]
    nlist = (to - lo) // 2
    lists = _ushorts(data, lo, nlist)

    def table(off: int) -> list[int]:
        (n,) = struct.unpack_from("<H", tree, off)
        return _ushorts(tree, off + 2, n)

    def cell(start: int) -> list[int]:
        expect(lists[start] & LIST_START != 0, "cell list does not start a list")
        out = [lists[start] & 0x7FFF]
        k = start + 1
        while not lists[k] & LIST_START:
            out.append(lists[k])
            k += 1
        return out

    grid: Grid = []
    for yo in table(0):
        if yo == EMPTY:
            grid.append(None)
            continue
        ys: list[list[list[int] | None] | None] = []
        for xt in table(yo):
            if xt == EMPTY:
                ys.append(None)
                continue
            ys.append([None if s == EMPTY else cell(s) for s in table(xt)])
        grid.append(ys)
    out = Collision(tris, grid)
    index, cell_lists = _encode_index(grid)
    expect(index == tree, "collision index tree is not in canonical breadth-first layout")
    expect(cell_lists == data[lo:to], "collision cell lists are not in canonical tree order")
    return out


def _encode_index(grid: Grid) -> tuple[bytes, bytes]:
    lists: list[int] = []
    xtables: list[list[int]] = []  # x-level entries, tree order
    for ys in grid:
        for xrow in ys or []:
            if xrow is None:
                continue
            entries = []
            for tris in xrow:
                if tris is None:
                    entries.append(EMPTY)
                    continue
                expect(len(tris) > 0, "an empty cell list must be None")
                expect(all(0 <= t < LIST_START for t in tris), "triangle index out of range")
                entries.append(len(lists))
                lists += [tris[0] | LIST_START, *tris[1:]]
            xtables.append(entries)
    lists.append(LIST_START)
    expect(len(lists) < EMPTY, "too many cell list entries")

    pos = 2 + 2 * len(grid)
    zs = []
    for ys in grid:
        zs.append(EMPTY if ys is None else pos)
        if ys is not None:
            pos += 2 + 2 * len(ys)
    ytables = []
    for ys in grid:
        if ys is None:
            continue
        entries = []
        for xrow in ys:
            entries.append(EMPTY if xrow is None else pos)
            if xrow is not None:
                pos += 2 + 2 * len(xrow)
        ytables.append(entries)
    expect(pos < EMPTY, "collision index tree too large")

    flat = [len(zs), *zs]
    for t in ytables + xtables:
        flat += [len(t), *t]
    tree = pad_to(struct.pack(f"<{len(flat)}H", *flat), 4)
    return tree, pad_to(struct.pack(f"<{len(lists)}H", *lists), 4)


def encode(coll: Collision) -> bytes:
    tris = coll.tris
    gcount = 0
    for k, t in enumerate(tris):
        if t.ground_code is not None:
            expect(gcount == k, "ground codes must cover a prefix of the triangles")
            gcount = k + 1
    tree, lists = _encode_index(coll.grid)
    tri_words = [w for t in tris for w in _pack_tri(t.verts, t.flags)]
    xo = HEADER_BYTES
    lo = xo + len(tree)
    to = lo + len(lists)
    vo = to + 12 * len(tris)
    go = vo + align(len(tris), 4)
    header = pack_words([len(tris), gcount, xo, lo, to, vo, go])
    vis = pad_to(bytes(t.vis_zone for t in tris), 4)
    ground = pad_to(bytes(t.ground_code or 0 for t in tris[:gcount]), 4)
    return header + tree + lists + pack_words(tri_words) + vis + ground
