"""The WAD and disc-image assembler, read back with the disc reader."""

import struct
from pathlib import Path

import pytest

from indigo import disc, iso
from indigo.binio import SECTOR, FormatError
from indigo.synth_test import EXE


def test_wad_round_trip_and_layout() -> None:
    slots = {8: b"pete" * 100, 9: b"\x01" * 3000, 10: b"\x02" * SECTOR}
    data = iso.wad(slots)
    assert iso.wad_slots(data) == slots
    toc = [struct.unpack_from("<II", data, 8 * s) for s in range(iso.TOC_SLOTS)]
    assert toc[0] == (0, 0)
    offs = [toc[s][0] for s in sorted(slots)]
    assert offs[0] == SECTOR and all(o % SECTOR == 0 for o in offs)
    assert len(data) % SECTOR == 0


def test_disc_image_is_iso9660_with_wad_at_lba_37(tmp_path: Path) -> None:
    slots = {8: b"p" * 5000, 10: b"level" * 1000}
    cue = iso.write(EXE, iso.wad(slots), tmp_path)
    image = disc.cue_bin(cue)
    pvd = disc.read_sectors(image, iso.PVD_LBA, 1)
    assert pvd[1:6] == b"CD001"
    path_table = struct.unpack_from("<I", pvd, 140)[0]
    root_lba = struct.unpack_from("<I", disc.read_sectors(image, path_table, 1), 2)[0]
    root = disc.read_sectors(image, root_lba, 1)
    files = {}
    p = 0
    while root[p]:
        n = root[p + 32]
        name = root[p + 33 : p + 33 + n]
        lba, size = (
            struct.unpack_from("<I", root, p + 2)[0],
            struct.unpack_from("<I", root, p + 10)[0],
        )
        files[name] = (lba, size)
        p += root[p]
    assert files[b"WAD.WAD;1"][0] == disc.WAD_LBA
    lba, size = files[b"SCUS_942.28;1"]
    assert disc.read_sectors(image, lba, 1)[:8] == b"PS-X EXE" and size == len(EXE)
    lba, size = files[b"SYSTEM.CNF;1"]
    assert disc.read_sectors(image, lba, 1)[:size].startswith(b"BOOT = cdrom:\\SCUS_942.28;1")
    for s, data in slots.items():
        assert disc.read_slot(image, s) == data


def test_blank_disc_has_only_the_wad(tmp_path: Path) -> None:
    slots = {8: b"p" * 5000, 10: b"level" * 1000}
    image = disc.cue_bin(iso.write(None, iso.wad(slots), tmp_path))
    names = {n: v for n, v in iso.files(image).items() if n not in ("\0", "\1")}
    assert names == {"WAD.WAD": (disc.WAD_LBA, len(iso.wad(slots)))}
    assert image.stat().st_size == (disc.WAD_LBA + len(iso.wad(slots)) // SECTOR) * disc.RAW
    for s, data in slots.items():
        assert disc.read_slot(image, s) == data


def test_fill_rebuilds_a_blank_disc_into_the_emulator_one(tmp_path: Path) -> None:
    overlays = {0: b"\x07" * 5000, 2: b"\x09" * SECTOR}  # level index -> overlay
    level_slots = {8: b"pete" * 100, 10: b"zero" * 50, 14: b"two" * 70}
    assert iso.level_indices(level_slots) == [0, 2]
    full = level_slots | {9: overlays[0], 13: overlays[2]}
    want = iso.write(EXE, iso.wad(full), tmp_path / "full")
    cue = iso.write(None, iso.wad(level_slots), tmp_path / "blank")
    iso.fill(cue, EXE, lambda index: overlays[index or 0])
    assert disc.cue_bin(cue).read_bytes() == disc.cue_bin(want).read_bytes()


def test_fill_lays_out_any_exe_and_overlay_size(tmp_path: Path) -> None:
    level_slots = {8: b"pete", 10: b"zero"}
    cue = iso.write(None, iso.wad(level_slots), tmp_path)
    big_exe = EXE + bytes(5 * SECTOR)
    iso.fill(cue, big_exe, lambda index: b"\x05" * 70000)
    image = disc.cue_bin(cue)
    lba, size = iso.files(image)["SCUS_942.28"]
    assert size == len(big_exe) and disc.read_sectors(image, lba, 1)[:8] == b"PS-X EXE"
    assert disc.read_slot(image, 9) == b"\x05" * 70000
    # filling again replaces what is there
    iso.fill(cue, EXE, lambda index: b"\x06")
    assert iso.files(image)["SCUS_942.28"][1] == len(EXE) and disc.read_slot(image, 9) == b"\x06"


def test_fill_refuses_a_non_exe(tmp_path: Path) -> None:
    cue = iso.write(None, iso.wad({8: b"p"}), tmp_path)
    with pytest.raises(FormatError, match="PS-X EXE"):
        iso.fill(cue, bytes(SECTOR), lambda index: b"")
