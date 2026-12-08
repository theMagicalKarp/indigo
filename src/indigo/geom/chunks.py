"""World chunks from faces: splitting under the per-chunk limits and quantizing.

``RenderWorldChunks`` keeps one drawn flag per chunk in the 0x100-byte
``g_abWorldChunkDrawn`` (vis-zone lists end at 0xFF), so a level has at most
255 chunks. A chunk's vertices are 11/11/10-bit offsets from its origin in
16-unit steps, so it spans at most 2047 x 2047 x 1023 steps; the LOD mesh's
face indices are 6 bits (64 vertices / colours), and the LOD mesh's word
count (vertices + colours + 2 per face) is the byte that says where the
detail mesh starts, so at most 255.

The builder fills chunks up to ``DETAIL_MAX`` vertices / colours / faces (the
disc's largest detail meshes have 170 / 239 / 163). A detail mesh within the
LOD limits doubles as the LOD mesh; a larger one gets a vertex-clustering
simplification (vertices snapped to ever coarser grids until the LOD limits
hold, collapsed faces dropped). Faces whose corners coincide after snapping
lose the repeats (a quad may become a triangle) or are dropped. Faces are
bucketed by centroid into ``CHUNK_EDGE`` columns first, so chunks stay compact
for culling.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from indigo.binio import FormatError, expect
from indigo.world_chunks import (
    DetailFace,
    DetailMesh,
    LodFace,
    LodMesh,
    Rgb,
    Vec3,
    WorldChunk,
)

UNIT = 16  # world units per chunk vertex step
MAX_CHUNKS = 255
LOD_MAX = 64  # vertices / colours (6-bit LOD face indices)
DETAIL_MAX = 160  # vertices / colours / faces per detail mesh (builder's choice)
LOD_WORDS = 0xFF  # LOD vertices + colours + 2 per face: the detail start byte
SPAN = (0x7FF * UNIT, 0x7FF * UNIT, 0x3FF * UNIT)  # x, y, z extent of one chunk
CHUNK_EDGE = 0x4000  # bucket size in world units (x, y)
LOD_MODE = 0x10  # the disc's most common LOD face mode byte


@dataclass
class Face:
    """A world face: 3 or 4 vertices in world units, a colour per vertex.

    Quads are in PS1 strip order: triangles (0, 1, 2) and (1, 2, 3).
    """

    verts: Sequence[Vec3]
    colors: Sequence[Rgb]
    texture: int = 0  # world texture index
    rotation: int = 0  # UV rotation, 0..3
    flags: int = 0  # detail face flags byte (0x4 double-sided, 0x2 flip winding)


@dataclass
class _Builder:
    faces: list[Face] = field(default_factory=list)
    verts: dict[Vec3, int] = field(default_factory=dict)
    colors: dict[Rgb, int] = field(default_factory=dict)

    def fits(self, f: Face) -> bool:
        nv = len(self.verts.keys() | {_snap(v) for v in f.verts})
        nc = len(self.colors.keys() | set(f.colors))
        if nv > DETAIL_MAX or nc > DETAIL_MAX or len(self.faces) >= DETAIL_MAX:
            return False
        pts = [*self.verts, *(_snap(v) for v in f.verts)]
        return all(max(p[a] for p in pts) - min(p[a] for p in pts) <= SPAN[a] for a in range(3))

    def add(self, f: Face) -> None:
        for v in f.verts:
            self.verts.setdefault(_snap(v), len(self.verts))
        for c in f.colors:
            self.colors.setdefault(c, len(self.colors))
        self.faces.append(f)


def _snap(v: Vec3) -> Vec3:
    x, y, z = ((c + UNIT // 2) // UNIT * UNIT for c in v)
    return x, y, z


def _chunk(b: _Builder) -> WorldChunk:
    pts = list(b.verts)
    lo = [min(p[a] for p in pts) // UNIT for a in range(3)]
    hi = [max(p[a] for p in pts) // UNIT for a in range(3)]
    center: Vec3 = ((lo[0] + hi[0]) // 2, (lo[1] + hi[1]) // 2, (lo[2] + hi[2]) // 2)
    radius = math.ceil(max(math.dist([p[a] // UNIT for a in range(3)], center) for p in pts))
    expect(radius < 0x2000, f"chunk radius {radius} does not fit 13 bits")
    expect(all(0 <= c < 0x10000 for c in (*lo, *hi)), f"chunk at {lo} outside 0..0xFFFF steps")
    local: list[Vec3] = [
        (x // UNIT - lo[0], y // UNIT - lo[1], z // UNIT - lo[2]) for x, y, z in pts
    ]
    colors = list(b.colors)
    det = DetailMesh(local, colors, list(colors))
    faces = []
    for f in b.faces:
        vi = _cyclic(tuple(b.verts[_snap(v)] for v in f.verts))
        ci = _cyclic(tuple(b.colors[c] for c in f.colors))
        face = _dedupe(vi, ci)
        if face is None:
            continue
        faces.append(face)
        det.faces.append(DetailFace(*face, f.texture, f.rotation, flags=f.flags))
    return WorldChunk(center, radius, 0, (lo[0], lo[1], lo[2]), 0, _lod(local, colors, faces), det)


Indices = tuple[int, ...]


def _cyclic(idx: Indices) -> Indices:
    """Strip-order corners (as Face takes them) in order round the face."""
    return idx if len(idx) == 3 else (idx[0], idx[1], idx[3], idx[2])


def _dedupe(v: Indices, c: Indices) -> tuple[Indices, Indices] | None:
    """A face (corners round it) without repeated corners; None if < 3 remain."""
    keep = [k for k in range(len(v)) if v[k] not in v[:k]]
    if len(keep) < 3:
        return None
    return tuple(v[k] for k in keep), tuple(c[k] for k in keep)


def _lod(verts: list[Vec3], colors: list[Rgb], faces: list[tuple[Indices, Indices]]) -> LodMesh:
    """The far mesh: the detail mesh where it fits the LOD limits, else snapped
    to ever coarser grids (faces that collapse dropped), with colours rounded
    to fewer bits as needed."""
    cell = 1
    while True:
        cluster: dict[Vec3, int] = {}
        vmap = [
            cluster.setdefault((x // cell, y // cell, z // cell), len(cluster)) for x, y, z in verts
        ]
        if len(cluster) <= LOD_MAX:
            pos: dict[int, Vec3] = {}
            for i, k in enumerate(vmap):
                pos.setdefault(k, verts[i])  # a cluster sits on its first member
            for drop in range(8):
                used: dict[Rgb, int] = {}
                out: list[LodFace] = []
                for v, c in faces:
                    face = _dedupe(tuple(vmap[i] for i in v), c)
                    if face is None:
                        continue
                    rounded = [tuple(x >> drop << drop for x in colors[k]) for k in face[1]]
                    cs = tuple(used.setdefault((r[0], r[1], r[2]), len(used)) for r in rounded)
                    out.append(LodFace(_cyclic(face[0]), _cyclic(cs), mode=LOD_MODE))
                if len(used) > LOD_MAX:
                    continue
                if len(cluster) + len(used) + 2 * len(out) <= LOD_WORDS:
                    lod = LodMesh([pos[k] for k in range(len(cluster))], list(used))
                    lod.faces = out
                    return lod
                break  # too many faces: coarser grid
        cell *= 2


def build_chunks(faces: Sequence[Face]) -> list[WorldChunk]:
    """Split ``faces`` into world chunks; coarser buckets if 255 are not enough."""
    for edge in (CHUNK_EDGE, 2 * CHUNK_EDGE, 4 * CHUNK_EDGE):
        chunks = _split(faces, edge)
        if len(chunks) <= MAX_CHUNKS:
            return chunks
    raise FormatError(f"{len(chunks)} world chunks (at most {MAX_CHUNKS})")


def _split(faces: Sequence[Face], edge: int) -> list[WorldChunk]:
    buckets: dict[tuple[int, int], list[Face]] = {}
    for f in faces:
        expect(len(f.verts) in (3, 4) and len(f.colors) == len(f.verts), "face shape")
        cx = sum(v[0] for v in f.verts) // len(f.verts) // edge
        cy = sum(v[1] for v in f.verts) // len(f.verts) // edge
        buckets.setdefault((cy, cx), []).append(f)
    chunks = []
    for key in sorted(buckets):
        b = _Builder()
        for f in buckets[key]:
            if b.faces and not b.fits(f):
                chunks.append(_chunk(b))
                b = _Builder()
            expect(b.fits(f), f"face {f.verts} alone exceeds the chunk limits")
            b.add(f)
        if b.faces:
            chunks.append(_chunk(b))
    return chunks


def keyed(
    chunk: WorldChunk, keys: Sequence[Callable[[Vec3], tuple[float, float, float]]]
) -> tuple[list[list[Vec3]], list[list[Vec3]]]:
    """Keyframe vertex lists (detail, LOD) of ``chunk`` moved by each of ``keys``
    (world position -> world position). Chunk vertices are unsigned offsets
    from the chunk origin, so the chunk is rebased (in place) onto the lowest
    corner every key reaches; its own meshes become key 0 and its cull sphere
    covers every key."""
    ox, oy, oz = chunk.origin

    def moved(verts: Sequence[Vec3]) -> list[list[Vec3]]:
        out = []
        for f in keys:
            ps = (f(((ox + x) * UNIT, (oy + y) * UNIT, (oz + z) * UNIT)) for x, y, z in verts)
            out.append([(round(a / UNIT), round(b / UNIT), round(c / UNIT)) for a, b, c in ps])
        return out

    detail, lod = moved(chunk.detail.verts), moved(chunk.lod.verts)
    pts = [p for key in detail + lod for p in key]
    lo = [min(p[a] for p in pts) for a in range(3)]
    hi = [max(p[a] for p in pts) for a in range(3)]
    for a, lim in enumerate((0x7FF, 0x7FF, 0x3FF)):
        expect(hi[a] - lo[a] <= lim, f"moving chunk spans {hi[a] - lo[a]} steps on axis {a}")
    expect(all(0 <= c < 0x10000 for c in (*lo, *hi)), f"moving chunk at {lo} outside 0..0xFFFF")

    def local(keys_: list[list[Vec3]]) -> list[list[Vec3]]:
        return [[(x - lo[0], y - lo[1], z - lo[2]) for x, y, z in key] for key in keys_]

    detail, lod = local(detail), local(lod)
    chunk.origin = (lo[0], lo[1], lo[2])
    chunk.detail.verts = list(detail[0])
    chunk.lod.verts = list(lod[0])
    center = ((lo[0] + hi[0]) // 2, (lo[1] + hi[1]) // 2, (lo[2] + hi[2]) // 2)
    radius = math.ceil(max(math.dist(p, center) for p in pts))
    expect(radius < 0x2000, f"moving chunk radius {radius} does not fit 13 bits")
    chunk.center, chunk.radius = center, radius
    return detail, lod
