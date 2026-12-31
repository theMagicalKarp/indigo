"""The synthesized background sounds."""

from indigo.geom import ambience, samples


def test_voices_are_samples_that_loop_or_end() -> None:
    for slot, (make, loop) in ambience.VOICES.items():
        pcm = make()
        assert pcm == make() and 0x1000 <= max(abs(s) for s in pcm) < 0x8000, hex(slot)
        data = samples.adpcm(pcm, loop)
        assert len(data) < 0x2000, hex(slot)  # small: the bank holds eighty sounds
        assert data[1 - 16] == (3 if loop else samples.TRAILER_FLAGS), hex(slot)


def test_loops_meet_without_a_click() -> None:
    for make, loop in ambience.VOICES.values():
        if loop:
            pcm = make()
            step = max(abs(a - b) for a, b in zip(pcm, pcm[1:], strict=False))
            assert abs(pcm[0] - pcm[-1]) <= step
            assert len(pcm) % samples.BLOCK_SAMPLES == 0 or make is not ambience.hum
