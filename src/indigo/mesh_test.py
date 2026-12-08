"""mesh: vertex and player-frame encoders."""

import pytest

from indigo import mesh
from indigo.binio import FormatError


def test_model_rejects_unencodable_fields() -> None:
    with pytest.raises(FormatError, match="share a bit"):
        mesh.encode_actor_verts([mesh.FullVertex(1, 0, 0)])  # x and y share bit 21
    with pytest.raises(FormatError, match="first vertex"):
        mesh.encode_actor_verts([mesh.DeltaVertex(0, 0, 0)])
    with pytest.raises(FormatError, match="out of range"):
        mesh.encode_actor_verts([mesh.FullVertex(0, 0, 0), mesh.DeltaVertex(16, 0, 0)])
    with pytest.raises(FormatError, match="share bits"):
        mesh.encode_player_frame(
            mesh.PlayerFrame((0, 0), (0, 0), [[mesh.ShortOp(1, 0, 0)], [], []])
        )
