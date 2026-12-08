"""Raw MODE2/2352 sectors of a disc image, and reading WAD slots back out of one.

The game finds every WAD slot through the table of contents in WAD.WAD's first
sector (LBA 37, hardcoded in ``LoadAssetDirectoryFromCd``) and reads slot data
at ``37 + offset / 0x800``.

Sectors get a correct sync / MSF header / Form 1 data subheader; EDC/ECC are
left zero (the native build's libcd does not check them).
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from indigo.binio import SECTOR, align

RAW = 2352
DATA_AT = 24  # sync (12) + header (4) + subheader (8)
WAD_LBA = 0x25
WAD_SLOTS = 0x330 // 8  # the TOC LoadAssetDirectoryFromCd copies
SYNC = b"\x00" + b"\xff" * 10 + b"\x00"
SUBHEADER = bytes([0, 0, 8, 0, 0, 0, 8, 0])  # Form 1 data


def _bcd(n: int) -> int:
    return (n // 10) << 4 | n % 10


def raw_sector(lba: int, data: bytes) -> bytes:
    """One MODE2/2352 Form 1 sector holding ``data`` (<= 0x800 bytes)."""
    a = lba + 150
    header = bytes([_bcd(a // 4500), _bcd(a // 75 % 60), _bcd(a % 75), 2])
    return SYNC + header + SUBHEADER + data.ljust(SECTOR, b"\0") + bytes(RAW - DATA_AT - SECTOR)


def read_sectors(path: Path, lba: int, count: int) -> bytes:
    out = bytearray()
    with path.open("rb") as f:
        for k in range(count):
            f.seek((lba + k) * RAW + DATA_AT)
            out += f.read(SECTOR)
    return bytes(out)


def cue_bin(cue: Path) -> Path:
    """The .bin a single-track .cue names."""
    for line in cue.read_text().splitlines():
        line = line.strip()
        if line.upper().startswith("FILE "):
            name = line[5:].rsplit(" ", 1)[0].strip().strip('"')
            return cue.parent / name
    sys.exit(f"{cue}: no FILE line")


def wad_toc(image: Path) -> list[tuple[int, int]]:
    """(offset, size) of every WAD slot, from the TOC sector."""
    sec = read_sectors(image, WAD_LBA, 1)
    return [struct.unpack_from("<II", sec, 8 * k) for k in range(WAD_SLOTS)]


def read_slot(image: Path, slot: int) -> bytes:
    off, size = wad_toc(image)[slot]
    return read_sectors(image, WAD_LBA + off // SECTOR, align(size, SECTOR) // SECTOR)[:size]
