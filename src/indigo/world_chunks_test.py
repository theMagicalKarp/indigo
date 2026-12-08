"""world_chunks: encode -> decode round trips."""

import pytest

from indigo import world_chunks
from indigo.binio import FormatError
from indigo.synth_test import sample_chunk


def test_world_chunks_round_trip() -> None:
    chunks = [
        sample_chunk(),
        world_chunks.WorldChunk(
            (0, 0, 0), 0, 0, (0, 0, 0), 0, world_chunks.LodMesh(), world_chunks.DetailMesh()
        ),
    ]
    data = world_chunks.encode(chunks)
    assert world_chunks.decode(data) == chunks
    assert world_chunks.encode(world_chunks.decode(data)) == data


def test_world_chunks_reject_bad_meshes() -> None:
    ch = sample_chunk()
    ch.lod.faces.append(world_chunks.LodFace((0, 1, 64), (0, 0, 0)))
    with pytest.raises(FormatError, match="index 64 out of range"):
        world_chunks.encode([ch])
    ch = sample_chunk()
    ch.detail.faces.append(world_chunks.DetailFace((0, 1, 2, 2), (0, 0, 0, 0)))
    with pytest.raises(FormatError, match="quad with equal"):
        world_chunks.encode([ch])
    ch = sample_chunk()
    ch.detail.faces.append(world_chunks.DetailFace((0, 1, 2), (0, 0, 0, 0)))
    with pytest.raises(FormatError, match="one colour index per vertex"):
        world_chunks.encode([ch])
