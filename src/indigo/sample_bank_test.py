"""sample_bank: encode -> decode round trips."""

import pytest

from indigo import sample_bank
from indigo.binio import FormatError
from indigo.synth_test import sample_sound_bank


def test_sample_bank_round_trip() -> None:
    bank = sample_sound_bank()
    data = sample_bank.encode(bank)
    spu = sample_bank.spu_image(bank) + bytes(64)
    assert sample_bank.decode(data, spu) == bank


def test_sample_bank_rejects_shared_sample_with_mixed_loop() -> None:
    bank = sample_sound_bank()
    bank.entries[2].loop = 1
    with pytest.raises(FormatError, match="disagree on loop"):
        sample_bank.decode(sample_bank.encode(bank), sample_bank.spu_image(bank))
