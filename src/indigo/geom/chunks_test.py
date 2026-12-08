"""geom.chunks: world chunks from faces."""

import pytest

from indigo import world_chunks
from indigo.binio import FormatError
from indigo.geom import chunks as geom_chunks
from indigo.geom import collision as geom_collision


def test_degenerate_quads() -> None:
    a, b, c = (0, 0, 0), (256, 0, 0), (0, 256, 0)
    faces = [
        geom_chunks.Face((a, b, c, c), [(1, 1, 1)] * 4),  # repeated corner: a triangle
        geom_chunks.Face((a, a, b, b), [(1, 1, 1)] * 4),  # a line: dropped
    ]
    (ch,) = geom_chunks.build_chunks(faces)
    assert [len(f.verts) for f in ch.detail.faces] == [3]
    assert [len(f.verts) for f in ch.lod.faces] == [3]


def test_chunks_respect_the_lod_limits() -> None:
    faces = [
        geom_chunks.Face((a, d, b, c), [(128, 128, 128)] * 4)
        for a, b, c, d in geom_collision.grid_quads(0, 0, 0x8000, 0x8000, 0x1000, 0x400)
    ]
    out = geom_chunks.build_chunks(faces)
    assert sum(len(c.detail.faces) for c in out) == len(faces)
    for c in out:
        assert len(c.lod.verts) <= geom_chunks.LOD_MAX
        assert len(c.lod.verts) + len(c.lod.colors) + 2 * len(c.lod.faces) <= geom_chunks.LOD_WORDS
        back = world_chunks.decode_chunk(world_chunks.encode_chunk(c), 0)[0]
        assert back == c
        world = [tuple((c.origin[a] + v[a]) * 16 for a in range(3)) for v in c.detail.verts]
        assert all(v[2] == 0x1000 for v in world)


def test_too_many_chunks() -> None:
    faces = [
        geom_chunks.Face(
            ((x, 0, 0), (x, 16, 0), (x + 16, 0, 0)), [(k % 256, k // 256, j) for j in range(3)]
        )
        for k, x in enumerate(range(0, 64 * 16 * 256, 16))
    ]
    with pytest.raises(FormatError, match="world chunks"):
        geom_chunks.build_chunks(faces)


def test_large_chunks_get_a_clustered_lod() -> None:
    faces = [
        geom_chunks.Face((a, d, b, c), [((a[0] // 64) % 256, (a[1] // 64) % 256, 9)] * 4)
        for a, b, c, d in geom_collision.grid_quads(0, 0, 0x1000, 0x1000, 0x800, 0x100)
    ]
    out = geom_chunks.build_chunks(faces)
    assert sum(len(c.detail.faces) for c in out) == len(faces)
    big = [c for c in out if len(c.detail.verts) > geom_chunks.LOD_MAX]
    assert big
    for c in out:
        assert len(c.detail.verts) <= geom_chunks.DETAIL_MAX
        assert len(c.lod.verts) <= geom_chunks.LOD_MAX and len(c.lod.colors) <= geom_chunks.LOD_MAX
        assert world_chunks.decode_chunk(world_chunks.encode_chunk(c), 0)[0] == c
    for c in big:
        assert 0 < len(c.lod.faces) <= len(c.detail.faces)
