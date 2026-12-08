"""World collision from triangles: packing limits and the cell index.

The probes look a position up in the z -> y -> x cell tree (``pos >> 12`` per
axis) and test only the triangles listed there, so a cell is the half-open
box [lo, lo + 4096) on each axis. ``build_grid`` lists a triangle in every
cell it meets (separating-axis test): one that only touches a cell's lower
face belongs to it, one that only touches its upper face belongs to the next
cell. That is the disc's rule (all but a few dozen of a level's tens of
thousands of entries agree); the closed-box superset is up to 3x larger and
overflows the 16-bit list indexes on grid-aligned levels. Triangles a
collision morph moves are listed in the cells of every pose its steps show
too (the blends between keys, not just the keys).
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Sequence

from indigo.binio import expect
from indigo.collision import (
    CELL_SHIFT,
    COORD_SHIFT,
    Collision,
    CollisionTri,
    Grid,
    Vec3,
)

CELL = 1 << (CELL_SHIFT + COORD_SHIFT)  # world units per cell edge
UNIT = 1 << COORD_SHIFT
MAX_COORD = (0x4000 - 1) * UNIT
MAX_XY_SPAN = 255 * UNIT  # |vertex k - vertex 0| on x / y (9-bit signed deltas)
MAX_Z_SPAN = 255 * UNIT  # vertex k - vertex 0 on z (8-bit unsigned deltas)

Tri = tuple[Vec3, Vec3, Vec3]


def _cross(a: Sequence[int], b: Sequence[int]) -> tuple[int, int, int]:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def overlaps_cell(tri: Tri, cell: Vec3) -> bool:
    """Whether ``tri`` meets the closed box of ``cell`` (cx, cy, cz)."""
    h = CELL // 2
    centre = [c * CELL + h for c in cell]
    v = [[p[a] - centre[a] for a in range(3)] for p in tri]
    axes: list[tuple[int, int, int]] = [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
    edges = [[v[(i + 1) % 3][a] - v[i][a] for a in range(3)] for i in range(3)]
    axes += [_cross(unit, e) for unit in axes[:3] for e in edges]
    axes.append(_cross(edges[0], edges[1]))
    for ax in axes:
        if ax == (0, 0, 0):
            continue
        ps = [p[0] * ax[0] + p[1] * ax[1] + p[2] * ax[2] for p in v]
        r = h * (abs(ax[0]) + abs(ax[1]) + abs(ax[2]))
        if min(ps) > r or max(ps) < -r:
            return False
    return True


def cells_of(tri: Tri) -> Iterable[Vec3]:
    """(cx, cy, cz) of every half-open cell ``tri`` meets."""
    lo = [max(min(p[a] for p in tri) // CELL, 0) for a in range(3)]
    hi = [max(p[a] for p in tri) // CELL for a in range(3)]
    for cz, cy, cx in itertools.product(*(range(lo[a], hi[a] + 1) for a in (2, 1, 0))):
        if overlaps_cell(tri, (cx, cy, cz)):
            yield cx, cy, cz


def build_grid(tris: Sequence[Tri], poses: dict[int, list[Tri]] | None = None) -> Grid:
    """The cell index of ``tris``; ``poses[k]`` are other places triangle k moves to."""
    cells: dict[Vec3, list[int]] = {}
    for k, tri in enumerate(tris):
        seen: set[Vec3] = set()
        for t in [tri, *(poses or {}).get(k, [])]:
            seen.update(cells_of(t))
        for c in seen:
            cells.setdefault(c, []).append(k)
    grid: Grid = []
    for (cx, cy, cz), ks in cells.items():
        while len(grid) <= cz:
            grid.append(None)
        ys = grid[cz] = grid[cz] or []
        while len(ys) <= cy:
            ys.append(None)
        xs = ys[cy] = ys[cy] or []
        while len(xs) <= cx:
            xs.append(None)
        xs[cx] = sorted(ks, reverse=True)
    return grid


def _snap(v: Vec3) -> Vec3:
    x, y, z = ((c + UNIT // 2) // UNIT * UNIT for c in v)
    return x, y, z


def make_tri(
    verts: Tri, ground_code: int | None = None, vis_zone: int = 0, flags: int = 0
) -> CollisionTri:
    """A packable collision triangle: snapped to 16 units, its lowest vertex first
    (rotating the vertex order keeps the winding)."""
    vs = [_snap(v) for v in verts]
    k = min(range(3), key=lambda i: vs[i][2])
    a, b, c = vs[k], vs[(k + 1) % 3], vs[(k + 2) % 3]
    for v in (a, b, c):
        expect(all(0 <= x <= MAX_COORD for x in v), f"collision vertex {v} outside 0..{MAX_COORD}")
    for v in (b, c):
        expect(
            abs(v[0] - a[0]) <= MAX_XY_SPAN and abs(v[1] - a[1]) <= MAX_XY_SPAN,
            f"collision triangle {verts} wider than {MAX_XY_SPAN} on x/y: split it",
        )
        expect(v[2] - a[2] <= MAX_Z_SPAN, f"collision triangle {verts} taller than {MAX_Z_SPAN}")
    return CollisionTri((a, b, c), flags, vis_zone, ground_code)


def morph_tris(poses: Sequence[Tri], flags: int = 0) -> list[Tri]:
    """One collision triangle's poses in a collision morph, each packable and
    starting at the same corner (the morph blends corner by corner): one that
    is lowest in every pose, so it stays lowest in every blend too."""
    snapped = [[_snap(v) for v in p] for p in poses]
    first = [k for k in range(3) if all(p[k][2] == min(v[2] for v in p) for p in snapped)]
    expect(
        bool(first),
        f"moving collision triangle {poses[0]} has no corner lowest in every keyframe:"
        " split it or rotate it less",
    )
    k = first[0]
    return [make_tri((p[k], p[(k + 1) % 3], p[(k + 2) % 3]), flags=flags).verts for p in snapped]


def collision(tris: Sequence[CollisionTri], poses: dict[int, list[Tri]] | None = None) -> Collision:
    """A Collision over ``tris`` (in order; ground-coded ones must come first)."""
    return Collision(list(tris), build_grid([t.verts for t in tris], poses))


def grid_quads(
    x0: int, y0: int, x1: int, y1: int, z: int, step: int = CELL // 2
) -> list[tuple[Vec3, Vec3, Vec3, Vec3]]:
    """A flat rectangle at height ``z`` as step x step quads (corners counter-clockwise
    seen from above, +z)."""
    out = []
    for y in range(y0, y1, step):
        for x in range(x0, x1, step):
            xe, ye = min(x + step, x1), min(y + step, y1)
            out.append(((x, y, z), (xe, y, z), (xe, ye, z), (x, ye, z)))
    return out


def quad_tris(q: tuple[Vec3, Vec3, Vec3, Vec3]) -> tuple[Tri, Tri]:
    """Two triangles of a counter-clockwise quad, wound clockwise seen from the
    side the quad faces, as the disc's floor triangles are."""
    a, b, c, d = q
    return (a, c, b), (a, d, c)
