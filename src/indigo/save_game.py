"""The game's save image (open-spyro ``include/save_game.h``), for a run that starts
with progress (the native build's ``debug.start.save``).

``finished`` makes the one a player has who found all there is in some worlds: every
wisp, gem and egg their levels count (``game.LEVEL_TOTALS``), each level visited and
left, each flight's bonuses paid and the balloonists of those worlds flown with.
"""

from __future__ import annotations

import struct
from collections.abc import Collection, Iterable

from indigo import game
from indigo.binio import expect

SIZE = 0x600
WORLDS = 6
EGG_LEVELS = 18  # the levels a save counts eggs for: worlds 1 to 3
FLIGHT_BONUSES = 5  # a flight's: four classes of target and all of them

LEVEL_ID, SFX_VOLUME, MUSIC_VOLUME, VIBRATION = 0x00, 0x01, 0x02, 0x03
EXTRA_LIVES = 0x0B
BONUS_PAID = 0x24
VISITED, EXITED, WISPS, GEMS, EGGS = 0x40, 0x64, 0x88, 0xAC, 0xF4
BALLOONISTS = 0x106
CHECKSUM = 0x58C  # the byte sum of all before it

FULL_VOLUME = 10  # a new game's
LIVES = 4  # a loaded game has no fewer
BALLOONIST_OPEN = 2


def checksum(image: bytes) -> int:
    return sum(image[:CHECKSUM])


def finished(worlds: Iterable[int], level_id: int, but: Collection[int] = ()) -> bytes:
    """The save of a game in ``level_id`` with everything found in ``worlds`` (1 to 6),
    ``but`` for the levels never entered."""
    out = bytearray(SIZE)
    out[LEVEL_ID] = level_id
    out[SFX_VOLUME] = out[MUSIC_VOLUME] = FULL_VOLUME
    out[VIBRATION] = 1
    out[EXTRA_LIVES] = LIVES
    out[BALLOONISTS] = BALLOONIST_OPEN  # level 10's, as in a new game
    for world in worlds:
        expect(1 <= world <= WORLDS, f"no world {world}")
        out[BALLOONISTS + world - 1] = BALLOONIST_OPEN
        for k, (wisps, gems, eggs) in game.LEVEL_TOTALS.items():
            if k // 10 != world or k in but:
                continue
            i = game.level_index(k)
            out[VISITED + i] = out[EXITED + i] = 1
            out[WISPS + i] = wisps
            struct.pack_into("<h", out, GEMS + 2 * i, gems)
            if i < EGG_LEVELS:
                out[EGGS + i] = eggs
            if k in game.FLIGHT_LEVELS:
                at = BONUS_PAID + FLIGHT_BONUSES * (world - 1)
                out[at : at + FLIGHT_BONUSES] = bytes([1] * FLIGHT_BONUSES)
    struct.pack_into("<i", out, CHECKSUM, checksum(bytes(out)))
    return bytes(out)
