"""Sky sections: the level's sky (bundle section 6) and each portal's destination sky.

Payload: background colour word, chunk count n, n chunk offsets (from the
payload start), then the chunks back to back. ``EmitSkyMesh`` draws them
camera-centred.

Sky chunk (offsets in bytes):

    0x00  cull sphere centre y << 16 | x       (signed halves)
    0x04  cull sphere centre z << 16 | radius  (signed halves)
    0x08  origin z << 16 | y                   (signed halves)
    0x0C  origin x << 16 | vertex count
    0x10  colour count << 16 | face count
    0x14  ``tail`` word (-1 on disc; read but its value is ignored)
    0x18  vertex words (``x:11 | y:11 | z:10`` like world chunks), colour words, 2-word faces

The words are in the GTE's camera-space input frame, where world ``(x, y, z)``
(+z up) is ``(-y, -z, x)``: the "centre" is that frame's point (on the
original skies, on the sphere of 1024 in the chunk's direction), and
``EmitSkyMesh`` skips the chunk unless the centre lies more than ``radius``
deep in front of the camera (so ``radius`` is a cull depth, not a size); a
vertex is world ``(origin x + x, y - origin y, z - origin z)``.
``geom.sky`` builds chunks in it.

Colour words carry the GPU command byte of a gouraud triangle (0x30) on top
of 0xBBGGRR; ``EmitSkyMesh`` copies them straight into primitives.

Faces are triangles: word 0 = vertex indices, word 1 = colour indices, each as
``a << 22 | b << 12 | c << 2`` (a is 10 bits, b and c 8, other bits zero); all
three colour indices equal draws a flat triangle.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo.binio import Spans, expect, i32, pack_words

HEADER_BYTES = 0x18
INDEX_MASK = 0xFFCFF3FC  # bits holding the three indices
COLOR_CODE = 0x30  # GP0 gouraud triangle, top byte of every colour word

Vec3 = tuple[int, int, int]
Rgb = tuple[int, int, int]


@dataclass
class SkyFace:
    verts: tuple[int, int, int]
    colors: tuple[int, int, int]


@dataclass
class SkyChunk:
    center: Vec3
    radius: int
    origin: Vec3
    verts: list[Vec3] = field(default_factory=list)
    colors: list[Rgb] = field(default_factory=list)
    faces: list[SkyFace] = field(default_factory=list)
    tail: int = -1


@dataclass
class Sky:
    color: int  # background colour word (0x00BBGGRR)
    chunks: list[SkyChunk] = field(default_factory=list)


def _s16(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


def _halves(hi: int, lo: int) -> int:
    for v in (hi, lo):
        expect(-0x8000 <= v < 0x10000, f"{v} does not fit 16 bits")
    return (hi & 0xFFFF) << 16 | (lo & 0xFFFF)


def _tri(w: int) -> tuple[int, int, int]:
    expect(w & ~INDEX_MASK == 0, "sky face word has bits outside its indices")
    return w >> 22, (w >> 12) & 0xFF, (w >> 2) & 0xFF


def _pack_tri(idx: tuple[int, int, int]) -> int:
    a, b, c = idx
    expect(0 <= a < 0x400 and 0 <= b < 0x100 and 0 <= c < 0x100, f"sky indices {idx} out of range")
    return a << 22 | b << 12 | c << 2


def decode_chunk(data: bytes, o: int) -> tuple[SkyChunk, int]:
    c0, c1, o0, o1, counts, tail = struct.unpack_from("<6I", data, o)
    nv, nc, nf = o1 & 0xFFFF, counts >> 16, counts & 0xFFFF
    p = o + HEADER_BYTES
    vw = struct.unpack_from(f"<{nv}I", data, p)
    p += 4 * nv
    cw = struct.unpack_from(f"<{nc}I", data, p)
    p += 4 * nc
    ch = SkyChunk(
        center=(_s16(c0 & 0xFFFF), _s16(c0 >> 16), _s16(c1 >> 16)),
        radius=_s16(c1 & 0xFFFF),
        origin=(_s16(o1 >> 16), _s16(o0 & 0xFFFF), _s16(o0 >> 16)),
        verts=[(w >> 21, (w >> 10) & 0x7FF, w & 0x3FF) for w in vw],
        tail=tail - (1 << 32) if tail & 0x80000000 else tail,
    )
    for w in cw:
        expect(w >> 24 == COLOR_CODE, "sky colour without the 0x30 GPU code")
        ch.colors.append((w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF))
    for k in range(nf):
        a, b = struct.unpack_from("<2I", data, p + 8 * k)
        ch.faces.append(SkyFace(_tri(a), _tri(b)))
    return ch, p + 8 * nf


def encode_chunk(ch: SkyChunk) -> bytes:
    expect(len(ch.verts) < 0x400 and len(ch.colors) < 0x100, "sky chunk too large")
    words = [
        _halves(ch.center[1], ch.center[0]),
        _halves(ch.center[2], ch.radius),
        _halves(ch.origin[2], ch.origin[1]),
        _halves(ch.origin[0], len(ch.verts)),
        len(ch.colors) << 16 | len(ch.faces),
        ch.tail & 0xFFFFFFFF,
    ]
    for x, y, z in ch.verts:
        expect(0 <= x < 0x800 and 0 <= y < 0x800 and 0 <= z < 0x400, "sky vertex out of range")
        words.append(x << 21 | y << 10 | z)
    words += [COLOR_CODE << 24 | b << 16 | g << 8 | r for r, g, b in ch.colors]
    for f in ch.faces:
        words += [_pack_tri(f.verts), _pack_tri(f.colors)]
    return struct.pack(f"<{len(words)}I", *words)


def decode(data: bytes, spans: Spans | None = None) -> Sky:
    spans = spans or Spans()
    color, n = struct.unpack_from("<Ii", data, 0)
    offs = [i32(data, 8 + 4 * k) for k in range(n)]
    p = 8 + 4 * n
    spans.add("table", 0, p)
    sky = Sky(color)
    for k, o in enumerate(offs):
        expect(o == p, f"sky chunk {k} is not where the previous one ended")
        ch, p = decode_chunk(data, o)
        spans.add(f"chunk[{k}]", o, p)
        sky.chunks.append(ch)
    expect(p == len(data), "sky section has trailing data")
    return sky


def encode(sky: Sky) -> bytes:
    blobs = [encode_chunk(ch) for ch in sky.chunks]
    offs = []
    p = 8 + 4 * len(blobs)
    for b in blobs:
        offs.append(p)
        p += len(b)
    head = struct.pack("<Ii", sky.color, len(blobs)) + pack_words(offs)
    return head + b"".join(blobs)
