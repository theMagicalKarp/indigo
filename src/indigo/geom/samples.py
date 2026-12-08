"""Level sound samples from PCM: PS1 SPU ADPCM in the disc's block layout.

A block is 16 bytes: shift | filter << 4, a flag byte, then 28 4-bit samples.
The disc's samples open with a silent zero block; a one-shot's last data
block has flags 1 (end) and is followed by a trailer block with flags 7; a
looping sample marks its first data block 6 (loop start), the rest 2 and its
last 3 (end, jump to the loop start). Only filter 0 is used here.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from indigo.binio import expect

BLOCK_SAMPLES = 28
FLAG_END = 1
FLAG_LOOP_REGION = 2
FLAG_LOOP_START = 4
TRAILER_FLAGS = 7


def _block(pcm: Sequence[int], flags: int) -> bytes:
    """One filter-0 block: the shift that loses least on these 28 samples."""
    best: tuple[int, int, list[int]] | None = None
    for shift in range(13):
        q = [max(-8, min(7, round(s * (1 << shift) / 4096))) for s in pcm]
        err = sum((s - ((v << 12) >> shift)) ** 2 for s, v in zip(pcm, q, strict=True))
        if best is None or err < best[0]:
            best = (err, shift, q)
    assert best is not None
    _, shift, q = best
    data = bytes((q[2 * k] & 15) | (q[2 * k + 1] & 15) << 4 for k in range(BLOCK_SAMPLES // 2))
    return bytes([shift, flags]) + data


def adpcm(pcm: Sequence[int], loop: bool = False) -> bytes:
    """``pcm`` (signed 16-bit) as an SPU sample, padded to whole blocks."""
    expect(len(pcm) > 0, "empty sample")
    pcm = list(pcm) + [0] * (-len(pcm) % BLOCK_SAMPLES)
    blocks = [pcm[k : k + BLOCK_SAMPLES] for k in range(0, len(pcm), BLOCK_SAMPLES)]
    out = bytearray(16)  # the leading silent block
    for k, b in enumerate(blocks):
        last = k == len(blocks) - 1
        if loop:
            flags = FLAG_END | FLAG_LOOP_REGION if last else FLAG_LOOP_REGION
            if k == 0:
                flags |= FLAG_LOOP_START
        else:
            flags = FLAG_END if last else 0
        out += _block(b, flags)
    if not loop:
        out += bytes([0, TRAILER_FLAGS]) + bytes(14)
    return bytes(out)


def tone(freq: float, samples: int, rate: int = 11025, amp: int = 8000) -> list[int]:
    """A sine with a linear fade out."""
    return [
        round(amp * (1 - k / samples) * math.sin(2 * math.pi * freq * k / rate))
        for k in range(samples)
    ]
