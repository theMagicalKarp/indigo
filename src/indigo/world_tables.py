"""Small world bundle sections: vis zones (3), trigger regions (4), emit textures (8).

Vis zones (``g_pVisZoneChunkLists`` / ``g_pLevelSkyZoneLists``), absent when
the section is empty:

    0x00  offset of the sky table (from the payload start)
    0x04  zone count n, n list offsets (from the payload start)
          n world-chunk lists, then 0xFF padding to 4
    sky table: count n, n list offsets (from the sky table), n sky-chunk
          lists, then 0xFF padding to 4

Each list is chunk indices terminated by 0xFF, back to back.

Trigger regions (``g_pTriggerRegionTable``, dispatched by
``DispatchSpyroTriggerEvent``): count n, n record offsets (from the payload
start), records back to back. A record is a ``TriggerRegionType`` byte, three
zero bytes, then its data words.

Emit textures (``g_apEmitTextureTable``): count, then records of
``short effect_id, short byte_length`` followed by that many bytes of 8-byte
frames (two words each, texpage / UV, like ``world_chunks`` UV pairs).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo.binio import Spans, align, expect, i32, pack_words, words

LIST_END = 0xFF


# ---- vis zones ----------------------------------------------------------------


@dataclass
class VisZones:
    zones: list[bytes] = field(default_factory=list)  # world chunk indices per zone
    sky_zones: list[bytes] = field(default_factory=list)  # sky chunk indices per zone


def _read_lists(data: bytes, base: int, offs: list[int]) -> tuple[list[bytes], int]:
    p = base + 4 * len(offs) + 4 if base else 8 + 4 * len(offs)
    out = []
    for k, o in enumerate(offs):
        expect(base + o == p, f"vis list {k} is not where the previous one ended")
        end = data.index(bytes([LIST_END]), p)
        out.append(data[p:end])
        p = end + 1
    return out, p


def _expect_ff(data: bytes, what: str) -> None:
    expect(all(b == LIST_END for b in data), f"{what}: padding is not 0xFF")


def _pack_lists(lists: list[bytes], head: int) -> tuple[list[int], bytes]:
    offs = []
    body = bytearray()
    for lst in lists:
        expect(LIST_END not in lst, "vis list contains the 0xFF terminator")
        offs.append(head + len(body))
        body += lst + bytes([LIST_END])
    body += bytes([LIST_END]) * (align(head + len(body), 4) - head - len(body))
    return offs, bytes(body)


def decode_vis_zones(data: bytes, spans: Spans | None = None) -> VisZones | None:
    spans = spans or Spans()
    if not data:
        return None
    sky_at, n = i32(data, 0), i32(data, 4)
    zones, p = _read_lists(data, 0, words(data, 8, n))
    _expect_ff(data[p:sky_at], "vis zone lists")
    spans.add("zones", 0, sky_at)
    sn = i32(data, sky_at)
    sky_zones, p = _read_lists(data, sky_at, words(data, sky_at + 4, sn))
    _expect_ff(data[p:], "sky zone lists")
    expect(align(p, 4) == len(data), "vis zones: trailing data")
    spans.add("sky_zones", sky_at, len(data))
    return VisZones(zones, sky_zones)


def encode_vis_zones(vz: VisZones | None) -> bytes:
    if vz is None:
        return b""
    head = 8 + 4 * len(vz.zones)
    offs, body = _pack_lists(vz.zones, head)
    sky_at = head + len(body)
    sky_head = 4 + 4 * len(vz.sky_zones)
    sky_offs, sky_body = _pack_lists(vz.sky_zones, sky_head)
    return (
        pack_words([sky_at, len(vz.zones), *offs])
        + body
        + pack_words([len(vz.sky_zones), *sky_offs])
        + sky_body
    )


# ---- trigger regions ------------------------------------------------------------


@dataclass
class TriggerRegion:
    type: int  # TriggerRegionType
    data: list[int] = field(default_factory=list)


def decode_triggers(data: bytes, spans: Spans | None = None) -> list[TriggerRegion]:
    spans = spans or Spans()
    n = i32(data, 0)
    offs = [*words(data, 4, n), len(data)]
    out = []
    for k in range(n):
        a, b = offs[k], offs[k + 1]
        expect(a == (4 + 4 * n if k == 0 else offs[k]) and b > a and (b - a) % 4 == 0, "triggers")
        expect(data[a + 1 : a + 4] == bytes(3), f"trigger {k}: nonzero header bytes")
        spans.add(f"trigger[{k}]", a, b)
        out.append(TriggerRegion(data[a], words(data, a + 4, (b - a) // 4 - 1)))
    return out


def encode_triggers(regions: list[TriggerRegion]) -> bytes:
    offs = []
    body = bytearray()
    head = 4 + 4 * len(regions)
    for r in regions:
        expect(0 <= r.type < 0x100, "trigger type is a byte")
        offs.append(head + len(body))
        body += struct.pack("<I", r.type) + pack_words(r.data)
    return pack_words([len(regions), *offs]) + bytes(body)


# ---- emit textures --------------------------------------------------------------


@dataclass
class EmitTexture:
    effect_id: int
    frames: list[tuple[int, int]] = field(default_factory=list)  # (texpage word, UV word)


def decode_emit_textures(data: bytes, spans: Spans | None = None) -> list[EmitTexture]:
    spans = spans or Spans()
    n = i32(data, 0)
    p = 4
    out = []
    for k in range(n):
        eid, size = struct.unpack_from("<hh", data, p)
        expect(size >= 0 and size % 8 == 0, f"emit texture {k}: size {size}")
        spans.add(f"emit[{k}] id {eid}", p, p + 4 + size)
        w = words(data, p + 4, size // 4)
        out.append(EmitTexture(eid, [(w[j], w[j + 1]) for j in range(0, len(w), 2)]))
        p += 4 + size
    expect(p == len(data), "emit textures: trailing data")
    return out


def encode_emit_textures(textures: list[EmitTexture]) -> bytes:
    out = bytearray(pack_words([len(textures)]))
    for t in textures:
        size = 8 * len(t.frames)
        expect(size < 0x8000, "emit texture record too large")
        out += struct.pack("<hh", t.effect_id, size)
        out += pack_words([w for f in t.frames for w in f])
    return bytes(out)
