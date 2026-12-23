"""Skies as sky chunks: triangles round the camera, split into chunks the
engine can draw.

``EmitSkyMesh`` draws sky chunks camera-centred and untransformed by the
camera's position: only a vertex's direction matters. Its triangles are
gouraud (or flat) shaded from their corners' colours, opaque and untextured,
never backface-culled and never depth-sorted: they are drawn in order, chunk
by chunk, so a later triangle covers an earlier one (``chunks`` keeps the
meshes' order). The original skies' vertices lie on a sphere of ``RADIUS``;
these are projected onto it too.

What the engine asks of a chunk (``sky.py`` has the encoding):

- at most ``MAX_VERTS`` vertices and ``MAX_COLORS`` colours (it projects a
  chunk's vertices into the 1 KiB scratchpad, and a face's second and third
  indices are 8 bits);
- at most ``MAX_CHUNKS`` chunks a sky (the visible-chunk list's words);
- a chunk is drawn only while its centre is more than ``radius`` deep in front
  of the camera. The original skies set the centre on the sphere in the
  chunk's direction and ``radius`` to ``RADIUS * cos(VIEW_ANGLE + spread)``,
  ``spread`` the chunk's widest angle from its centre: drawn whenever any of
  it may be in view. A drawn chunk's vertices are projected with no near-plane
  clip, so a chunk must stay narrow (``MAX_SPREAD``): wide ones would be drawn
  with vertices behind the camera, smeared across the screen.

A triangle wider than a chunk may be is cut into even pieces that fit (an
``n`` by ``n`` grid, the fewest that do): the camera sits at the sphere's
centre, so the pieces' corners stay on the triangle's edges as seen, and
its uncut neighbours meet them without cracks. Every triangle costs a primitive in the frame's draw
buffer, shared with the world; ``MAX_TRIS`` bounds a sky (the original skies
have up to 4278).

A sky needs chunks wherever the engine waits on drawing it: the level
transition's sky tilt only winds down while the active sky has chunks
(``LevelTransition_Draw``), so a portal's destination sky must have some.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from indigo.binio import FormatError, expect
from indigo.sky import SkyChunk, SkyFace

Rgb = tuple[int, int, int]
Vec = tuple[float, float, float]
Vec3 = tuple[int, int, int]

RADIUS = 1024  # the sphere sky vertices lie on (the original skies')
VIEW_ANGLE = 43.0  # degrees from the view axis to the screen's corner (H 0x155, 512 x 240)
MAX_SPREAD = 24.0  # degrees: a chunk's widest angle from its centre
MAX_VERTS = 256
MAX_COLORS = 255
MAX_CHUNKS = 255
MAX_TRIS = 4096
MAX_CUTS = 16  # a wide triangle cut into at most MAX_CUTS^2 pieces
SUBDIV = 8  # the generated dome: each octant face cut into SUBDIV^2 triangles


@dataclass
class SkyTri:
    """A sky triangle: its corners' directions from the camera (world axes, +z
    up; any length) and colours."""

    corners: tuple[Vec, Vec, Vec]
    colors: tuple[Rgb, Rgb, Rgb]


@dataclass
class SkyMesh:
    """A sky's triangles drawn together, named for errors."""

    name: str
    tris: list[SkyTri]


def _unit(v: Vec) -> Vec:
    n = math.sqrt(sum(c * c for c in v))
    return v[0] / n, v[1] / n, v[2] / n


def _angle(a: Vec, b: Vec) -> float:
    """Degrees between unit vectors."""
    return math.degrees(
        math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b, strict=True)))))
    )


@dataclass
class _Tri:
    pos: tuple[Vec3, Vec3, Vec3]  # on the sphere, world units
    dirs: tuple[Vec, Vec, Vec]  # unit
    colors: tuple[Rgb, Rgb, Rgb]
    mid: Vec  # unit direction of its centroid


def _spread(dirs: list[Vec]) -> tuple[Vec, float]:
    """The direction at the middle of ``dirs`` (unit) and their widest angle from it."""
    total: Vec = (sum(d[0] for d in dirs), sum(d[1] for d in dirs), sum(d[2] for d in dirs))
    if math.dist(total, (0.0, 0.0, 0.0)) < 1e-6 * len(dirs):
        return (0.0, 0.0, 1.0), 180.0  # all round: no middle
    centre = _unit(total)
    return centre, max(_angle(centre, d) for d in dirs)


def _fits(tris: list[_Tri]) -> bool:
    verts = {p for t in tris for p in t.pos}
    colors = {c for t in tris for c in t.colors}
    if len(verts) > MAX_VERTS or len(colors) > MAX_COLORS:
        return False
    return _spread([d for t in tris for d in t.dirs])[1] <= MAX_SPREAD


def _split(tris: list[_Tri]) -> list[list[_Tri]]:
    """``tris`` as groups that each fit a chunk, in their order: each grown from
    the first triangle left by its nearest neighbours while it fits. A group
    keeps its triangles in their order, and groups follow their first's."""
    left = dict(enumerate(tris))
    out = []
    while left:
        first = next(iter(left))
        seed = left[first].mid
        near = sorted(left, key=lambda k: _angle(seed, left[k].mid))
        group = [first]
        for k in near:
            if k == first:  # not always near[0]: _angle rounds
                continue
            if _angle(seed, left[k].mid) > 2 * MAX_SPREAD:
                break
            if _fits([left[n] for n in (*group, k)]):
                group.append(k)
        out.append([left.pop(k) for k in sorted(group)])
    return out


def _chunk(tris: list[_Tri]) -> SkyChunk:
    """One chunk of ``tris``, in the engine's frame.

    ``EmitSkyMesh`` feeds the GTE (camera-space input) a vertex as
    ``(oy - vy, oz - vz, ox + vx)`` and the centre as stored, where world
    ``(x, y, z)`` is ``(-y, -z, x)`` there (as ``WorldToCameraRotate``): a
    vertex is world ``(ox + vx, vy - oy, vz - oz)``, so the origin keeps its
    world x and its negated y and z (``SkyChunk``'s field names follow the
    words, not the world)."""
    verts: dict[Vec3, int] = {}
    colors: dict[Rgb, int] = {}
    faces = []
    for t in tris:
        vi = tuple(verts.setdefault(p, len(verts)) for p in t.pos)
        ci = tuple(colors.setdefault(c, len(colors)) for c in t.colors)
        faces.append(SkyFace(vi, ci))  # ty: ignore[invalid-argument-type]
    lo = [min(p[a] for p in verts) for a in range(3)]
    centre, spread = _spread([d for t in tris for d in t.dirs])
    cx, cy, cz = (round(RADIUS * c) for c in centre)
    return SkyChunk(
        center=(-cy, -cz, cx),
        radius=round(RADIUS * math.cos(math.radians(VIEW_ANGLE + spread))),
        origin=(lo[0], -lo[1], -lo[2]),
        verts=[(p[0] - lo[0], p[1] - lo[1], p[2] - lo[2]) for p in verts],
        colors=list(colors),
        faces=faces,
    )


def _pieces(t: SkyTri, n: int) -> list[SkyTri]:
    """``t`` cut into an ``n`` by ``n`` barycentric grid of triangles, corners
    and colours interpolated across it. Seen from the camera, its corners stay
    on its edges' great circles, so neighbours cut otherwise (or not at all)
    meet it without cracks."""

    def at(i: int, j: int) -> tuple[Vec, Rgb]:
        w = ((n - i - j) / n, i / n, j / n)
        x, y, z = (sum(w[k] * t.corners[k][a] for k in range(3)) for a in range(3))
        r, g, b = (round(sum(w[k] * t.colors[k][a] for k in range(3))) for a in range(3))
        return (x, y, z), (r, g, b)

    out = []
    for i, j in itertools.product(range(n), repeat=2):
        grid = []
        if i + j < n:
            grid.append((at(i, j), at(i + 1, j), at(i, j + 1)))
        if i + j < n - 1:
            grid.append((at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)))
        for (pa, ca), (pb, cb), (pc, cc) in grid:
            out.append(SkyTri((pa, pb, pc), (ca, cb, cc)))
    return out


def _narrow(mesh: SkyMesh, t: SkyTri) -> list[SkyTri]:
    """``t``, or the fewest even pieces of it that each fit a chunk (at most
    ``MAX_SPREAD`` from their middle)."""
    scale = max(math.dist(c, (0.0, 0.0, 0.0)) for c in t.corners)
    for n in range(1, MAX_CUTS + 1):
        pieces = _pieces(t, n) if n > 1 else [t]
        expect(
            all(math.dist(c, (0.0, 0.0, 0.0)) > 1e-6 * scale for p in pieces for c in p.corners),
            f"sky mesh {mesh.name!r}: a triangle passing through the scene's origin, the "
            "camera's place: a sky surrounds it",
        )
        if all(_spread([_unit(c) for c in p.corners])[1] <= MAX_SPREAD for p in pieces):
            return pieces
    spread = _spread([_unit(c) for c in t.corners])[1]
    raise FormatError(
        f"sky mesh {mesh.name!r}: a triangle reaching {spread:.0f} degrees from its "
        f"middle, seen from the scene's origin, too wide to cut into {MAX_CUTS}^2 "
        "pieces narrow enough for a sky chunk: subdivide the mesh"
    )


def on_sphere(mesh: SkyMesh) -> list[_Tri]:
    """``mesh``'s triangles projected onto the sky's sphere, each wider than a
    chunk may be cut into pieces that fit (``_narrow``), refusing any the
    engine cannot draw (degenerate ones dropped)."""
    out = []
    for whole in mesh.tris:
        expect(
            all(any(c for c in v) for v in whole.corners),
            f"sky mesh {mesh.name!r}: a vertex at the scene's origin, the camera's place: "
            "a sky vertex is a direction from it",
        )
        for t in _narrow(mesh, whole):
            dirs = (_unit(t.corners[0]), _unit(t.corners[1]), _unit(t.corners[2]))
            pos = tuple(tuple(round(RADIUS * c) for c in d) for d in dirs)
            if len(set(pos)) < 3:
                continue  # nothing to draw
            mid = _unit(tuple(sum(d[a] for d in dirs) for a in range(3)))  # ty: ignore[invalid-argument-type]
            out.append(_Tri(pos, dirs, t.colors, mid))  # ty: ignore[invalid-argument-type]
    return out


def chunks(meshes: list[SkyMesh]) -> list[SkyChunk]:
    """The sky chunks drawing ``meshes``, each drawn over the ones before it."""
    tris = [on_sphere(m) for m in meshes]
    total = sum(len(t) for t in tris)
    expect(
        total <= MAX_TRIS,
        f"the sky has {total} triangles (wide ones cut to fit sky chunks): at most {MAX_TRIS}",
    )
    out = [_chunk(group) for t in tris for group in _split(t) if group]
    expect(
        len(out) <= MAX_CHUNKS,
        f"the sky needs {len(out)} chunks: at most {MAX_CHUNKS} (fewer triangles, or "
        "fewer vertices and colours in each part of the sky)",
    )
    return out


def _lerp(a: Rgb, b: Rgb, t: float) -> Rgb:
    r, g, bl = (round(x + (y - x) * t) for x, y in zip(a, b, strict=True))
    return r, g, bl


def dome(horizon: Rgb, zenith: Rgb, nadir: Rgb) -> SkyMesh:
    """A sphere round the camera, blending from ``horizon`` to ``zenith`` with
    height (and to ``nadir`` below the horizon): each octant's face cut into a
    barycentric grid."""

    def color(v: Vec) -> Rgb:
        h = _unit(v)[2]
        return _lerp(horizon, zenith, h) if h >= 0 else _lerp(horizon, nadir, -h)

    tris = []
    for sx, sy, sz in itertools.product((1, -1), repeat=3):

        def at(i: int, j: int, sx: int = sx, sy: int = sy, sz: int = sz) -> Vec:
            return sx * i, sy * j, sz * (SUBDIV - i - j)

        for i, j in itertools.product(range(SUBDIV), repeat=2):
            grid = []
            if i + j < SUBDIV:
                grid.append((at(i, j), at(i + 1, j), at(i, j + 1)))
            if i + j < SUBDIV - 1:
                grid.append((at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)))
            for corners in grid:
                tris.append(
                    SkyTri(corners, (color(corners[0]), color(corners[1]), color(corners[2])))
                )
    return SkyMesh("dome", tris)
