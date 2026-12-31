"""Minimal PNG codec for glTF textures: decode to RGBA, encode RGB(A).

Decodes non-interlaced PNGs of every colour type (greyscale, RGB, palette,
grey + alpha, RGBA) at bit depths 1..8 and 16 (16-bit samples keep their
high byte). Adam7-interlaced images raise ``FormatError``.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence

from indigo.binio import FormatError, expect

SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}

Rgba = tuple[int, int, int, int]


def decode(data: bytes) -> tuple[int, int, list[Rgba]]:
    """(width, height, row-major RGBA pixels)."""
    try:
        return _decode(data)
    except (struct.error, zlib.error, IndexError) as e:  # cut short, as one half-written is
        raise FormatError(f"broken PNG ({e})") from e


def _decode(data: bytes) -> tuple[int, int, list[Rgba]]:
    expect(data[:8] == SIGNATURE, "not a PNG")
    p = 8
    head: tuple[int, int, int, int, int, int, int] | None = None
    idat = bytearray()
    palette: list[tuple[int, int, int]] = []
    alpha = b""
    while p < len(data):
        n, kind = struct.unpack_from(">I4s", data, p)
        body = data[p + 8 : p + 8 + n]
        p += 12 + n
        if kind == b"IHDR":
            w_, h_, d_, c_, cm, fm, il = struct.unpack(">IIBBBBB", body)
            head = (w_, h_, d_, c_, cm, fm, il)
        elif kind == b"PLTE":
            palette = [(body[k], body[k + 1], body[k + 2]) for k in range(0, len(body), 3)]
        elif kind == b"tRNS":
            alpha = body
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if head is None:
        raise FormatError("PNG without IHDR")
    w, h, depth, ctype, _, _, interlace = head
    if interlace:
        raise FormatError("interlaced PNGs are not supported")
    expect(ctype in _CHANNELS and depth in (1, 2, 4, 8, 16), f"PNG type {ctype}/{depth}")
    channels = _CHANNELS[ctype]
    bits = channels * depth
    stride = (w * bits + 7) // 8
    bpp = max(1, bits // 8)
    raw = zlib.decompress(bytes(idat))
    expect(len(raw) >= h * (stride + 1), "PNG data short")
    rows = []
    prev = bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        row = bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        _unfilter(f, row, prev, bpp)
        rows.append(row)
        prev = row
    out: list[Rgba] = []
    for row in rows:
        samples = _samples(row, w * channels, depth)
        for x in range(w):
            s = samples[x * channels : (x + 1) * channels]
            if ctype == 0:
                g = s[0]
                a = 0 if alpha and g == _key(alpha, depth) else 255
                out.append((g, g, g, a))
            elif ctype == 2:
                a = 0 if alpha and tuple(s) == _key3(alpha, depth) else 255
                out.append((s[0], s[1], s[2], a))
            elif ctype == 3:
                i = _index(row, x, depth)
                r, g, b = palette[i]
                out.append((r, g, b, alpha[i] if i < len(alpha) else 255))
            elif ctype == 4:
                out.append((s[0], s[0], s[0], s[1]))
            else:
                out.append((s[0], s[1], s[2], s[3]))
    return w, h, out


def _unfilter(f: int, row: bytearray, prev: bytearray, bpp: int) -> None:
    for i in range(len(row)):
        a = row[i - bpp] if i >= bpp else 0
        b = prev[i]
        c = prev[i - bpp] if i >= bpp else 0
        if f == 1:
            row[i] = (row[i] + a) & 0xFF
        elif f == 2:
            row[i] = (row[i] + b) & 0xFF
        elif f == 3:
            row[i] = (row[i] + (a + b) // 2) & 0xFF
        elif f == 4:
            pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
            pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
            row[i] = (row[i] + pred) & 0xFF
        elif f != 0:
            raise FormatError(f"PNG filter {f}")


def _samples(row: bytes | bytearray, n: int, depth: int) -> list[int]:
    """``n`` samples scaled to 0..255."""
    if depth == 8:
        return list(row[:n])
    if depth == 16:
        return list(row[0 : 2 * n : 2])
    per = 8 // depth
    mask = (1 << depth) - 1
    out = []
    for k in range(n):
        v = row[k // per] >> (8 - depth * (k % per + 1)) & mask
        out.append(v * 255 // mask)
    return out


def _index(row: bytes | bytearray, x: int, depth: int) -> int:
    if depth == 8:
        return row[x]
    per = 8 // depth
    return row[x // per] >> (8 - depth * (x % per + 1)) & ((1 << depth) - 1)


def _key(t: bytes, depth: int) -> int:
    v = struct.unpack(">H", t[:2])[0]
    return v >> 8 if depth == 16 else v * 255 // ((1 << depth) - 1)


def _key3(t: bytes, depth: int) -> tuple[int, ...]:
    return tuple(_key(t[k : k + 2], depth) for k in (0, 2, 4))


def encode(w: int, h: int, pixels: Sequence[Sequence[int]]) -> bytes:
    """An 8-bit RGB (3-tuples) or RGBA (4-tuples) PNG, unfiltered."""
    expect(len(pixels) == w * h, "PNG pixel count")
    n = len(pixels[0]) if pixels else 3
    expect(n in (3, 4) and all(len(p) == n for p in pixels), "PNG pixels: all RGB or all RGBA")
    raw = b"".join(
        b"\0" + bytes(c for p in pixels[y * w : (y + 1) * w] for c in p) for y in range(h)
    )

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6 if n == 4 else 2, 0, 0, 0)
    return (
        SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    )
