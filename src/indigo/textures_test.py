"""textures: encode -> decode round trips."""

from indigo import textures
from indigo.synth_test import sample_texture


def test_textures_round_trip() -> None:
    texs = [
        sample_texture(),
        textures.WorldTexture(
            [textures.UvPair(1, 2, 3, 4, 5, 6)] * 2, [textures.UvPair(0, 0, 0, 0, 0, 0)] * 21
        ),
    ]
    data = textures.encode(texs)
    assert textures.decode(data) == texs
