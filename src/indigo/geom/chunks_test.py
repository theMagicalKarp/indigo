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


def _edge_offsets(f: world_chunks.DetailFace) -> list[int]:
    """A face's neighbour offsets, decoded from its words as the renderer
    reads them (signed 12 bits each, in ``link_faces``' edge order)."""
    w2 = f.texture | f.rotation << 8 | f.tex_aux << 10 | (f.alt_texture & 0xFF) << 24
    w3 = f.flags | f.aux << 8
    raw = [w2 >> 20, w3 >> 8, w3 >> 20] + ([w2 >> 8] if len(f.verts) == 4 else [])
    return [(r & 0xFFF) - ((r & 0x800) << 1) for r in raw]


def test_faces_link_to_their_edge_neighbours_across_chunks() -> None:
    # a row of quads split over two chunks (one per CHUNK_EDGE column), and a
    # triangle off the end
    e = geom_chunks.CHUNK_EDGE
    xs = [e - 0x800, e - 0x400, e, e + 0x400, e + 0x800]
    grey = [(128, 128, 128)] * 4
    faces = [
        geom_chunks.Face(((x0, 0, 0), (x1, 0, 0), (x0, 0x400, 0), (x1, 0x400, 0)), grey)
        for x0, x1 in zip(xs, xs[1:], strict=False)
    ]
    end = xs[-1]
    faces.append(geom_chunks.Face(((end, 0, 0), (end + 0x400, 0, 0), (end, 0x400, 0)), grey[:3]))
    chunks = geom_chunks.build_chunks(faces)
    assert len(chunks) == 2
    assert geom_chunks.link_faces(chunks, [-1, -1]) == 0
    assert [c.ot_offset for c in chunks] == [1, 1 + len(chunks[0].detail.faces)]

    def world(c: world_chunks.WorldChunk, f: world_chunks.DetailFace) -> set:
        return {tuple(c.origin[k] + c.detail.verts[v][k] for k in range(3)) for v in f.verts}

    slots = {c.ot_offset + i: world(c, f) for c in chunks for i, f in enumerate(c.detail.faces)}
    linked = 0
    for c in chunks:
        for i, f in enumerate(c.detail.faces):
            me = c.ot_offset + i
            for d in _edge_offsets(f):
                if d:
                    assert len(slots[me] & slots[me + d]) == 2  # they share an edge
                    linked += 1
    assert linked == 2 * 4  # 4 shared edges, linked from both sides
    # a mover's faces do not link to still ones
    assert geom_chunks.link_faces(chunks, [-1, 0]) == 0
    assert sum(d != 0 for c in chunks for f in c.detail.faces for d in _edge_offsets(f)) < 8


def test_faces_past_the_slot_table_are_left_unlinked(monkeypatch) -> None:
    grey = [(128, 128, 128)] * 4
    xs = [0, 0x400, 0x800]
    faces = [
        geom_chunks.Face(((x0, 0, 0), (x1, 0, 0), (x0, 0x400, 0), (x1, 0x400, 0)), grey)
        for x0, x1 in zip(xs, xs[1:], strict=False)
    ]
    chunks = geom_chunks.build_chunks(faces)
    monkeypatch.setattr(geom_chunks, "FACE_SLOTS", 2)
    assert geom_chunks.link_faces(chunks, [-1] * len(chunks)) == 2  # one edge, both sides
    assert all(c.ot_offset == 0 for c in chunks)
    assert not any(d for c in chunks for f in c.detail.faces for d in _edge_offsets(f))
