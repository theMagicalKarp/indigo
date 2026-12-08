"""pete: encode -> decode round trips."""

from indigo import pete
from indigo.synth_test import sample_actor_model, sample_player_model


def test_pete_round_trip() -> None:
    directory = pete.MeshDirectory(
        [
            pete.ResidentModel(0, sample_player_model()),
            pete.ResidentModel(0x55, sample_actor_model()),
        ]
    )
    data = pete.encode(directory)
    assert pete.decode(data) == directory
    stale = pete.MeshDirectory(directory.models, payload_size=0x1234)
    assert pete.decode(pete.encode(stale)) == stale
