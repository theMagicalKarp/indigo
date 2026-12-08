"""geom.samples: synthesized ADPCM sound samples."""

from indigo import sample_bank
from indigo.geom import samples as geom_samples


def test_adpcm_block_layout() -> None:
    pcm = geom_samples.tone(440.0, 100)
    one = geom_samples.adpcm(pcm)
    assert one[:16] == bytes(16) and one[-15] == geom_samples.TRAILER_FLAGS
    assert sample_bank.sample_length(one, 0, loop=False) == len(one)
    loop = geom_samples.adpcm(pcm, loop=True)
    flags = [loop[k + 1] for k in range(16, len(loop), 16)]
    assert flags == [6, 2, 2, 3]
    assert sample_bank.sample_length(loop, 0, loop=True) == len(loop)
