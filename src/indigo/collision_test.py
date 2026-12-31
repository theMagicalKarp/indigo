"""collision: encode -> decode round trips."""

import pytest

from indigo import collision
from indigo.binio import FormatError
from indigo.synth_test import sample_floor


def test_collision_round_trip() -> None:
    coll = sample_floor()
    data = collision.encode(coll)
    assert collision.decode(data) == coll
    assert collision.encode(collision.decode(data)) == data


def test_collision_empty() -> None:
    coll = collision.Collision()
    assert collision.decode(collision.encode(coll)) == coll


def test_collision_rejects_unencodable_geometry() -> None:
    off_grid = collision.Collision([collision.CollisionTri(((0, 0, 8), (0, 0, 8), (0, 0, 8)))])
    with pytest.raises(FormatError, match="multiple of 16"):
        collision.encode(off_grid)
    upside = collision.Collision([collision.CollisionTri(((0, 0, 32), (0, 0, 0), (0, 0, 32)))])
    with pytest.raises(FormatError, match="vertex 0 lowest"):
        collision.encode(upside)
    o = (0, 0, 0)
    gap = collision.Collision(
        [collision.CollisionTri((o, o, o)), collision.CollisionTri((o, o, o), ground_code=1)]
    )
    with pytest.raises(FormatError, match="prefix"):
        collision.encode(gap)


def test_a_morph_key_has_signed_z_deltas() -> None:
    # a wall: its corners up and down; the engine (ResetWorldChunkAnimations)
    # reads z like x and y, 9-bit signed deltas from bit 14, and no flags
    wall = ((0, 0, 1600), (0, 160, 0), (0, 0, 0))
    wx, wy, wz = collision._pack_morph_tri(wall)
    assert (wx, wy, wz & 0x3FFF) == (0, 10 << 14, 100)
    assert collision._sext((wz >> 14) & 0x1FF, 9) == collision._sext((wz >> 23) & 0x1FF, 9) == -100
    assert collision._unpack_morph_tri(wx, wy, wz) == wall
