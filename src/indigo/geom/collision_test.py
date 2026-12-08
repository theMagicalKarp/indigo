"""geom.collision: collision triangles and the cell grid."""

import pytest

from indigo import collision
from indigo.binio import FormatError
from indigo.geom import collision as geom_collision

CELL = geom_collision.CELL


def _floor_tris(x0: int, y0: int, x1: int, y1: int, z: int) -> list[collision.CollisionTri]:
    return [
        geom_collision.make_tri(t)
        for q in geom_collision.grid_quads(x0, y0, x1, y1, z)
        for t in geom_collision.quad_tris(q)
    ]


def test_floor_grid_lists_every_touched_cell() -> None:
    tris = _floor_tris(CELL, CELL, 3 * CELL, 2 * CELL, CELL + 512)
    coll = geom_collision.collision(tris)
    data = collision.encode(coll)
    assert collision.decode(data) == coll
    # z cell 1 only; on y the floor's edge at 2 * CELL touches cell 2's lower face
    # (listed there), its edge at CELL cell 0's upper face (not listed there)
    zs = coll.grid
    assert [ys is not None for ys in zs] == [False, True]
    listed = {
        (cx, cy): ks for cy, xs in enumerate(zs[1] or []) for cx, ks in enumerate(xs or []) if ks
    }
    for k, t in enumerate(tris):
        for cx, cy, cz in geom_collision.cells_of(t.verts):
            assert cz == 1 and k in listed[(cx, cy)]
    assert all(ks == sorted(ks, reverse=True) for ks in listed.values())


def test_cells_are_half_open() -> None:
    tri = ((CELL, 0, 0), (CELL + 16, 16, 0), (CELL, 32, 0))  # on cell 0's upper x face
    assert list(geom_collision.cells_of(tri)) == [(1, 0, 0)]
    tri = ((0, 0, 0), (CELL, 0, 0), (0, 32, 0))  # reaches cell 1's lower x face
    assert list(geom_collision.cells_of(tri)) == [(0, 0, 0), (1, 0, 0)]


def test_morph_poses_are_listed() -> None:
    tri = ((0, 0, 0), (16, 0, 0), (0, 16, 0))
    far = ((5 * CELL, 0, 0), (5 * CELL + 16, 0, 0), (5 * CELL, 16, 0))
    grid = geom_collision.build_grid([tri], {0: [far]})
    zs = grid[0]
    assert zs is not None and zs[0] is not None
    assert zs[0][0] == [0] and zs[0][5] == [0]


def test_make_tri_puts_the_lowest_vertex_first_and_snaps() -> None:
    t = geom_collision.make_tri(((0, 0, 100), (100, 0, 7), (0, 100, 50)))
    assert t.verts == ((96, 0, 0), (0, 96, 48), (0, 0, 96))
    with pytest.raises(FormatError, match="split it"):
        geom_collision.make_tri(((0, 0, 0), (8192, 0, 0), (0, 16, 0)))


def test_morph_tris_keep_one_corner_first_in_every_pose() -> None:
    # flat, then tilted about x so the corner at +y drops lowest: make_tri alone
    # would start the tilted pose at that corner and the flat one elsewhere
    a, b, c = (0x10000, 0x10000, 0x1000), (0x10800, 0x10000, 0x1000), (0x10000, 0x10800, 0x1000)
    tilted = ((a[0], a[1], 0x1060), (b[0], b[1], 0x1060), (c[0], c[1], 0xFA0))
    flat_key, tilted_key = geom_collision.morph_tris([(a, b, c), tilted])
    assert flat_key == (c, a, b)
    assert tilted_key == (tilted[2], tilted[0], tilted[1])


def test_morph_tris_need_a_corner_lowest_in_every_pose() -> None:
    a, b, c = (0x10000, 0x10000, 0x1000), (0x10800, 0x10000, 0x1000), (0x10000, 0x10800, 0x1000)
    lean_b = (a, (b[0], b[1], 0xF00), c)
    lean_c = (a, b, (c[0], c[1], 0xF00))
    with pytest.raises(FormatError, match="no corner lowest in every keyframe"):
        geom_collision.morph_tris([lean_b, lean_c])
