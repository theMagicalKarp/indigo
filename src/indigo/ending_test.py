"""Ending cutscenes and credits: what goes into their WAD slots."""

from __future__ import annotations

import struct

import pytest

from indigo import assets, ending, iso, model
from indigo.binio import SECTOR, FormatError

FAREWELL = assets.root() / "endings" / "farewell"


def _chunk(slot: bytes, k: int) -> bytes:
    offset, size = struct.unpack_from("<2i", slot, 8 * k)
    return slot[offset : offset + size]


def test_the_cast_is_every_mesh_that_moves() -> None:
    e = ending.load(FAREWELL)
    assert len(e.cast) == 5  # a balloon, its basket, three birds
    assert set(e.level.models) == {1, 2, 3, 4, 5}
    seconds = len(e.camera) / ending.KEYS_PER_SECOND
    assert 6 <= seconds < 6.1
    for c in e.cast:
        assert all(v % ending.CAST_STEP == 0 for v in c.at)
        anims = [b for b in c.model.blocks if isinstance(b, model.ActorAnim)]
        assert sum(len(a.frames) for a in anims) == ending.cast_frames(seconds)


def test_a_cutscene_path_holds_its_camera_and_a_track_per_actor() -> None:
    e = ending.load(FAREWELL)
    path = ending.cutscene_path(e)
    frame, _, length, actors, camera, *tracks = struct.unpack_from("<10i", path)
    assert (frame, length, actors) == (0, len(e.camera), 5)
    assert struct.unpack_from("<3i", path, camera) == tuple(e.camera[0].pos)
    for c, at in zip(e.cast, tracks, strict=True):
        (packed,) = struct.unpack_from("<I", path, at)
        got = tuple((packed >> s & 0x3FF) * 0x100 for s in (20, 10, 0))
        assert got == c.at


def test_an_ending_fills_a_cutscene_and_ten_pages() -> None:
    slots = ending.slots(ending.load(FAREWELL), warlord=True, loot=False)
    assert sorted(slots) == [5, *range(82, 92)]
    assert len({slots[k] for k in range(83, 92)}) == 1
    # the later pages are read as one span: textures, world, then the camera
    offsets = [struct.unpack_from("<2i", slots[83], 8 * k) for k in range(4)]
    assert offsets[0] == (SECTOR, 0x60000)
    assert offsets[1][0] == offsets[0][0] + offsets[0][1]
    assert offsets[3][0] == offsets[1][0] + offsets[1][1]
    both = ending.slots(ending.load(FAREWELL), warlord=True, loot=True)
    assert both[5] == both[6] and both[82] == both[92]


def test_the_credits_lines_follow_their_camera() -> None:
    slots = ending.slots(ending.load(FAREWELL), warlord=True, loot=False)
    archive = _chunk(slots[82], 3)
    clock, text, keys = struct.unpack_from("<3i", archive)
    assert clock == 0 and text == 12 + 24 * keys
    size, base, count = struct.unpack_from("<3i", archive, text)
    assert count == 4 and base == 12 + 12 * count
    (at,) = struct.unpack_from("<i", archive, text + 12)
    strings = archive[text + base : text + size].split(b"\0")
    assert at == 0 and strings[0] == b"Made with indigo:"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("\n\n", "no lines"),
        ("a\nb\nc\nd\ne", "at most 4"),
        ("who?", "letters, digits"),
        ("x" * 29, "at most 28"),
        ("\n".join(["x" * 28] * 4), "at most 100"),
    ],
)
def test_credits_the_game_cannot_show_are_refused(text: str, why: str) -> None:
    with pytest.raises(FormatError, match=why):
        ending.parse_credits(text)


def test_slots_of_the_same_bytes_share_them_on_the_disc() -> None:
    page = b"\x07" * SECTOR
    wad = iso.wad({82: page, 83: page, 84: b"\x08" * SECTOR})
    assert len(wad) == 3 * SECTOR
    got = iso.wad_slots(wad)
    assert got[82] == got[83] == page and got[84] != page
