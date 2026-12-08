"""sky: encode -> decode round trips."""

from indigo import sky
from indigo.synth_test import sample_sky


def test_sky_round_trip() -> None:
    s = sample_sky()
    data = sky.encode(s)
    assert sky.decode(data) == s
    assert sky.encode(sky.decode(data)) == data
