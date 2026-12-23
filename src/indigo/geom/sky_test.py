"""Skies as sky chunks: the engine's frame and limits."""

import math

import pytest

from indigo import sky
from indigo.binio import FormatError
from indigo.geom import sky as geom_sky
from indigo.geom.sky import RADIUS, SkyMesh, SkyTri

WHITE = (255, 255, 255)


def _world(ch: sky.SkyChunk) -> list[tuple[int, int, int]]:
    """A decoded chunk's vertices in world axes, as ``EmitSkyMesh`` places them."""
    ox, oy, oz = ch.origin
    return [(ox + x, y - oy, z - oz) for x, y, z in ch.verts]


def _cap(direction: tuple[float, float, float], n: int = 6, size: float = 0.05) -> list[SkyTri]:
    """A fan of ``n`` small triangles round ``direction``, each corner coloured
    by its index."""
    d = direction
    u = (-d[1], d[0], 0.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0)
    v = (d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0])

    def at(k: int) -> tuple[float, float, float]:
        c, s = size * math.cos(2 * math.pi * k / n), size * math.sin(2 * math.pi * k / n)
        return d[0] + c * u[0] + s * v[0], d[1] + c * u[1] + s * v[1], d[2] + c * u[2] + s * v[2]

    return [SkyTri((d, at(k), at(k + 1)), (WHITE, (k, 0, 0), (k + 1, 0, 0))) for k in range(n)]


def test_a_chunk_decodes_to_its_directions_in_world_axes() -> None:
    d = (0.6, -0.48, 0.64)  # up, east, south
    (ch,) = geom_sky.chunks([SkyMesh("cap", _cap(d))])
    ch = sky.decode(sky.encode(sky.Sky(0, [ch]))).chunks[0]
    for p in _world(ch):
        assert math.dist(p, (0, 0, 0)) == pytest.approx(RADIUS, abs=2)
        assert sum(a * b for a, b in zip(p, d, strict=True)) / RADIUS > 0.99
    # the cull centre in the GTE's input frame, (-y, -z, x) of the direction, on
    # the sphere; the chunk drawn only within the view's reach of it
    cx, cy, cz = ch.center
    assert (cz, -cx, -cy) == pytest.approx(tuple(RADIUS * c for c in d), abs=8)
    assert 0 < ch.radius < RADIUS * math.cos(math.radians(geom_sky.VIEW_ANGLE))
    # faces keep their corners' colours
    for f in ch.faces:
        assert {ch.colors[c] for c in f.colors} >= {WHITE}


def test_the_dome_is_lit_from_above() -> None:
    zenith, horizon, nadir = (10, 20, 30), (200, 210, 220), (0, 0, 0)
    chunks = geom_sky.chunks([geom_sky.dome(horizon, zenith, nadir)])
    seen = {}
    for ch in chunks:
        pts = _world(ch)
        for f in ch.faces:
            for v, c in zip(f.verts, f.colors, strict=True):
                seen[pts[v]] = ch.colors[c]
    assert seen[(0, 0, RADIUS)] == zenith and seen[(0, 0, -RADIUS)] == nadir
    assert seen[(RADIUS, 0, 0)] == horizon == seen[(0, -RADIUS, 0)]
    assert sum(len(ch.faces) for ch in chunks) == 8 * geom_sky.SUBDIV**2


def test_chunks_keep_the_engine_limits_and_the_meshes_order() -> None:
    # every corner its own colour: a chunk's colours run out first
    def at(lat: float, lon: float) -> tuple[float, float, float]:
        a, b = math.radians(lat), math.radians(lon)
        return math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)

    tris = []
    for lat in range(-60, 61, 4):
        for lon in range(0, 360, 3):
            col = (lat + 90, lon % 256, lon // 256)
            tris.append(SkyTri((at(lat, lon), at(lat, lon + 2), at(lat + 2, lon)),
                               (col, (col[0], col[1], 7), (col[0], col[1], 9))))  # fmt: skip
    clouds = _cap((1.0, 0.0, 0.2))
    chunks = geom_sky.chunks([SkyMesh("dome", tris), SkyMesh("clouds", clouds)])
    assert sum(len(c.faces) for c in chunks) == len(tris) + len(clouds)
    assert len(chunks) <= geom_sky.MAX_CHUNKS
    for ch in chunks:
        assert len(ch.verts) <= geom_sky.MAX_VERTS and len(ch.colors) <= geom_sky.MAX_COLORS
        sky.encode_chunk(ch)  # fits the format
    # the clouds come last: drawn over the dome
    assert len(chunks[-1].faces) == len(clouds)
    assert {c for c in chunks[-1].colors} == {c for t in clouds for c in t.colors}


def test_wide_triangles_are_cut_into_pieces_that_fit() -> None:
    # an octant (55 degrees from its middle) and a thinner neighbour on its edge
    red, green, blue = (255, 0, 0), (0, 255, 0), (0, 0, 255)
    wide = SkyTri(((1, 0, 0), (0, 1, 0), (0, 0, 1)), (red, green, blue))
    thin = SkyTri(((1, 0, 0), (0.7, 0.7, -0.1), (0, 1, 0)), (red, red, green))
    chunks = geom_sky.chunks([SkyMesh("wide", [wide, thin])])
    faces = [(_world(ch), ch, f) for ch in chunks for f in ch.faces]
    assert len(faces) == 3**2 + 2**2  # the fewest even cuts that fit each
    seen = {}
    for pts, ch, f in faces:
        corners = [pts[v] for v in f.verts]
        dirs = [(x / RADIUS, y / RADIUS, z / RADIUS) for x, y, z in corners]
        assert geom_sky._spread(dirs)[1] <= geom_sky.MAX_SPREAD
        for p, c in zip(corners, f.colors, strict=True):
            seen[p] = ch.colors[c]
    # the corners keep their colours, the pieces' blend between them
    assert seen[(RADIUS, 0, 0)] == red and seen[(0, 0, RADIUS)] == blue
    edge = [p for p in seen if p[2] == 0 and p[0] > 0 and p[1] > 0 and p in seen]
    mid = min(edge, key=lambda p: abs(p[0] - p[1]))
    assert seen[mid] == (128, 128, 0)
    # every cut point on the shared edge lies on its great circle (z = 0): no cracks
    assert all(abs(p[2]) <= 1 for p in edge)


def test_triangles_about_one_centre_are_each_kept_once() -> None:
    # found by search: rounding puts the second nearer the first's centre than itself
    flat = (WHITE, WHITE, WHITE)
    big = SkyTri(((-0.14, -0.21, 0.22), (-0.18, -0.11, 0.26), (-0.28, -0.28, 0.42)), flat)
    small = SkyTri(((-0.17, -0.205, 0.26), (-0.19, -0.155, 0.28), (-0.24, -0.24, 0.36)), flat)
    chunks = geom_sky.chunks([SkyMesh("sun", [big, small])])
    assert sum(len(ch.faces) for ch in chunks) == 2


def test_sky_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    flat = (WHITE, WHITE, WHITE)
    with pytest.raises(FormatError, match="'s1': a vertex at the scene's origin"):
        geom_sky.chunks([SkyMesh("s1", [SkyTri(((0, 0, 0), (1, 0, 0), (0, 1, 0)), flat)])])
    around = SkyTri(((1, 0, -1), (-1, 1, -1), (-1, -1, -1)), flat)  # under the camera: fine
    geom_sky.chunks([SkyMesh("around", [around])])
    through = SkyTri(((1, 0, 0), (-1, 1, 0), (-1, -1, 0)), flat)
    with pytest.raises(FormatError, match="'through': a triangle passing through the scene's"):
        geom_sky.chunks([SkyMesh("through", [through])])
    monkeypatch.setattr(geom_sky, "MAX_CUTS", 2)
    with pytest.raises(FormatError, match="'big': a triangle reaching 5[0-9] degrees.*subdivide"):
        geom_sky.chunks([SkyMesh("big", [SkyTri(((1, 0, 0), (0, 1, 0), (0, 0, 1)), flat)])])
    monkeypatch.undo()
    many = [SkyTri(((1, 0, 0), (1, 0.01, 0), (1, 0, 0.01)), flat)] * (geom_sky.MAX_TRIS + 1)
    with pytest.raises(FormatError, match=f"{geom_sky.MAX_TRIS + 1} triangles .*: at most"):
        geom_sky.chunks([SkyMesh("many", many)])
    monkeypatch.setattr(geom_sky, "MAX_CHUNKS", 1)
    with pytest.raises(FormatError, match="needs 2 chunks: at most 1"):
        geom_sky.chunks([SkyMesh("a", _cap((1, 0, 0))), SkyMesh("b", _cap((0, 1, 0)))])
