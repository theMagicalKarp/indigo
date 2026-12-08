"""model: actor, simple and player models, encode -> decode round trips."""

import pytest

from indigo import model
from indigo.binio import Spans
from indigo.synth_test import (
    sample_actor_model,
    sample_player_model,
    sample_player_stream,
    sample_simple_model,
)


@pytest.mark.parametrize("make", [sample_actor_model, sample_simple_model, sample_player_model])
def test_model_round_trip(make) -> None:  # noqa: ANN001
    m = make()
    data = model.encode_model(m)
    assert model.decode_model(data) == m
    assert model.encode_model(model.decode_model(data)) == data


def test_player_stream_round_trip() -> None:
    stream = sample_player_stream()
    data = model.encode_player_stream(stream)
    assert model.decode_player_stream(data) == stream


def test_last_model_ending_in_zeros_decodes() -> None:
    m = sample_actor_model()
    data = model.encode_model(m)
    m.blocks[9], m.blocks[10] = m.blocks[10], m.blocks[9]
    m.collision[0] = model.CollisionRef(10)
    anim = m.blocks[0]
    assert isinstance(anim, model.ActorAnim)
    anim.far_faces = 9
    data = model.encode_model(m)
    assert data.endswith(bytes(4))  # the capsule's event word
    chunk = data + bytes(64)
    back, end = model.decode_last(chunk, 0, model.decode_model, Spans())
    assert back == m and end == len(data)
