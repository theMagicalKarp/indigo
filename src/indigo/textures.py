"""World textures (bundle section 1): one LOD and one detail record per texture.

Payload: texture count n, then n 0x10-byte LOD records
(``g_pWorldTextureLodRecords``), then n 0xA8-byte detail records
(``g_pWorldTextureDetailRecords``).

Every record is a run of UV pairs, two words each, laid out like a PS1
textured primitive's UV slots: ``clut << 16 | v << 8 | u`` and
``tpage << 16 | v << 8 | u`` (``RenderWorldChunks`` derives the other corners
by adding 0x1F / 0x1F00). A LOD record holds 2 pairs; a detail record 21 —
the whole texture, then its 2x2 and 4x4 sub-tiles for the subdivided near
mesh.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from indigo.binio import Spans, expect, i32, pack_words, words

LOD_PAIRS = 2
DETAIL_PAIRS = 21


@dataclass
class UvPair:
    u0: int
    v0: int
    clut: int
    u1: int
    v1: int
    tpage: int


@dataclass
class WorldTexture:
    lod: list[UvPair] = field(default_factory=list)  # LOD_PAIRS
    detail: list[UvPair] = field(default_factory=list)  # DETAIL_PAIRS


def _pair(a: int, b: int) -> UvPair:
    a &= 0xFFFFFFFF
    b &= 0xFFFFFFFF
    return UvPair(a & 0xFF, (a >> 8) & 0xFF, a >> 16, b & 0xFF, (b >> 8) & 0xFF, b >> 16)


def _pack_pair(p: UvPair) -> list[int]:
    for v in (p.u0, p.v0, p.u1, p.v1):
        expect(0 <= v < 0x100, f"UV {v} out of range")
    a = p.clut << 16 | p.v0 << 8 | p.u0
    b = p.tpage << 16 | p.v1 << 8 | p.u1
    return [x - (1 << 32) if x & 0x80000000 else x for x in (a, b)]


def _pairs(w: list[int]) -> list[UvPair]:
    return [_pair(w[k], w[k + 1]) for k in range(0, len(w), 2)]


def decode(data: bytes, spans: Spans | None = None) -> list[WorldTexture]:
    spans = spans or Spans()
    n = i32(data, 0)
    lod_at, det_at = 4, 4 + n * 4 * 2 * LOD_PAIRS
    end = det_at + n * 4 * 2 * DETAIL_PAIRS
    expect(end == len(data), f"textures: size {len(data):#x} != {end:#x} for {n} textures")
    spans.add("lod_records", lod_at, det_at)
    spans.add("detail_records", det_at, end)
    out = []
    for k in range(n):
        lod = words(data, lod_at + k * 8 * LOD_PAIRS, 2 * LOD_PAIRS)
        det = words(data, det_at + k * 8 * DETAIL_PAIRS, 2 * DETAIL_PAIRS)
        out.append(WorldTexture(_pairs(lod), _pairs(det)))
    return out


def encode(textures: list[WorldTexture]) -> bytes:
    lod: list[int] = []
    det: list[int] = []
    for t in textures:
        expect(len(t.lod) == LOD_PAIRS and len(t.detail) == DETAIL_PAIRS, "texture record size")
        lod += [w for p in t.lod for w in _pack_pair(p)]
        det += [w for p in t.detail for w in _pack_pair(p)]
    return pack_words([len(textures), *lod, *det])
