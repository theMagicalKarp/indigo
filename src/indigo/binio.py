"""Little-endian binary helpers shared by the format codecs.

``Spans`` records where each named piece of a decoded blob came from, so a
round-trip mismatch can be reported as ``level/section/offset`` instead of a
bare file offset (``Spans.locate``).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

SECTOR = 0x800


class FormatError(ValueError):
    """The input breaks an assumption a codec relies on."""


def u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def i32(data: bytes, off: int) -> int:
    return struct.unpack_from("<i", data, off)[0]


def u16(data: bytes, off: int) -> int:
    return struct.unpack_from("<H", data, off)[0]


def i16(data: bytes, off: int) -> int:
    return struct.unpack_from("<h", data, off)[0]


def words(data: bytes, off: int, n: int) -> list[int]:
    return list(struct.unpack_from(f"<{n}i", data, off))


def pack_words(values: list[int]) -> bytes:
    return struct.pack(f"<{len(values)}i", *values)


def align(n: int, a: int) -> int:
    return (n + a - 1) // a * a


def pad_to(data: bytes, a: int) -> bytes:
    return data + bytes(align(len(data), a) - len(data))


def expect(cond: bool, msg: str) -> None:
    if not cond:
        raise FormatError(msg)


def expect_zero(data: bytes, what: str) -> None:
    if any(data):
        first = next(i for i, b in enumerate(data) if b)
        raise FormatError(f"{what}: expected zero padding, nonzero byte at +0x{first:x}")


@dataclass
class Spans:
    """Named byte ranges of a decoded blob, relative to ``base``."""

    base: int = 0
    prefix: str = ""
    items: list[tuple[str, int, int]] = field(default_factory=list)

    def add(self, name: str, start: int, end: int) -> None:
        self.items.append((self._name(name), self.base + start, self.base + end))

    def child(self, name: str, start: int) -> Spans:
        """A view whose offsets are relative to ``start`` and names nest under ``name``."""
        return Spans(self.base + start, self._name(name), self.items)

    def locate(self, off: int) -> str:
        """The innermost (latest-added among the narrowest) span holding ``off``."""
        best: tuple[str, int, int] | None = None
        for item in self.items:
            _, s, e = item
            if s <= off < e and (best is None or e - s <= best[2] - best[1]):
                best = item
        if best is None:
            return f"+0x{off:x}"
        return f"{best[0]} +0x{off - best[1]:x}"

    def _name(self, name: str) -> str:
        return f"{self.prefix}/{name}" if self.prefix else name


def first_diff(a: bytes, b: bytes) -> int | None:
    """Offset of the first differing byte (a length mismatch counts), or None."""
    if a == b:
        return None
    n = min(len(a), len(b))
    for i in range(0, n, 4096):
        end = min(i + 4096, n)
        if a[i:end] != b[i:end]:
            return next(j for j in range(i, end) if a[j] != b[j])
    return n
