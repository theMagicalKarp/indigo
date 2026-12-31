"""Level data slot (WAD slot 10 + 2*i): header sector + five kinds of chunk.

The header sector's first ``ARCHIVE_DESC_BYTES`` (0x1D0) are copied verbatim
into the EXE's level header globals (``g_nWorldTimAudioChunkOffset`` ...):

    0x000  (offset, size)  TIM pages + SPU sample data   TickLevelTransitionStream
    0x008  (offset, size)  world bundle                  UnpackWorldDataChunks
    0x010  (offset, size)  data-ext: player anims + actor models
    0x018  (offset, size)  runtime archive               BuildLoadedLevelRuntime
    0x020  6 x (offset, size)  dragon-rescue asset chunks  TickDragonRescueAssetStream
    0x050  64 words   slot-file offsets of the streamed models, 0-terminated:
                      [0] the player's animation stream, [1..] actor models
    0x150  64 shorts  g_apActorMeshTable slot each model installs into

Every chunk is sector-aligned and the chunks follow the header back to back,
in that order, each zero-padded to the sector.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass, field

from indigo import archive as archive_codec
from indigo import bundle as bundle_codec
from indigo import dragon as dragon_codec
from indigo import model as model_codec
from indigo import sample_bank
from indigo.binio import (
    SECTOR,
    Spans,
    expect,
    expect_zero,
    pack_words,
    pad_to,
    words,
)

DESC_BYTES = 0x1D0
DRAGON_CHUNKS_MAX = 6
MODELS_MAX = 64
TIM_PAGE_BYTES = 0x40000  # one 512x256 16-bit VRAM page
TIM_PAGES = 2


@dataclass
class StreamedModel:
    """One model in the data-ext chunk (the first is the player's animation stream)."""

    mesh_slot: int  # g_apActorMeshTable index; 0 for the player's animation stream
    model: model_codec.AnyModel | model_codec.PlayerAnimStream


@dataclass
class DataExt:
    """The player's animation stream plus the level's actor models.

    ``models`` is in header (install) order; ``file_order`` lists the same
    indices in the order the blobs sit in the chunk. Level 30 (Gnorc
    Gnexus) opens the chunk with ``leading_zeros`` zero bytes (0x30D40) before
    the first blob; the loader still reads them into RAM.
    """

    models: list[StreamedModel] = field(default_factory=list)
    file_order: list[int] = field(default_factory=list)
    leading_zeros: int = 0


@dataclass
class LevelSlot:
    tim_pages: list[bytes]  # TIM_PAGES x TIM_PAGE_BYTES, uploaded to VRAM x=512
    bundle: bundle_codec.WorldBundle
    data_ext: DataExt
    archive: archive_codec.Archive
    dragon_chunks: list[dragon_codec.DragonRescue]


def _chunk(data: bytes, off: int, size: int, name: str, spans: Spans) -> bytes:
    expect(off % SECTOR == 0 and size % SECTOR == 0, f"{name}: chunk not sector-aligned")
    expect(off + size <= len(data), f"{name}: chunk past end of slot")
    spans.add(name, off, off + size)
    return data[off : off + size]


def _decode_data_ext(chunk: bytes, offsets: list[int], slots: list[int], spans: Spans) -> DataExt:
    order = sorted(range(len(offsets)), key=lambda k: offsets[k])
    lead = offsets[order[0]]
    expect_zero(chunk[:lead], "data-ext lead")
    if lead:
        spans.add("leading_zeros", 0, lead)
    ends = {a: offsets[b] for a, b in zip(order, order[1:], strict=False)}
    contents: dict[int, model_codec.AnyModel | model_codec.PlayerAnimStream] = {}
    for k in order:
        name = "player_anims" if k == 0 else f"model[{k}] slot {slots[k]}"
        sub = spans.child(name, offsets[k])
        decode = model_codec.decode_player_stream if k == 0 else model_codec.decode_model
        if k == order[-1]:
            # The last blob runs to the chunk's zero padding.
            contents[k], ends[k] = model_codec.decode_last(chunk, offsets[k], decode, sub)
            expect_zero(chunk[ends[k] :], "data-ext tail")
        else:
            contents[k] = decode(chunk[offsets[k] : ends[k]], sub)
        spans.add(name, offsets[k], ends[k])
    models = [StreamedModel(slot, contents[k]) for k, slot in enumerate(slots)]
    return DataExt(models, order, lead)


def decode(data: bytes, spans: Spans | None = None) -> LevelSlot:
    spans = spans or Spans()
    spans.add("header", 0, SECTOR)
    hdr = words(data, 0, DESC_BYTES // 4)
    expect_zero(data[DESC_BYTES:SECTOR], "header tail")

    (tim_off, tim_size, bun_off, bun_size, ext_off, ext_size, arc_off, arc_size) = hdr[:8]
    expect(tim_off == SECTOR, "TIM chunk does not follow the header")
    expect(bun_off == tim_off + tim_size, "bundle does not follow the TIM chunk")
    expect(ext_off == bun_off + bun_size, "data-ext does not follow the bundle")
    expect(arc_off == ext_off + ext_size, "archive does not follow data-ext")

    tim = _chunk(data, tim_off, tim_size, "tim_spu", spans)
    pages = [tim[i * TIM_PAGE_BYTES : (i + 1) * TIM_PAGE_BYTES] for i in range(TIM_PAGES)]
    spu = tim[TIM_PAGES * TIM_PAGE_BYTES :]

    bun = _chunk(data, bun_off, bun_size, "bundle", spans)
    world = bundle_codec.decode(bun, spans.child("bundle", bun_off), spu)

    ext = _chunk(data, ext_off, ext_size, "data_ext", spans)
    offsets = hdr[0x50 // 4 : 0x50 // 4 + MODELS_MAX]
    n = next((k for k, o in enumerate(offsets) if o <= 0), MODELS_MAX)
    expect(not any(offsets[n:]), "model offset list: words after the terminator")
    slots = list(struct.unpack_from(f"<{MODELS_MAX}h", data, 0x150))
    expect(not any(slots[n:]), "model slot list: entries after the terminator")
    data_ext = _decode_data_ext(
        ext, [o - ext_off for o in offsets[:n]], slots[:n], spans.child("data_ext", ext_off)
    )

    arc = _chunk(data, arc_off, arc_size, "archive", spans)
    archive = archive_codec.decode(arc, spans.child("archive", arc_off))
    if len(pad_to(archive_codec.encode(archive), SECTOR)) != arc_size:
        archive.chunk_bytes = arc_size

    dragon = []
    end = arc_off + arc_size
    pairs = hdr[8 : 8 + 2 * DRAGON_CHUNKS_MAX]
    for k in range(DRAGON_CHUNKS_MAX):
        off, size = pairs[2 * k], pairs[2 * k + 1]
        if off == 0 and size == 0:
            expect(not any(pairs[2 * k :]), "dragon chunk table: entries after a gap")
            break
        expect(off == end, f"dragon chunk {k} does not follow the previous chunk")
        chunk = _chunk(data, off, size, f"dragon[{k}]", spans)
        dragon.append(dragon_codec.decode(chunk, spans.child(f"dragon[{k}]", off)))
        end = off + size
    expect(end == len(data), "slot has data past its last chunk")

    return LevelSlot(pages, world, data_ext, archive, dragon)


def encode_streamed(m: StreamedModel) -> bytes:
    if isinstance(m.model, model_codec.PlayerAnimStream):
        return model_codec.encode_player_stream(m.model)
    return model_codec.encode_model(m.model)


AnyStreamed = model_codec.AnyModel | model_codec.PlayerAnimStream


def encode_models(models: list[StreamedModel]) -> tuple[bytes, list[int]]:
    """A chunk of ``models`` alone, and each one's offset in it."""
    return _encode_data_ext(DataExt(models, list(range(len(models)))))


def _encode_data_ext(ext: DataExt) -> tuple[bytes, list[int]]:
    expect(sorted(ext.file_order) == list(range(len(ext.models))), "data-ext: bad file_order")
    offsets = [0] * len(ext.models)
    out = bytearray(ext.leading_zeros)
    for k in ext.file_order:
        offsets[k] = len(out)
        out += encode_streamed(ext.models[k])
    return pad_to(bytes(out), SECTOR), offsets


def encode(slot: LevelSlot) -> bytes:
    expect(len(slot.tim_pages) == TIM_PAGES, "need exactly two TIM pages")
    expect(all(len(p) == TIM_PAGE_BYTES for p in slot.tim_pages), "TIM page size")
    expect(len(slot.dragon_chunks) <= DRAGON_CHUNKS_MAX, "too many dragon chunks")
    expect(len(slot.data_ext.models) < MODELS_MAX, "too many streamed models")

    spu = sample_bank.spu_image(slot.bundle.sample_bank)
    tim = pad_to(b"".join(slot.tim_pages) + spu, SECTOR)
    bun = bundle_codec.encode(slot.bundle)
    ext, rel = _encode_data_ext(slot.data_ext)
    arc = pad_to(archive_codec.encode(slot.archive), SECTOR)
    if slot.archive.chunk_bytes is not None:
        expect(slot.archive.chunk_bytes >= len(arc), "archive larger than its chunk_bytes")
        arc += bytes(slot.archive.chunk_bytes - len(arc))
    dragon = [pad_to(dragon_codec.encode(c), SECTOR) for c in slot.dragon_chunks]

    slots = [m.mesh_slot for m in slot.data_ext.models]
    return with_header([tim, bun, ext, arc, *dragon], rel, slots)


def with_header(
    chunks: list[bytes], models: Sequence[int] = (), mesh_slots: Sequence[int] = ()
) -> bytes:
    """A slot of ``chunks`` (whole sectors) behind the sector that lists them,
    with the offsets in the third of the ``models`` for ``mesh_slots``."""
    table = []
    off = SECTOR
    for c in chunks:
        table += [off, len(c)]
        off += len(c)
    table += [0] * (2 * (4 + DRAGON_CHUNKS_MAX) - len(table))
    ext_off = table[4]
    model_offsets = [ext_off + r for r in models]
    model_offsets += [0] * (MODELS_MAX - len(model_offsets))
    slots = [*mesh_slots, *[0] * (MODELS_MAX - len(mesh_slots))]

    header = pack_words(table + model_offsets) + struct.pack(f"<{MODELS_MAX}h", *slots)
    return pad_to(header, SECTOR) + b"".join(chunks)
