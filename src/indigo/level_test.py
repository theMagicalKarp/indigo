"""level: encode -> decode round trips."""

from indigo import level
from indigo.binio import SECTOR
from indigo.synth_test import (
    sample_actor_model,
    sample_archive,
    sample_bundle,
    sample_dragon,
    sample_player_stream,
    sample_simple_model,
)


def test_level_slot_round_trip() -> None:
    ext = level.DataExt(
        [
            level.StreamedModel(0, sample_player_stream()),
            level.StreamedModel(405, sample_simple_model()),
            level.StreamedModel(7, sample_actor_model()),
        ],
        file_order=[0, 2, 1],
        leading_zeros=0x10,
    )
    slot = level.LevelSlot(
        tim_pages=[bytes(level.TIM_PAGE_BYTES), b"\x01" * level.TIM_PAGE_BYTES],
        bundle=sample_bundle(),
        data_ext=ext,
        archive=sample_archive(),
        dragon_chunks=[sample_dragon(), sample_dragon()],
    )
    data = level.encode(slot)
    assert len(data) % SECTOR == 0
    back = level.decode(data)
    assert back.data_ext == slot.data_ext
    assert back.bundle == slot.bundle
    assert back.archive == slot.archive
    assert back.dragon_chunks == slot.dragon_chunks
    assert level.encode(back) == data
