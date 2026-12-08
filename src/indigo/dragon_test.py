"""dragon: encode -> decode round trips."""

from indigo import dragon
from indigo.synth_test import sample_dragon


def test_dragon_round_trip() -> None:
    d = sample_dragon()
    data = dragon.encode(d)
    assert dragon.decode(data + bytes(64)) == d
