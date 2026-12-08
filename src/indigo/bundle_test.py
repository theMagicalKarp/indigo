"""bundle: encode -> decode round trips."""

from indigo import bundle, sample_bank
from indigo.binio import SECTOR
from indigo.synth_test import sample_bundle


def test_bundle_round_trip() -> None:
    world = sample_bundle()
    data = bundle.encode(world)
    assert len(data) % SECTOR == 0
    assert bundle.decode(data, spu=sample_bank.spu_image(world.sample_bank)) == world
