"""Level sample bank (bundle section 9) and the SPU sample data it addresses.

Bank payload (``RelocateLevelSampleBank``):

    0x000  0x100 sound-id bytes (``LEVEL_SFX(i)``: sound slot -> entry index)
    0x100  entry count n
    0x104  n x ``SAMPLEENTRY`` (sample_bank.h): SPU offset (from
           SPU_SAMPLE_BASE), loop flag, volume, pitch, pitch spread, pitch
           step, pitch mode

The SPU data (after the two TIM pages in the level's first chunk, uploaded to
SPU RAM at SPU_SAMPLE_BASE) is the bank's samples back to back, then zero
padding. A sample is PS1 ADPCM: 16-byte blocks up to the one whose flag byte
has the end bit. A looping sample (loop flag 1, end flags 3) stops there; a
one-shot (end flags 1) is followed by one trailer block (flags 7). Several
entries may share a sample; samples are stored in SPU order and entries refer
to them by index.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo.binio import Spans, expect, expect_zero, i32

SOUND_IDS = 0x100
ENTRY = struct.Struct("<IIhHHHi")
BLOCK = 16
FLAG_END = 1


@dataclass
class SampleEntry:
    sample: int  # index into SampleBank.samples
    loop: int  # 1: looping sample (no trailer block)
    volume: int
    pitch: int
    pitch_spread: int
    pitch_step: int
    pitch_mode: int  # enum SamplePitchMode


@dataclass
class SampleBank:
    sound_ids: bytes = bytes(SOUND_IDS)
    entries: list[SampleEntry] = field(default_factory=list)
    samples: list[bytes] = field(default_factory=list)  # ADPCM, incl. a one-shot's trailer


def sample_length(spu: bytes, off: int, loop: bool) -> int:
    """Byte length of the ADPCM sample at ``off`` (blocks through the end flag, + trailer)."""
    q = off
    while True:
        expect(q + BLOCK <= len(spu), f"sample at {off:#x} runs past the SPU data")
        flags = spu[q + 1]
        q += BLOCK
        if flags & FLAG_END:
            break
    return q - off + (0 if loop else BLOCK)


def decode(data: bytes, spu: bytes, spans: Spans | None = None) -> SampleBank:
    spans = spans or Spans()
    n = i32(data, SOUND_IDS)
    expect(len(data) == SOUND_IDS + 4 + n * ENTRY.size, "sample bank size")
    spans.add("sound_ids", 0, SOUND_IDS)
    spans.add("entries", SOUND_IDS, len(data))
    raw = [ENTRY.unpack_from(data, SOUND_IDS + 4 + k * ENTRY.size) for k in range(n)]
    loops: dict[int, int] = {}
    for off, loop, *_ in raw:
        expect(loops.setdefault(off, loop) == loop, f"sample {off:#x}: entries disagree on loop")
    order = sorted(loops)
    samples = []
    p = 0
    for off in order:
        expect(off == p, f"SPU gap before sample {off:#x} (expected {p:#x})")
        size = sample_length(spu, off, bool(loops[off]))
        samples.append(spu[off : off + size])
        p = off + size
    expect_zero(spu[p:], "SPU data after the last sample")
    index = {off: k for k, off in enumerate(order)}
    entries = [SampleEntry(index[r[0]], *r[1:]) for r in raw]
    return SampleBank(data[:SOUND_IDS], entries, samples)


def sample_offsets(bank: SampleBank) -> list[int]:
    offs = []
    p = 0
    for s in bank.samples:
        expect(len(s) % BLOCK == 0, "ADPCM sample length is not a multiple of 16")
        offs.append(p)
        p += len(s)
    return offs


def spu_image(bank: SampleBank) -> bytes:
    """The SPU data the TIM/SPU chunk carries (unpadded)."""
    return b"".join(bank.samples)


def encode(bank: SampleBank) -> bytes:
    expect(len(bank.sound_ids) == SOUND_IDS, "sound id table is 0x100 bytes")
    offs = sample_offsets(bank)
    out = bytearray(bank.sound_ids + struct.pack("<i", len(bank.entries)))
    for e in bank.entries:
        expect(0 <= e.sample < len(offs), f"entry refers to missing sample {e.sample}")
        out += ENTRY.pack(
            offs[e.sample],
            e.loop,
            e.volume,
            e.pitch,
            e.pitch_spread,
            e.pitch_step,
            e.pitch_mode,
        )
    return bytes(out)
