"""World bundle: the level data chunk ``UnpackWorldDataChunks`` walks.

A chain of size-prefixed sections (word 0 = the section's byte size including
itself), in this order:

    textures  world chunks  vis zones  triggers  collision  sky
    portals (not size-prefixed: a count, then per portal its ring + a sky section)
    emit textures  sample bank

then zero padding to the sector.

A portal is the ``Portal`` struct (portal.h: pSky = 0 on disc, nPoints, ring
normal, gate chunk, actor, destination level), its ring points, a zeroed
5-word ``SkyHeader`` the loader points pSky at, then the destination sky.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from indigo import collision as collision_codec
from indigo import sample_bank as sample_bank_codec
from indigo import sky as sky_codec
from indigo import textures as textures_codec
from indigo import world_chunks, world_tables
from indigo.binio import (
    SECTOR,
    Spans,
    expect,
    expect_zero,
    i32,
    pack_words,
    pad_to,
    u32,
    words,
)

# The size-prefixed sections before the portals, in stream order.
HEAD_SECTIONS = ("textures", "chunks", "vis_zones", "triggers", "collision", "sky")
# ... and after them.
TAIL_SECTIONS = ("emit_textures", "sample_bank")

PORTAL_HEADER_WORDS = 8  # Portal fields before the ring points
PORTAL_SKY_SLOT_WORDS = 5  # SkyHeader the loader points Portal.pSky at


@dataclass
class Portal:
    points: list[tuple[int, int, int]]
    normal: tuple[int, int, int]  # ring plane normal
    gate_chunk: int  # world chunk gating it, < 0 = always drawn
    actor: int  # g_pActorListBase index of the portal actor
    level_id: int  # level it leads to
    sky: sky_codec.Sky  # the destination level's sky


@dataclass
class WorldBundle:
    textures: list[textures_codec.WorldTexture]
    chunks: list[world_chunks.WorldChunk]
    collision: collision_codec.Collision
    sky: sky_codec.Sky
    vis_zones: world_tables.VisZones | None = None
    triggers: list[world_tables.TriggerRegion] = field(default_factory=list)
    emit_textures: list[world_tables.EmitTexture] = field(default_factory=list)
    sample_bank: sample_bank_codec.SampleBank = field(default_factory=sample_bank_codec.SampleBank)
    portals: list[Portal] = field(default_factory=list)


def _read_section(data: bytes, p: int, name: str, spans: Spans) -> tuple[bytes, int]:
    size = u32(data, p)
    expect(size >= 4 and size % 4 == 0 and p + size <= len(data), f"{name}: bad size {size:#x}")
    spans.add(name, p, p + size)
    return data[p + 4 : p + size], p + size


def _section(payload: bytes) -> bytes:
    return pack_words([len(payload) + 4]) + payload


def decode(data: bytes, spans: Spans | None = None, spu: bytes = b"") -> WorldBundle:
    """``spu`` is the level's SPU sample data, which the sample bank indexes."""
    spans = spans or Spans()
    sections: dict[str, bytes] = {}
    starts: dict[str, int] = {}
    p = 0
    for name in HEAD_SECTIONS:
        starts[name] = p
        sections[name], p = _read_section(data, p, name, spans)

    def payload(name: str) -> tuple[bytes, Spans]:
        return sections.pop(name), spans.child(name, starts[name] + 4)

    out = WorldBundle(
        textures_codec.decode(*payload("textures")),
        world_chunks.decode(*payload("chunks")),
        collision_codec.decode(*payload("collision")),
        sky_codec.decode(*payload("sky")),
        world_tables.decode_vis_zones(*payload("vis_zones")),
        world_tables.decode_triggers(*payload("triggers")),
    )

    start = p
    count = i32(data, p)
    p += 4
    for k in range(count):
        q = p
        psky, npts, nx, ny, nz, gate, actor, level_id = words(data, p, PORTAL_HEADER_WORDS)
        expect(psky == 0, f"portal {k}: nonzero pSky on disc")
        p += PORTAL_HEADER_WORDS * 4
        points = [
            (i32(data, p + 12 * j), i32(data, p + 12 * j + 4), i32(data, p + 12 * j + 8))
            for j in range(npts)
        ]
        p += npts * 12
        expect_zero(data[p : p + PORTAL_SKY_SLOT_WORDS * 4], f"portal {k} sky slot")
        p += PORTAL_SKY_SLOT_WORDS * 4
        spans.add(f"portals/{k}/ring", q, p)
        sky_at = p
        sky, p = _read_section(data, p, f"portals/{k}/sky", spans)
        dest = sky_codec.decode(sky, spans.child(f"portals/{k}/sky", sky_at + 4))
        out.portals.append(Portal(points, (nx, ny, nz), gate, actor, level_id, dest))
    spans.add("portals", start, p)

    for name in TAIL_SECTIONS:
        starts[name] = p
        sections[name], p = _read_section(data, p, name, spans)
    out.emit_textures = world_tables.decode_emit_textures(*payload("emit_textures"))
    bank, bank_spans = payload("sample_bank")
    out.sample_bank = sample_bank_codec.decode(bank, spu, bank_spans)
    spans.add("padding", p, len(data))
    expect_zero(data[p:], "world bundle tail")
    return out


def encode(bundle: WorldBundle) -> bytes:
    payloads = dict(
        textures=textures_codec.encode(bundle.textures),
        chunks=world_chunks.encode(bundle.chunks),
        collision=collision_codec.encode(bundle.collision),
        sky=sky_codec.encode(bundle.sky),
        vis_zones=world_tables.encode_vis_zones(bundle.vis_zones),
        triggers=world_tables.encode_triggers(bundle.triggers),
        emit_textures=world_tables.encode_emit_textures(bundle.emit_textures),
        sample_bank=sample_bank_codec.encode(bundle.sample_bank),
    )
    parts = [_section(payloads[n]) for n in HEAD_SECTIONS]
    parts.append(pack_words([len(bundle.portals)]))
    for portal in bundle.portals:
        nx, ny, nz = portal.normal
        head = [0, len(portal.points), nx, ny, nz, portal.gate_chunk, portal.actor, portal.level_id]
        parts.append(pack_words(head + [c for pt in portal.points for c in pt]))
        parts.append(bytes(PORTAL_SKY_SLOT_WORDS * 4))
        parts.append(_section(sky_codec.encode(portal.sky)))
    parts += [_section(payloads[n]) for n in TAIL_SECTIONS]
    return pad_to(b"".join(parts), SECTOR)
