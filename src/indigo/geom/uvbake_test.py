"""UV-baked world textures (geom.uvbake): the renderer's view of a baked record."""

import pytest

from indigo.binio import FormatError
from indigo.builder import Level
from indigo.geom import chunks as geom_chunks
from indigo.geom import collision as geom_collision
from indigo.geom import textures as geom_textures
from indigo.geom import uvbake
from indigo.textures import UvPair, WorldTexture

RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
Z = 0x1000  # floor height: above level 10's death plane


def _quadrants() -> uvbake.Source:
    """32 x 32: red top-left, green top-right, blue bottom-left, white bottom-right."""
    px = []
    for y in range(32):
        for x in range(32):
            px.append(((RED, GREEN), (BLUE, WHITE))[y // 16][x // 16] + (255,))
    return uvbake.Source(32, 32, px)


def _texel(pages: list[bytes], pair: UvPair, du: int, dv: int) -> tuple[int, int, int]:
    """The colour the GPU reads at texel offset (du, dv) from ``pair``'s corner."""
    page = (pair.tpage >> 4) & 1
    u, v = pair.u0 + du, pair.v0 + dv
    x = (pair.tpage & 0xF) * 64 - geom_textures.VRAM_X + u // 4
    word = int.from_bytes(pages[page][2 * (v * geom_textures.PAGE_W + x) :][:2], "little")
    k = (word >> (4 * (u % 4))) & 0xF
    cx, cy = (pair.clut & 0x3F) * 16 - geom_textures.VRAM_X, pair.clut >> 6
    c = int.from_bytes(
        pages[cy // 256][2 * ((cy % 256) * geom_textures.PAGE_W + cx + k) :][:2], "little"
    )
    return (c & 31) << 3, (c >> 5 & 31) << 3, (c >> 10 & 31) << 3


def _drawn(
    pages: list[bytes], rec: WorldTexture, tu: float, tv: float, n: int
) -> tuple[int, int, int]:
    """What RenderWorldChunks draws at T (tu, tv) with the face subdivided
    n x n (1: far), as measured off the native build's GPU packets."""
    if n == 1:
        return _texel(pages, rec.lod[1], round(31 * tu), round(31 * tv))
    r, c = int(tv * n), int(tu * n)
    pair = rec.detail[(1 if n == 2 else 5) + r * n + c]
    size = 31 if n == 2 else 15
    a, b = tu * n - c, tv * n - r
    # orientation entries 12 / 4 (tpage bits 12..15): transposed
    assert pair.tpage >> 12 == (0xC if n == 2 else 0x4) and pair.u1 == pair.u0 + size
    return _texel(pages, pair, round(size * b), round(size * a))


def test_baked_record_draws_the_source_at_every_level() -> None:
    src = _quadrants()
    # the triangle's UVs cover the image's top-left half: T (tu, tv) -> UV (tu, tv)
    rec = uvbake.Record(
        0, ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)), ((1.0, 1.0), (0.0, 1.0), (1.0, 0.0))
    )
    detail, tile = uvbake.bake(src, rec)
    packed = geom_textures.pack([], records=[(detail, tile)])
    (wt,) = packed.textures
    assert wt.detail[0] == wt.lod[0] == wt.lod[1]  # whole-texture pair: the far tile
    for n in (1, 2, 4):
        for (tu, tv), want in (
            ((0.2, 0.2), RED),
            ((0.8, 0.1), GREEN),
            ((0.1, 0.8), BLUE),
            ((0.8, 0.8), WHITE),  # the upper half: the rotation-2 triangle
        ):
            got = _drawn(packed.pages, wt, tu, tv, n)
            # 16 colours for the blended edges too: the nearest test colour
            near = min(
                (RED, GREEN, BLUE, WHITE),
                key=lambda c: sum((a - b) ** 2 for a, b in zip(c, got, strict=True)),
            )
            assert near == want, (n, tu, tv, got)


def _shift(uvs: uvbake.TriUV, du: float) -> uvbake.TriUV:
    a, b, c = ((u + du, v) for u, v in uvs)
    return a, b, c


def _grid_faces(tile: int, rotate: bool = False) -> list[uvbake.UvFace]:
    faces = []
    for q in geom_collision.grid_quads(0, 0, 0x1000, 0x1000, 0, 0x400):
        a, b, c, d = q
        for tri in ((a, b, c), (a, c, d)):
            order = (tri[0], tri[2], tri[1])
            # sheared (v runs on with u): no triangle sits on a UV box's corners (_tile)
            p, q, r = (
                ((y if rotate else x) / tile, (x + y if rotate else y + x) / tile)
                for x, y, _ in order
            )
            faces.append(uvbake.UvFace(len(faces), 0, order, (p, q, r)))
    return faces


def test_quad_halves_pair_across_the_diagonal_and_tiles_dedupe() -> None:
    faces = _grid_faces(0x800)  # 2 x 2 quads per texture repeat
    out = uvbake.assign(faces, 128)
    assert len(out.records) == 4 and all(r.upper is not None for r in out.records)
    for f in faces:
        rec, rot, turn = out.faces[f.face]
        assert rot in (0, 2)
        # the corner first after the turn is opposite the diagonal (a right angle)
        o, p, q = (f.verts[(turn + k) % 3] for k in range(3))
        assert (p[0] - o[0]) * (q[0] - o[0]) + (p[1] - o[1]) * (q[1] - o[1]) == 0


def test_tile_triangles_share_their_tile_record() -> None:
    # one whole UV tile per quad, both diagonals, both handednesses, shifted by
    # whole tiles: every triangle lands on the tile's record for its handedness
    faces = []
    for n, q in enumerate(geom_collision.grid_quads(0, 0, 0x1000, 0x1000, 0, 0x400)):
        a, b, c, d = q
        tris = ((a, b, c), (a, c, d)) if n % 2 else ((a, b, d), (b, c, d))
        for tri in tris:
            order = (tri[0], tri[2], tri[1])
            uvs = []
            for x, y, _ in order:
                tu, tv = (x - a[0]) // 0x400 + n, (y - a[1]) // 0x400
                uvs.append((tv, tu) if n % 3 == 0 else (tu, tv))
            faces.append(uvbake.UvFace(len(faces), 0, order, tuple(uvs)))  # ty: ignore[invalid-argument-type]
    out = uvbake.assign(faces, 128)
    assert len(out.records) <= 4
    for f in faces:
        rec, rot, turn = out.faces[f.face]
        r = out.records[rec]
        assert rot in (0, 2)
        want = r.lower if rot == 0 else r.upper
        assert want is not None
        # the turned UVs are the record's half, a whole-tile shift away
        turned = f.uvs[turn:] + f.uvs[:turn]
        shifts = {(u - wu, v - wv) for (u, v), (wu, wv) in zip(turned, want, strict=True)}
        assert len(shifts) == 1 and all(d == round(d) for d in shifts.pop())


def test_uvs_that_do_not_run_on_do_not_pair() -> None:
    faces = _grid_faces(0x800)
    a, b = faces[0], faces[1]  # one quad's halves
    b.uvs = _shift(b.uvs, 0.5)  # half a tile off: a seam
    out = uvbake.assign([a, b], 128)
    assert [r.upper for r in out.records] == [None, None]


def test_over_the_limit_leftovers_share_records() -> None:
    faces = _grid_faces(0x800)[:6]
    for k, f in enumerate(faces):  # break every pair: six singles, all different
        f.uvs = _shift(f.uvs, 0.1 * k + 0.05 * (k % 2))
    assert len(uvbake.assign(faces, 128).records) == 6
    out = uvbake.assign(faces, 3)
    assert len(out.records) == 3 and all(r.upper is not None for r in out.records)


def test_world_texture_limit_is_an_error() -> None:

    lvl = Level()
    src = lvl.source(_quadrants())
    for k in range(260):  # unrelated triangles, each its own layout: over 128 even paired
        x, y = 0x400 * (k % 16), 0x400 * (k // 16)
        tri = ((x, y, Z), (x, y + 0x100, Z), (x + 0x100, y, Z))
        uvs = ((k / 997, 0.0), (k / 997, 0.5), (k / 997 + 0.5, 0.0))
        lvl.add_uv_face(geom_chunks.Face(tri, [(128, 128, 128)] * 3), src, uvs)
        lvl.add_collision_tri(tri)
    lvl.spawn_on(0x100, 0x100, Z)
    with pytest.raises(FormatError, match=r"world textures, at most 128 .*UV-baked"):
        lvl.build()


def test_a_records_two_halves_draw_as_one_quad() -> None:
    lvl = Level()
    src = lvl.source(_quadrants())
    a, b, c, d = (0x1000, 0x1000, Z), (0x1400, 0x1000, Z), (0x1400, 0x1400, Z), (0x1000, 0x1400, Z)
    uv = {a: (0.0, 0.0), b: (1.0, 0.0), c: (1.0, 1.0), d: (0.0, 1.0)}
    for tri in ((a, b, c), (a, c, d)):
        order = (tri[0], tri[2], tri[1])
        uvs = (uv[order[0]], uv[order[1]], uv[order[2]])
        lvl.add_uv_face(geom_chunks.Face(order, [(128, 128, 128)] * 3), src, uvs)
        lvl.add_collision_tri(tri)
    # a lone triangle stays one
    tri = ((0x2000, 0x1000, Z), (0x2000, 0x1100, Z), (0x2100, 0x1000, Z))
    lvl.add_uv_face(
        geom_chunks.Face(tri, [(128, 128, 128)] * 3), src, ((0.0, 0.0), (0.0, 0.3), (0.2, 0.0))
    )
    lvl.add_collision_tri(tri)
    lvl.spawn_on(0x1200, 0x1200, Z)
    chunks = lvl.build().slot.bundle.chunks
    assert sorted(len(f.verts) for ch in chunks for f in ch.detail.faces) == [3, 4]
