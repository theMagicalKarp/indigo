"""Dragon-rescue asset chunk, streamed by ``TickDragonRescueAssetStream``.

A 0x24-byte header (copied to ``g_abDragonRescueAssetHeader``), then four
pieces back to back, each given as (offset, byte size) in the header:

    0x00  0
    0x04  SPU sample data (the dragon's voice; uploaded to the top of SPU RAM)
    0x0C  the statue model (also where the header ends)
    0x14  the mirror model (the player's reflection in the statue)
    0x1C  camera path: 0x18-byte keys x, y, z, roll, pitch, yaw (CamPathKey)

zero-padded to the sector by the level slot.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo import model as model_codec
from indigo.binio import Spans, expect, expect_zero
from indigo.mesh import Vec3

HEADER_BYTES = 0x24
KEY_BYTES = 0x18


@dataclass
class CamKey:
    pos: Vec3
    roll: int
    pitch: int
    yaw: int


@dataclass
class DragonRescue:
    samples: bytes  # SPU ADPCM blocks
    statue: model_codec.AnyModel
    mirror: model_codec.AnyModel
    camera: list[CamKey] = field(default_factory=list)


def decode(data: bytes, spans: Spans | None = None) -> DragonRescue:
    spans = spans or Spans()
    h = struct.unpack_from("<9i", data, 0)
    expect(h[0] == 0, "dragon chunk: header word 0 is not 0")
    spans.add("header", 0, HEADER_BYTES)
    pieces = []
    end = HEADER_BYTES
    names = ("samples", "statue", "mirror", "camera")
    for name, off, size in zip(names, h[1::2], h[2::2], strict=True):
        expect(off == end, f"dragon chunk: {name} does not follow the previous piece")
        spans.add(name, off, off + size)
        pieces.append(data[off : off + size])
        end = off + size
    expect(end <= len(data), "dragon chunk: pieces run past the chunk")
    expect_zero(data[end:], "dragon chunk tail")
    cam = pieces[3]
    expect(len(cam) % KEY_BYTES == 0, "dragon chunk: camera path size")
    keys = []
    for o in range(0, len(cam), KEY_BYTES):
        x, y, z, roll, pitch, yaw = struct.unpack_from("<6i", cam, o)
        keys.append(CamKey((x, y, z), roll, pitch, yaw))
    return DragonRescue(
        pieces[0],
        model_codec.decode_model(pieces[1], spans.child("statue", h[3])),
        model_codec.decode_model(pieces[2], spans.child("mirror", h[5])),
        keys,
    )


def encode(d: DragonRescue) -> bytes:
    cam = b"".join(struct.pack("<6i", *k.pos, k.roll, k.pitch, k.yaw) for k in d.camera)
    pieces = [
        d.samples,
        model_codec.encode_model(d.statue),
        model_codec.encode_model(d.mirror),
        cam,
    ]
    hdr = [0]
    off = HEADER_BYTES
    for p in pieces:
        expect(len(p) % 4 == 0, "dragon chunk pieces must be word-sized")
        hdr += [off, len(p)]
        off += len(p)
    return struct.pack("<9i", *hdr) + b"".join(pieces)
