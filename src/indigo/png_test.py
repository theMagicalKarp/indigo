"""png: the PNG codec."""

import pytest

from indigo import png
from indigo.binio import FormatError


def test_png_round_trips_rgb_and_rgba() -> None:
    rgb = [(x * 30, y * 40, (x + y) * 10) for y in range(5) for x in range(7)]
    w, h, px = png.decode(png.encode(7, 5, rgb))
    assert (w, h) == (7, 5) and px == [(*p, 255) for p in rgb]
    rgba = [(1, 2, 3, k) for k in range(12)]
    assert png.decode(png.encode(4, 3, rgba))[2] == rgba


def test_png_rejects_non_png() -> None:
    with pytest.raises(FormatError):
        png.decode(b"GIF89a" + bytes(20))
