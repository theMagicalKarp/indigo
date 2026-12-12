"""World triangles textured through their UVs: per-face textures baked for the renderer.

``RenderWorldChunks`` cannot take arbitrary UVs: a world face names one
texture record and the renderer derives every UV from it. What it draws is
fixed per face and distance, measured off the native build's GPU packets:

* Every level of detail samples one square "T space" over the face. A
  triangle covers its lower half: corner 0 at T (0, 0), corner 1 at (1, 0),
  corner 2 at (0, 1) for UV rotation 0; each rotation step turns the square
  a quarter (T -> (1 - Tv, Tu)), so rotation 2 covers the upper half
  (corner 0 at (1, 1)). A quad covers all of it (corner 1 at (1, 0) in strip
  order, corner 2 at (0, 1)) and ignores its rotation.
* Far, a face is one primitive on the record's second LOD pair: texel
  offset 31 * T from the pair's top-left corner.
* Nearer, it is subdivided 2 x 2, then 4 x 4. Each sub-face lies in one cell
  of a 2 x 2 / 4 x 4 grid over T and draws the detail pair of that cell
  (record pair 1 + row * 2 + col / 5 + row * 4 + col; row from Tv, col from
  Tu), over 32 / 16 texels.
* A detail pair's tpage bits 12..15 pick its cell orientation
  (``g_anWorldChunkQuadUvOrientPairs``: entries 0..7 are 16-texel cells,
  8..15 32-texel ones; all zero means plain 32). There is no plain 16-texel
  entry, so the builder uses the transposed ones (12 for 2 x 2, 4 for
  4 x 4) and stores the detail image transposed: texel column from Tv, row
  from Tu. The 2 x 2 and 4 x 4 pairs then address one 64 x 64 image.

So a baked record is a 64 x 64 detail image (transposed) and a 32 x 32 far
tile, sharing one CLUT: five 32 x 32 slots. The record's first LOD pair and
its whole-texture detail pair point at the far tile too (the renderer's
crack-filling triangles sample it).

Two triangles share a record: one at rotation 0 (lower half of T), one at
rotation 2 (upper half). Triangles that share an edge with continuous UVs
pair up across it (the record's diagonal is that edge), so the seam is
invisible; a triangle left over keeps a record to itself.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from indigo.geom.textures import DETAIL, Image, Rgb
from indigo.geom.textures import TEX as TILE

WORLD_TEXTURES = 128  # a detail face's texture index is 7 bits

UV = tuple[float, float]
TriUV = tuple[UV, UV, UV]
Vec3 = tuple[int, int, int]


class Source:
    """An image to sample: its box-filtered mip chain, wrapping (repeat)."""

    def __init__(self, w: int, h: int, pixels: Sequence[Sequence[int]]):
        level = (w, h, [(p[0], p[1], p[2]) for p in pixels])
        self.levels: list[tuple[int, int, list[Rgb]]] = [level]
        while w > 1 or h > 1:
            pw, ph, px = level
            w, h = max(1, pw // 2), max(1, ph // 2)
            out: list[Rgb] = []
            for y in range(h):
                for x in range(w):
                    ps = [
                        px[min(2 * y + j, ph - 1) * pw + min(2 * x + i, pw - 1)]
                        for j in (0, 1)
                        for i in (0, 1)
                    ]
                    r, g, b = (sum(p[k] for p in ps) // 4 for k in range(3))
                    out.append((r, g, b))
            level = (w, h, out)
            self.levels.append(level)

    @property
    def size(self) -> tuple[int, int]:
        return self.levels[0][0], self.levels[0][1]

    def sample(self, u: float, v: float, lod: int) -> Rgb:
        """Bilinear at UV (u, v) (wrapping) on mip level ``lod``."""
        w, h, px = self.levels[min(lod, len(self.levels) - 1)]
        x, y = u * w - 0.5, v * h - 0.5
        x0, y0 = math.floor(x), math.floor(y)
        fx, fy = x - x0, y - y0
        x0, y0 = x0 % w, y0 % h
        x1, y1 = (x0 + 1) % w, (y0 + 1) % h
        a, b, c, d = px[y0 * w + x0], px[y0 * w + x1], px[y1 * w + x0], px[y1 * w + x1]
        return (
            round((a[0] * (1 - fx) + b[0] * fx) * (1 - fy) + (c[0] * (1 - fx) + d[0] * fx) * fy),
            round((a[1] * (1 - fx) + b[1] * fx) * (1 - fy) + (c[1] * (1 - fx) + d[1] * fx) * fy),
            round((a[2] * (1 - fx) + b[2] * fx) * (1 - fy) + (c[2] * (1 - fx) + d[2] * fx) * fy),
        )


def _lod(src: Source, uv: TriUV, texels: int) -> int:
    """The mip level whose texels are about as big as one of ``texels`` across T."""
    w, h = src.size
    (u0, v0), (u1, v1), (u2, v2) = uv
    span = max(math.hypot((u1 - u0) * w, (v1 - v0) * h), math.hypot((u2 - u0) * w, (v2 - v0) * h))
    per = span / texels  # source pixels per baked texel
    return max(0, math.floor(math.log2(per))) if per > 1 else 0


def _detail_t(k: int) -> float:
    """T along one axis at detail texel ``k`` (the 2 x 2 and 4 x 4 cells
    map it a little differently; their mean)."""
    mid = (k // 32 + min(1.0, (k % 32 + 0.5) / 31)) / 2
    near = (k // 16 + min(1.0, (k % 16 + 0.5) / 15)) / 4
    return (mid + near) / 2


def _tile_t(k: int) -> float:
    return min(1.0, (k + 0.5) / 31)


@dataclass(frozen=True)
class Record:
    """One baked record's content: the triangle at rotation 0 (lower half of T)
    and the one at rotation 2 (upper half; None: the lower one carries on)."""

    source: int  # the level's source image index
    lower: TriUV
    upper: TriUV | None = None


def bake(src: Source, rec: Record) -> tuple[Image, Image]:
    """(64 x 64 detail image, transposed; 32 x 32 far tile)."""
    halves = [(rec.lower, False)] + ([(rec.upper, True)] if rec.upper else [])
    lods = {flip: (_lod(src, uv, DETAIL), _lod(src, uv, TILE)) for uv, flip in halves}

    def at(tu: float, tv: float, which: int) -> Rgb:
        flip = rec.upper is not None and tu + tv > 1
        uv = rec.upper if flip else rec.lower
        g1, g2 = (1 - tu, 1 - tv) if flip else (tu, tv)
        (u0, v0), (u1, v1), (u2, v2) = uv
        u = u0 + g1 * (u1 - u0) + g2 * (u2 - u0)
        v = v0 + g1 * (v1 - v0) + g2 * (v2 - v0)
        return src.sample(u, v, lods[flip][which])

    ts = [_detail_t(k) for k in range(DETAIL)]
    detail = [at(ts[y], ts[x], 0) for y in range(DETAIL) for x in range(DETAIL)]
    tt = [_tile_t(k) for k in range(TILE)]
    tile = [at(tt[x], tt[y], 1) for y in range(TILE) for x in range(TILE)]
    return Image(DETAIL, DETAIL, detail), Image(TILE, TILE, tile)


@dataclass
class UvFace:
    """A world triangle textured through its UVs (Face corner order)."""

    face: int  # index into the level's faces
    source: int
    verts: tuple[Vec3, Vec3, Vec3]
    uvs: TriUV


@dataclass
class Assigned:
    """Records to bake and, per face, its record, rotation and how far to
    turn its corner order (corner k becomes corner 0)."""

    records: list[Record] = field(default_factory=list)
    faces: dict[int, tuple[int, int, int]] = field(default_factory=dict)  # face -> (rec, rot, turn)


def _turn(t: tuple, k: int) -> tuple:
    return t[k:] + t[:k]


def _norm(uv: TriUV) -> TriUV:
    """``uv`` moved by whole tiles so its first corner is in 0..1, rounded (a
    dedupe key that bakes the same)."""
    du, dv = math.floor(uv[0][0] + 1e-9), math.floor(uv[0][1] + 1e-9)
    return tuple((round(u - du, 6), round(v - dv, 6)) for u, v in uv)  # ty: ignore[invalid-explicit-return]


def _same_shift(d1: UV, d2: UV) -> bool:
    """Two corners' UV differences are one whole-tile shift (UVs run on)."""
    return all(abs(a - b) < 1e-4 and abs(a - round(a)) < 1e-4 for a, b in zip(d1, d2, strict=True))


def _partners(faces: Sequence[UvFace]) -> dict[int, tuple[int, int, int]]:
    """Pairs across shared edges where the UVs run on, longest edges first (a
    quad's two halves meet on its diagonal): face -> (partner, own turn,
    partner's turn), the turn putting the corner opposite the shared edge first."""
    edges: dict[tuple[int, frozenset[Vec3]], list[tuple[int, int]]] = {}
    for i, f in enumerate(faces):
        for k in range(3):  # edge opposite corner k
            a, b = f.verts[(k + 1) % 3], f.verts[(k + 2) % 3]
            if a != b:
                edges.setdefault((f.source, frozenset((a, b))), []).append((i, k))
    candidates = []
    for (_, ends), sides in edges.items():
        length = math.dist(*ends)
        for n, (i, k) in enumerate(sides):
            f = faces[i]
            for j, m in sides[n + 1 :]:
                g = faces[j]
                # the partner runs the edge the other way (same winding): its
                # corners 1, 2 after the turn are this face's 2, 1
                if g.verts[(m + 1) % 3] != f.verts[(k + 2) % 3]:
                    continue
                if _same_shift(_diff(f.uvs[(k + 1) % 3], g.uvs[(m + 2) % 3]),
                               _diff(f.uvs[(k + 2) % 3], g.uvs[(m + 1) % 3])):  # fmt: skip
                    candidates.append((-length, i, j, k, m))
    out: dict[int, tuple[int, int, int]] = {}
    for _, i, j, k, m in sorted(candidates):
        if i not in out and j not in out:
            out[i], out[j] = (j, k, m), (i, m, k)
    return out


def _diff(a: UV, b: UV) -> UV:
    return a[0] - b[0], a[1] - b[1]


def _pair_key(lower: TriUV, upper: TriUV) -> tuple[TriUV, TriUV]:
    """A pair's UVs (turned: corner 0 opposite the shared edge) moved by whole
    tiles, the upper onto the lower's shared corners, the lower's corner 0
    into 0..1, rounded (a dedupe key that bakes the same)."""
    du, dv = _diff(upper[2], lower[1])  # the same corner, a whole-tile shift apart
    up = tuple((u - round(du), v - round(dv)) for u, v in upper)
    su, sv = math.floor(lower[0][0] + 1e-9), math.floor(lower[0][1] + 1e-9)

    def moved(t: tuple) -> TriUV:
        return tuple((round(u - su, 6), round(v - sv, 6)) for u, v in t)  # ty: ignore[invalid-explicit-return]

    return moved(lower), moved(up)


# where rotation r puts a triangle's corners 0, 1, 2 in T (each step T -> (1 - Tv, Tu))
_ROTATED: list[tuple[UV, UV, UV]] = [((0, 0), (1, 0), (0, 1))]
for _ in range(3):
    _ROTATED.append(tuple((1 - tv, tu) for tu, tv in _ROTATED[-1]))  # ty: ignore[invalid-argument-type]


def _tile(f: UvFace) -> tuple[Record, int, int] | None:
    """A triangle on three corners of an axis-aligned UV box (a tile: atlas-
    mapped quads, levels ripped from the disc) as (record, rotation, turn): the
    record bakes the whole box, so every triangle on that tile shares it,
    whatever its neighbours. None for any other triangle."""
    us, vs = [u for u, _ in f.uvs], [v for _, v in f.uvs]
    u0, v0, du, dv = min(us), min(vs), max(us) - min(us), max(vs) - min(vs)
    if du < 1e-6 or dv < 1e-6:
        return None
    corners = []
    for u, v in f.uvs:
        tu, tv = (u - u0) / du, (v - v0) / dv
        if abs(tu - round(tu)) > 1e-4 or abs(tv - round(tv)) > 1e-4:
            return None
        corners.append((round(tu), round(tv)))
    su, sv = math.floor(u0 + 1e-9), math.floor(v0 + 1e-9)
    for transposed in (False, True):
        ts = [(b, a) for a, b in corners] if transposed else corners

        def uv(t: UV, transposed: bool = transposed) -> UV:
            a, b = (t[1], t[0]) if transposed else t
            return round(u0 - su + a * du, 6), round(v0 - sv + b * dv, 6)

        for turn in range(3):
            turned = tuple(_turn(tuple(ts), turn))
            if (r := next((r for r in range(4) if _ROTATED[r] == turned), None)) is None:
                continue
            # rotations 0 and 2 only (the halves of T): odd ones turn the bake
            p = r % 2
            lower = tuple(uv(t) for t in _ROTATED[p])
            upper = tuple(uv(t) for t in _ROTATED[p + 2])
            return Record(f.source, lower, upper), r - p, turn  # ty: ignore[invalid-argument-type]
    return None


def assign(faces: Sequence[UvFace], room: int) -> Assigned:
    """Pair ``faces`` into records (two triangles each, across a shared edge
    where the UVs run on), deduping identical bakes; a triangle on a UV tile's
    corners takes that whole tile's record (``_tile``). Past ``room`` records,
    leftover triangles share records too (each pair's diagonal then may show a
    texel of the other along that edge)."""
    out = Assigned()
    index: dict[Record, int] = {}

    def record(rec: Record) -> int:
        if rec not in index:
            index[rec] = len(out.records)
            out.records.append(rec)
        return index[rec]

    rest = []
    for f in faces:
        if (tile := _tile(f)) is None:
            rest.append(f)
        else:
            rec, rot, turn = tile
            out.faces[f.face] = (record(rec), rot, turn)
    faces = rest
    partners = _partners(faces)

    for i, f in enumerate(faces):
        if i in partners and partners[i][0] > i:
            j, k, m = partners[i]
            r = record(Record(f.source, *_pair_key(_turn(f.uvs, k), _turn(faces[j].uvs, m))))
            out.faces[f.face] = (r, 0, k)
            out.faces[faces[j].face] = (r, 2, m)
    singles = [i for i in range(len(faces)) if i not in partners]
    alone = {Record(faces[i].source, _norm(faces[i].uvs)) for i in singles}
    if len(out.records) + len(alone - index.keys()) <= room:
        for i in singles:
            out.faces[faces[i].face] = (record(Record(faces[i].source, _norm(faces[i].uvs))), 0, 0)
        return out
    by_source: dict[int, list[int]] = {}
    for i in singles:
        by_source.setdefault(faces[i].source, []).append(i)
    for group in by_source.values():
        for n in range(0, len(group), 2):
            a, b = faces[group[n]], faces[group[n + 1]] if n + 1 < len(group) else None
            r = record(Record(a.source, _norm(a.uvs), _norm(b.uvs) if b else None))
            out.faces[a.face] = (r, 0, 0)
            if b:
                out.faces[b.face] = (r, 2, 0)
    return out
