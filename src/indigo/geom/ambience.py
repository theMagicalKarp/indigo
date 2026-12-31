"""The level bank's background sounds, synthesized: water, birds, frogs, chimes.

``VOICES`` holds the sound slots the ambient sources (type 286), portals and
whirlwinds play. The code calls the looping ones every frame, and only a
looping sample is not started again while it plays, so those must loop.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable

RATE = 11025  # samples a second, at the bank's pitch 1024
TAU = 2 * math.pi


def _seamless(pcm: list[float], fade: int) -> list[float]:
    """``pcm`` less its last ``fade`` samples, which its start fades in from, so it loops."""
    n = len(pcm) - fade
    return [
        pcm[k] * (k / fade) + pcm[n + k] * (1 - k / fade) if k < fade else pcm[k] for k in range(n)
    ]


def _scaled(pcm: list[float], amp: int) -> list[int]:
    peak = max(1e-9, max(abs(s) for s in pcm))
    return [round(s / peak * amp) for s in pcm]


def _noise(seed: int, count: int, smooth: float) -> list[float]:
    """Noise through a one-pole low-pass (``smooth`` 0 white .. 1 still)."""
    rng = random.Random(seed)
    out, y = [], 0.0
    for _ in range(count):
        y += (1 - smooth) * (rng.uniform(-1, 1) - y)
        out.append(y)
    return out


def brook() -> list[int]:
    """Running water: soft noise with bubbles in it. Loops."""
    rng = random.Random(1)
    pcm = [2.0 * s for s in _noise(1, 9216, 0.75)]
    for _ in range(26):
        at, low, size = rng.randrange(8600), rng.uniform(350, 900), rng.randrange(250, 550)
        for k in range(min(size, len(pcm) - at)):
            t = k / size
            sweep = low * (1 + 0.6 * t)
            pcm[at + k] += 0.5 * math.sin(math.pi * t) * math.sin(TAU * sweep * k / RATE)
    return _scaled(_seamless(pcm, 1024), 7000)


def waterfall() -> list[int]:
    """A steady rush of water. Loops."""
    return _scaled(_seamless(_noise(2, 9216, 0.45), 1024), 7000)


def wind() -> list[int]:
    """An updraft: low noise swelling twice a loop. Loops."""
    pcm = _seamless(_noise(3, 9216, 0.93), 1024)
    n = len(pcm)
    return _scaled([s * (0.65 + 0.35 * math.sin(2 * TAU * k / n)) for k, s in enumerate(pcm)], 8000)


def hum() -> list[int]:
    """A portal's hum: a chord whose waves fit the loop exactly. Loops."""
    n = 7168
    waves = ((72, 1.0), (108, 0.6), (144, 0.5), (145, 0.4), (216, 0.2))
    return _scaled([sum(a * math.sin(TAU * c * k / n) for c, a in waves) for k in range(n)], 6000)


def chirp(seed: int) -> list[int]:
    """A bird's call: a few quick whistled notes."""
    rng = random.Random(100 + seed)
    pcm: list[float] = []
    base = rng.uniform(1700, 2600)
    for _ in range(rng.randrange(2, 5)):
        size, low = rng.randrange(500, 1000), base * rng.uniform(0.85, 1.2)
        bend, phase = rng.uniform(-0.3, 0.35), 0.0
        for k in range(size):
            t = k / size
            phase += TAU * low * (1 + bend * t) / RATE
            pcm.append(math.sin(math.pi * t) * math.sin(phase))
        pcm += [0.0] * rng.randrange(150, 500)
    return _scaled(pcm, 7000)


def croak(seed: int) -> list[int]:
    """A frog: a rasping low buzz, twice."""
    pulse, pitch, size = 38 + 9 * seed, 210 + 50 * seed, 1500
    one = [
        math.sin(math.pi * k / size)
        * max(0.0, math.sin(TAU * pulse * k / RATE))
        * math.sin(TAU * pitch * k / RATE)
        for k in range(size)
    ]
    return _scaled(one + [0.0] * 500 + one, 8000)


def chime(seed: int) -> list[int]:
    """A struck chime ringing out."""
    base = (523.0, 587.0, 698.0, 784.0)[seed % 4]
    partials = ((1.0, 1.0, 5), (2.76, 0.5, 9), (5.4, 0.25, 14))
    return _scaled(
        [
            sum(
                a * math.exp(-d * k / 6000) * math.sin(TAU * base * r * k / RATE)
                for r, a, d in partials
            )
            for k in range(6000)
        ],
        7000,
    )


# sound slot -> how to make its sample, whether it loops
VOICES: dict[int, tuple[Callable[[], list[int]], bool]] = {
    0x06: (brook, True),
    **{0x07 + k: (lambda k=k: chirp(k), False) for k in range(8)},
    0x0F: (lambda: croak(0), False),
    0x10: (lambda: croak(1), False),
    0x12: (waterfall, True),
    **{0x15 + k: (lambda k=k: chime(k), False) for k in range(4)},
    0x1A: (hum, True),  # SFX_PORTAL_HUM
    0x36: (wind, True),  # SFX_WHIRLWIND
}
