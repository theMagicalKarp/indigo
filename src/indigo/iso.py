"""Disc assembler: a WAD.WAD (plus, for emulators, the EXE and SYSTEM.CNF) as a .cue/.bin.

The image is a minimal ISO 9660 volume in raw MODE2/2352 sectors (one data
track, like the real disc), with the layout the game hardcodes:

    LBA 16      primary volume descriptor, 17 terminator
    LBA 18, 19  L / M path tables (the root directory only)
    LBA 20      root directory: WAD.WAD (and SYSTEM.CNF, SCUS_942.28)
    LBA 21      SYSTEM.CNF
    LBA 37      WAD.WAD (``LoadAssetDirectoryFromCd`` reads its TOC at 0x25)
    then        SCUS_942.28

No XA music files: their LBAs are hardcoded past the end of this image, and
the native build's libcd ends a stream that reads past the end silently.

A blank image (``exe`` None) has no SCUS_942.28 and no SYSTEM.CNF: the native
build carries the game's code and data, and reads the disc by LBA only. An
emulator boots SYSTEM.CNF's EXE, so its image carries both; ``fill`` rebuilds
a blank image into one, laid out for the EXE and overlays it is given.

WAD.WAD is a table-of-contents sector (256 x (offset, size)) followed by the
slots it lists, sector-aligned, in slot order; absent slots are (0, 0).
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Mapping
from pathlib import Path

from indigo import disc, game
from indigo.binio import SECTOR, align, expect, pad_to
from indigo.disc import RAW, WAD_LBA, raw_sector

TOC_SLOTS = 256
PVD_LBA = 16
PATH_L_LBA = 18
PATH_M_LBA = 19
ROOT_LBA = 20
CNF_LBA = 21
EXE_NAME = "SCUS_942.28"
SYSTEM_CNF = b"BOOT = cdrom:\\SCUS_942.28;1\r\nTCB = 4\r\nEVENT = 10\r\nSTACK = 801FFFF0\r\n"


def wad(slots: dict[int, bytes]) -> bytes:
    """WAD.WAD holding ``slots`` (slot index -> data)."""
    expect(all(0 <= s < TOC_SLOTS for s in slots), "WAD slot index out of range")
    toc = [(0, 0)] * TOC_SLOTS
    body = bytearray()
    written: dict[bytes, tuple[int, int]] = {}  # slots of the same bytes share them
    for s in sorted(slots):
        if slots[s] not in written:
            written[slots[s]] = (SECTOR + len(body), len(slots[s]))
            body += pad_to(slots[s], SECTOR)
        toc[s] = written[slots[s]]
    return b"".join(struct.pack("<II", *e) for e in toc) + bytes(body)


def wad_slots(data: bytes) -> dict[int, bytes]:
    """The slots of a WAD.WAD (inverse of ``wad``)."""
    out = {}
    for s in range(TOC_SLOTS):
        off, size = struct.unpack_from("<II", data, 8 * s)
        if size:
            out[s] = data[off : off + size]
    return out


def _both16(v: int) -> bytes:
    return struct.pack("<H", v) + struct.pack(">H", v)


def _both32(v: int) -> bytes:
    return struct.pack("<I", v) + struct.pack(">I", v)


_DATE = bytes([100, 1, 1, 0, 0, 0, 0])  # 2000-01-01, recording date of every record


def _record(name: bytes, lba: int, size: int, is_dir: bool) -> bytes:
    rec = (
        bytes([0, 0])  # length (patched below), extended attribute length
        + _both32(lba)
        + _both32(size)
        + _DATE
        + bytes([2 if is_dir else 0, 0, 0])
        + _both16(1)  # volume sequence number
        + bytes([len(name)])
        + name
    )
    rec += bytes(len(rec) % 2)
    return bytes([len(rec)]) + rec[1:]


def _pvd(volume_sectors: int, root: bytes, path_table_size: int) -> bytes:
    pvd = bytearray(SECTOR)
    pvd[0:7] = b"\x01CD001\x01"
    pvd[8:40] = b"PLAYSTATION".ljust(32)
    pvd[40:72] = b"INDIGO_SYNTHETIC".ljust(32)
    pvd[80:88] = _both32(volume_sectors)
    pvd[120:124] = _both16(1)
    pvd[124:128] = _both16(1)
    pvd[128:132] = _both16(SECTOR)
    pvd[132:140] = _both32(path_table_size)
    pvd[140:144] = struct.pack("<I", PATH_L_LBA)
    pvd[148:152] = struct.pack(">I", PATH_M_LBA)
    pvd[156 : 156 + len(root)] = root
    pvd[190:813] = b" " * (813 - 190)  # set/publisher/preparer/application/file ids
    for at in (813, 830, 847, 864):  # creation/modification/expiration/effective dates
        pvd[at : at + 17] = b"0" * 16 + b"\0"
    pvd[881] = 1  # file structure version
    return bytes(pvd)


def image(exe: bytes | None, wad_data: bytes) -> list[bytes]:
    """The volume's 2048-byte sectors (index = LBA); ``exe`` None: blank."""
    expect(exe is None or exe[:8] == b"PS-X EXE", "not a PS-X EXE")
    expect(CNF_LBA + 1 <= WAD_LBA, "layout")
    exe_lba = WAD_LBA + align(len(wad_data), SECTOR) // SECTOR
    total = exe_lba + (0 if exe is None else align(len(exe), SECTOR) // SECTOR)

    def entry(name: str, lba: int, size: int) -> bytes:
        return _record(name.encode() + b";1", lba, size, False)

    root = _record(b"\0", ROOT_LBA, SECTOR, True) + _record(b"\1", ROOT_LBA, SECTOR, True)
    if exe is not None:
        root += entry(EXE_NAME, exe_lba, len(exe)) + entry("SYSTEM.CNF", CNF_LBA, len(SYSTEM_CNF))
    root += entry("WAD.WAD", WAD_LBA, len(wad_data))
    expect(len(root) <= SECTOR, "root directory overflows a sector")
    # one path table record: the root (name length 1, name 0, parent 1)
    path_l = bytes([1, 0]) + struct.pack("<IH", ROOT_LBA, 1) + b"\0\0"
    path_m = bytes([1, 0]) + struct.pack(">IH", ROOT_LBA, 1) + b"\0\0"
    terminator = b"\xffCD001\x01".ljust(SECTOR, b"\0")

    sectors = [bytes(SECTOR)] * total
    sectors[PVD_LBA] = _pvd(total, _record(b"\0", ROOT_LBA, SECTOR, True), len(path_l))
    sectors[PVD_LBA + 1] = terminator
    sectors[PATH_L_LBA] = path_l.ljust(SECTOR, b"\0")
    sectors[PATH_M_LBA] = path_m.ljust(SECTOR, b"\0")
    sectors[ROOT_LBA] = root.ljust(SECTOR, b"\0")
    placed = [(WAD_LBA, wad_data)]
    if exe is not None:
        sectors[CNF_LBA] = SYSTEM_CNF.ljust(SECTOR, b"\0")
        placed.append((exe_lba, exe))
    for base, data in placed:
        data = pad_to(data, SECTOR)
        for k in range(len(data) // SECTOR):
            sectors[base + k] = data[k * SECTOR : (k + 1) * SECTOR]
    return sectors


def write(exe: bytes | None, wad_data: bytes, out_dir: Path, name: str = "synthetic") -> Path:
    """Write ``out_dir/name.cue`` + ``.bin``; returns the .cue."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sectors = image(exe, wad_data)
    with (out_dir / f"{name}.bin").open("wb") as f:
        for lba, data in enumerate(sectors):
            f.write(raw_sector(lba, data))
    cue = out_dir / f"{name}.cue"
    cue.write_text(f'FILE "{name}.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    expect((out_dir / f"{name}.bin").stat().st_size == len(sectors) * RAW, "image size")
    return cue


def files(image: Path) -> dict[str, tuple[int, int]]:
    """The root directory's files: name (no ``;1``) -> (LBA, size)."""
    pvd = disc.read_sectors(image, PVD_LBA, 1)
    expect(pvd[1:6] == b"CD001", f"{image}: not an ISO 9660 image")
    path_table = struct.unpack_from("<I", pvd, 140)[0]
    root_lba = struct.unpack_from("<I", disc.read_sectors(image, path_table, 1), 2)[0]
    root = disc.read_sectors(image, root_lba, 1)
    out = {}
    p = 0
    while p < SECTOR and root[p]:
        name = root[p + 33 : p + 33 + root[p + 32]].split(b";")[0].decode()
        out[name] = (
            struct.unpack_from("<I", root, p + 2)[0],
            struct.unpack_from("<I", root, p + 10)[0],
        )
        p += root[p]
    return out


def wad_of(image: Path) -> bytes:
    """The image's WAD.WAD."""
    lba, size = files(image)["WAD.WAD"]
    return disc.read_sectors(image, lba, align(size, SECTOR) // SECTOR)[:size]


def level_indices(slots: Mapping[int, bytes]) -> list[int]:
    """The level indices whose data slots ``slots`` holds (``game.data_slot``)."""
    return sorted(i for i in map(game.level_index_of_slot, slots) if i is not None)


def with_overlays(
    slots: Mapping[int, bytes], overlay: Callable[[int | None], bytes]
) -> dict[int, bytes]:
    """``slots`` with each level's overlay slot (the one before its data slot)
    set to ``overlay(level index)``, and with an ending's credits their own
    (``overlay(None)``)."""
    out = dict(slots)
    for index in level_indices(slots):
        out[game.overlay_slot(index)] = overlay(index)
    if any(s > game.CREDITS_OVERLAY_SLOT for s in slots):
        out[game.CREDITS_OVERLAY_SLOT] = overlay(None)
    return out


def fill(cue: Path, exe: bytes, overlay: Callable[[int | None], bytes]) -> None:
    """Rebuild the disc ``cue`` names as an emulator disc: its WAD's slots with
    each level's ``overlay`` (by level index) and ``exe``, laid out for their
    sizes. The result equals ``indigo disc`` with the same inputs."""
    image = disc.cue_bin(cue)
    slots = wad_slots(wad_of(image))
    write(exe, wad(with_overlays(slots, overlay)), cue.parent, cue.stem)
