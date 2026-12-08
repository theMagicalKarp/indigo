"""Resident mesh directory (WAD slot 8, ``pete``), read by ``LoadActorMeshTables``.

    0x000  payload byte size (copied to the top of RAM)
    0x004  up to 64 x (slot-file offset, g_apActorMeshTable slot), 0-terminated
    0x800  payload: the models, back to back

The stored payload size overstates the file on the real disc (it ends 0x448
bytes past the slot), so it is kept as-is rather than recomputed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from indigo import model as model_codec
from indigo.binio import (
    SECTOR,
    Spans,
    expect,
    expect_zero,
    i32,
    pack_words,
    pad_to,
)

ENTRIES_MAX = 64


@dataclass
class ResidentModel:
    mesh_slot: int
    model: model_codec.AnyModel


@dataclass
class MeshDirectory:
    models: list[ResidentModel] = field(default_factory=list)
    payload_size: int | None = None  # None: the real payload length


def decode(data: bytes, spans: Spans | None = None) -> MeshDirectory:
    spans = spans or Spans()
    spans.add("header", 0, SECTOR)
    entries = []
    for k in range(ENTRIES_MAX):
        off, slot = i32(data, 4 + 8 * k), i32(data, 8 + 8 * k)
        if off == 0:
            break
        entries.append((off, slot))
    expect_zero(data[4 + 8 * len(entries) : SECTOR], "pete header tail")
    offsets = [o for o, _ in entries]
    expect(offsets == sorted(offsets) and offsets[0] == SECTOR, "pete: models out of order")
    models = []
    end = SECTOR
    for k, (off, slot) in enumerate(entries):
        name = f"model slot {slot}"
        sub = spans.child(name, off)
        if k + 1 < len(entries):
            end = offsets[k + 1]
            model = model_codec.decode_model(data[off:end], sub)
        else:
            model, end = model_codec.decode_last(data, off, model_codec.decode_model, sub)
        spans.add(name, off, end)
        models.append(ResidentModel(slot, model))
    expect_zero(data[end:], "pete tail")
    payload = i32(data, 0)
    real = end - SECTOR
    return MeshDirectory(models, None if payload == real else payload)


def encode(directory: MeshDirectory) -> bytes:
    expect(len(directory.models) <= ENTRIES_MAX, "too many resident models")
    table = []
    body = bytearray()
    for m in directory.models:
        table += [SECTOR + len(body), m.mesh_slot]
        body += model_codec.encode_model(m.model)
    size = len(body) if directory.payload_size is None else directory.payload_size
    header = pad_to(pack_words([size, *table]), SECTOR)
    return pad_to(header + bytes(body), SECTOR)
