"""Crude skies: a sphere of gouraud triangles around the camera.

``EmitSkyMesh`` draws sky chunks camera-centred; their vertices are
directions about RADIUS units long. A chunk's vertices are unsigned offsets
from its origin (11 / 11 / 10 bits), so the sphere is split into its eight
octants, each RADIUS across. Colours blend from ``horizon`` to ``zenith``
with height (and to ``nadir`` below the horizon).

A sky needs chunks wherever the engine waits on drawing it: the level
transition's sky tilt only winds down while the active sky has chunks
(``LevelTransition_Draw``), so a portal's destination sky must have some.
"""

from __future__ import annotations

import itertools
import math

from indigo.sky import SkyChunk, SkyFace

Rgb = tuple[int, int, int]
Vec = tuple[float, float, float]

RADIUS = 1000
SUBDIV = 4  # each octant face cut into SUBDIV^2 triangles


def _lerp(a: Rgb, b: Rgb, t: float) -> Rgb:
    r, g, bl = (round(x + (y - x) * t) for x, y in zip(a, b, strict=True))
    return r, g, bl


def _octant(sx: int, sy: int, sz: int, colors: tuple[Rgb, Rgb, Rgb]) -> SkyChunk:
    horizon, zenith, nadir = colors
    # barycentric grid over the octant's face (x, y, z axes signed)
    pts: dict[tuple[int, int], tuple[int, int, int]] = {}
    for i, j in itertools.product(range(SUBDIV + 1), repeat=2):
        if i + j > SUBDIV:
            continue
        k = SUBDIV - i - j
        v: Vec = (sx * i, sy * j, sz * k)
        n = math.sqrt(sum(c * c for c in v))
        pts[i, j] = tuple(round(RADIUS * c / n) for c in v)  # ty: ignore[invalid-assignment]
    keys = list(pts)
    pos = [pts[k] for k in keys]
    index = {k: n for n, k in enumerate(keys)}
    origin = tuple(min(p[a] for p in pos) for a in range(3))
    verts = [(p[0] - origin[0], p[1] - origin[1], p[2] - origin[2]) for p in pos]
    cols = []
    for p in pos:
        h = p[2] / RADIUS
        cols.append(_lerp(horizon, zenith, h) if h >= 0 else _lerp(horizon, nadir, -h))
    faces = []
    for i, j in itertools.product(range(SUBDIV), repeat=2):
        if i + j < SUBDIV:
            faces.append((index[i, j], index[i + 1, j], index[i, j + 1]))
        if i + j < SUBDIV - 1:
            faces.append((index[i + 1, j], index[i + 1, j + 1], index[i, j + 1]))
    if sx * sy * sz < 0:  # keep every octant wound the same way seen from inside
        faces = [(a, c, b) for a, b, c in faces]
    centre = tuple(round(sum(p[a] for p in pos) / len(pos)) for a in range(3))
    radius = max(round(math.dist(p, centre)) for p in pos)
    return SkyChunk(
        centre,  # ty: ignore[invalid-argument-type]
        radius,
        origin,  # ty: ignore[invalid-argument-type]
        verts,
        cols,
        [SkyFace(f, f) for f in faces],
    )


def dome(horizon: Rgb, zenith: Rgb, nadir: Rgb) -> list[SkyChunk]:
    """Eight sky chunks making a sphere round the camera."""
    return [
        _octant(sx, sy, sz, (horizon, zenith, nadir))
        for sx, sy, sz in itertools.product((1, -1), repeat=3)
    ]
