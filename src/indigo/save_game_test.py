"""The save image a run with progress starts from."""

import struct

import pytest

from indigo import game, save_game
from indigo.binio import FormatError


def test_a_finished_world_is_saved_with_all_its_levels_count() -> None:
    save = save_game.finished([1, 2, 3], 40)
    assert len(save) == save_game.SIZE and save[save_game.LEVEL_ID] == 40
    gems = struct.unpack_from("<36h", save, save_game.GEMS)
    wisps = save[save_game.WISPS : save_game.WISPS + 36]
    eggs = save[save_game.EGGS : save_game.EGGS + save_game.EGG_LEVELS]
    assert (sum(wisps), sum(gems), sum(eggs)) == (46, 5500, 12)
    assert gems[game.level_index(33)] == 500 and gems[game.level_index(40)] == 0
    assert save[save_game.EXITED + game.level_index(35)] == 1
    assert save[save_game.EXITED + game.level_index(41)] == 0
    assert list(save[save_game.BALLOONISTS :][: save_game.WORLDS]) == [2, 2, 2, 0, 0, 0]
    # a finished flight has nothing more to pay; the next world's has
    assert list(save[save_game.BONUS_PAID :][:25]) == [1] * 15 + [0] * 10


def test_a_save_ends_with_its_byte_sum() -> None:
    save = save_game.finished([], 10)
    (stored,) = struct.unpack_from("<i", save, save_game.CHECKSUM)
    assert stored == sum(save[: save_game.CHECKSUM]) == 10 + 10 + 10 + 1 + 4 + 2


def test_only_six_worlds_can_be_finished() -> None:
    with pytest.raises(FormatError, match="no world 7"):
        save_game.finished([7], 10)


def test_a_finished_world_can_have_levels_left_to_find() -> None:
    save = save_game.finished(range(1, 7), 60, but=[60, 64])
    gems = struct.unpack_from("<36h", save, save_game.GEMS)
    assert (sum(save[save_game.WISPS :][:36]), sum(gems)) == (78, 11800)
    assert save[save_game.VISITED + game.level_index(64)] == 0
