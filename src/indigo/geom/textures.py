"""World textures from images: the two VRAM pages and their UV records.

A level's two TIM pages are uploaded to VRAM x 512..1023, y 0..255 and
256..511 (16-bit pixels). Everything textured in the level reads them: world
textures, but also the player, the actors and the HUD, whose model faces name a
CLUT and texture page there.

Each world texture here is 32 x 32 texels, 4-bit (16-colour CLUT): 8 VRAM
pixels wide in a 64-pixel texture-page column. ``RenderWorldChunks`` reads
a record's top-left UV and top-right UV and derives the bottom corners by
adding 0x1F00 (unless the pair's tpage bits 12..15 pick another cell
orientation, ``uvbake``), so a record covers 32 texel rows. For a plain
texture the builder points all 21 detail pairs (whole texture, 2 x 2 and
4 x 4 sub-tiles on the disc) at the whole texture: the near mesh then
repeats it on each sub-tile. A UV-baked record (``uvbake``) instead points
its sub-tile pairs into a 64 x 64 detail image.

CLUTs fill the bottom of the second page in 16-row bands, from the bottom band
upwards. A world texture's CLUT takes a band column: its palette, then 15 rows
fading to grey 128. ``RenderWorldChunks`` draws a far, unsubdivided face with
its LOD record's first pair and adds 0..15 to that pair's CLUT row as the face
nears the subdivision distance (and the disc lays its palettes out so), so a
lone palette row would have the face sample whatever lies below it. A model's
CLUT is read as is; 16 of them share a band column.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from indigo import png
from indigo.binio import FormatError, expect
from indigo.textures import DETAIL_PAIRS, LOD_PAIRS, UvPair, WorldTexture

Rgb = tuple[int, int, int]

PAGE_W, PAGE_H = 512, 256  # VRAM pixels per TIM page
VRAM_X = 512  # the pages' VRAM x
TEX = 32  # texels per texture edge
COLORS = 16  # 4-bit CLUT
TPAGE_COLUMN = 64  # VRAM pixels per texture-page column
TPAGE_FLAGS = 0x8000  # set on every disc LOD record's tpage word
FADE_ROWS = 16  # a world CLUT's band: the palette, then rows fading to FADE_TO
FADE_TO = (128, 128, 128)  # texture grey: the face draws in its vertex colour
CLUTS_PER_ROW = PAGE_W // COLORS
CLEAR_BELOW = 16  # a ``clear`` image's palette colours this dark are transparent


@dataclass
class Image:
    """``w`` x ``h`` RGB pixels, row-major; ``clear``: its black is transparent;
    ``corner``: it must lie in the corner of a texture page (UV 0, 0)."""

    w: int
    h: int
    pixels: Sequence[Rgb]
    clear: bool = False
    corner: bool = False


def from_rgba(w: int, h: int, pixels: Sequence[Sequence[int]]) -> Image:
    """An image box-filtered to a 32 x 32 texture (alpha dropped)."""
    out: list[Rgb] = []
    for ty in range(TEX):
        y0, y1 = ty * h // TEX, max(ty * h // TEX + 1, (ty + 1) * h // TEX)
        for tx in range(TEX):
            x0, x1 = tx * w // TEX, max(tx * w // TEX + 1, (tx + 1) * w // TEX)
            px = [pixels[y * w + x] for y in range(y0, y1) for x in range(x0, x1)]
            r, g, b = (sum(p[k] for p in px) // len(px) for k in range(3))
            out.append((r, g, b))
    return Image(TEX, TEX, out)


def load_png(path: Path) -> Image:
    """A PNG file as a 32 x 32 texture (``from_rgba``)."""
    try:
        return from_rgba(*png.decode(path.read_bytes()))
    except FormatError as e:
        raise FormatError(f"{path}: {e}") from e


def rgb15(c: Rgb) -> int:
    """A VRAM colour. 0x0000 is the GPU's transparent texel, so black stays (1, 1, 1)."""
    r, g, b = (v >> 3 for v in c)
    return (r | g << 5 | b << 10) or 0x0421


def quantize(img: Image, n: int = COLORS) -> tuple[list[Rgb], list[int]]:
    """Median-cut ``img`` to at most ``n`` colours: (palette, per-pixel indices)."""
    boxes = [sorted(set(img.pixels))]
    while len(boxes) < n:
        k = max(range(len(boxes)), key=lambda i: _spread(boxes[i]))
        box = boxes[k]
        if len(box) < 2:
            break
        axis = max(range(3), key=lambda a: max(c[a] for c in box) - min(c[a] for c in box))
        box.sort(key=lambda c: c[axis])
        boxes[k : k + 1] = [box[: len(box) // 2], box[len(box) // 2 :]]
    palette = [
        (
            sum(c[0] for c in box) // len(box),
            sum(c[1] for c in box) // len(box),
            sum(c[2] for c in box) // len(box),
        )
        for box in boxes
    ]
    where = {c: k for k, box in enumerate(boxes) for c in box}
    return palette, [where[p] for p in img.pixels]


def _joined(images: Sequence[Image]) -> Image:
    """All of ``images``' pixels as one row (to share a palette)."""
    px = [p for img in images for p in img.pixels]
    return Image(len(px), 1, px)


def _spread(box: list[Rgb]) -> int:
    if len(box) < 2:
        return -1
    return max(max(c[a] for c in box) - min(c[a] for c in box) for a in range(3))


DETAIL = 64  # a UV-baked record's detail image edge
RECORD_SLOTS = 5  # 32 x 32 slots a UV-baked record takes (64 x 64 detail + far tile)
# a pair's tpage bits 12..15: its cell orientation (g_anWorldChunkQuadUvOrientPairs
# entry; uvbake): 12 = 32 texels, transposed; 4 = 16 texels, transposed
ORIENT_2X2 = 0xC000
ORIENT_4X4 = 0x4000
MAX_BIG = 256  # a big texture's edge, at most: one texture-page column (4-bit)
SLOTS_PER_COLUMN = TPAGE_COLUMN // (TEX // 4)  # 32 x 32 slots across a page column


@dataclass
class Placed:
    """Where a big texture landed: its CLUT, texture page and top-left texel."""

    clut: int
    tpage: int  # TPAGE_FLAGS | page << 4 | VRAM x / 64
    u0: int
    v0: int


@dataclass
class Packed:
    pages: list[bytes]  # 2 x PAGE_W x PAGE_H 16-bit pixels
    textures: list[WorldTexture]
    big: list[Placed] = field(default_factory=list)


Slot = tuple[int, int, int, int]  # page, column, row, slot within the row


def _clut_slot_rows(world: int, models: int) -> int:
    """32-texel slot rows page 1 gives up to the CLUT bands of ``world`` world
    textures and ``models`` model textures (at least one)."""
    columns = world + -(-models // FADE_ROWS)
    bands = -(-columns // CLUTS_PER_ROW)
    return max(1, -(-bands * FADE_ROWS // TEX))


def _slots(clut_rows: int = 1, vram_rows: int = 2 * PAGE_H) -> list[Slot]:
    """Every 32 x 32 4-bit texture slot, in fill order, the last ``clut_rows`` slot
    rows of the ``vram_rows`` used kept for CLUTs."""
    expect(PAGE_H <= vram_rows <= 2 * PAGE_H, f"vram_rows {vram_rows} out of range")
    out = []
    for page in range(2):
        rows = (vram_rows - PAGE_H) // TEX - clut_rows if page == 1 else PAGE_H // TEX
        for col in range(PAGE_W // TPAGE_COLUMN):
            for r in range(rows):
                for k in range(SLOTS_PER_COLUMN):
                    out.append((page, col, r, k))
    return out


def _vram_xy(s: Slot) -> tuple[int, int]:
    page, col, r, k = s
    return VRAM_X + col * TPAGE_COLUMN + k * TEX // 4, page * PAGE_H + r * TEX


def slots_for(img: Image) -> tuple[int, int]:
    """A big texture's footprint in 32 x 32 slots (across, down)."""
    return -(-img.w // TEX), -(-img.h // TEX)


def capacity(world: int, models: int, vram_rows: int = 2 * PAGE_H) -> int:
    """32 x 32 slots the two pages hold beside the CLUTs of ``world`` world
    textures and ``models`` model textures."""
    return len(_slots(_clut_slot_rows(world, models), vram_rows))


def pack(
    images: Sequence[Image],
    big: Sequence[Image] = (),
    lead: int = 0,
    background: Rgb = (128, 128, 128),
    records: Sequence[tuple[Image, Image]] = (),
    vram_rows: int = 2 * PAGE_H,
) -> Packed:
    """Pack 32 x 32 images as 4-bit textures into two fresh pages: the first
    ``lead`` of them first, then the ``big`` ones (up to 256 x 256, each in
    one texture-page column, ``Packed.big``), then the rest, then the
    UV-baked ``records`` (detail image, far tile; ``uvbake``), whose world
    textures follow the images'. Each texture gets its own CLUT. Only the first
    ``vram_rows`` rows of the pages are used."""
    clut_rows = _clut_slot_rows(len(images) + len(records), len(big))
    slots = _slots(clut_rows, vram_rows)
    columns = [
        (VRAM_X + k * COLORS, vram_rows - FADE_ROWS * (band + 1))
        for band in range(clut_rows * TEX // FADE_ROWS)
        for k in range(CLUTS_PER_ROW)
    ]
    expect(
        len(images) + sum(a * d for a, d in map(slots_for, big)) + RECORD_SLOTS * len(records)
        <= len(slots),
        f"{len(images)} textures and {len(big)} big ones do not fit",
    )
    vram = [[rgb15(background)] * PAGE_W for _ in range(2 * PAGE_H)]
    free = set(slots)
    bands = iter(columns)
    model_cluts: list[tuple[int, int]] = []

    def put(*at: tuple[Image, int, int], fade: bool = True) -> int:
        """Write each image at its VRAM (x, y), all on the next CLUT (one
        palette for them all; a world texture's fading down its band, a
        model's alone); returns the CLUT word."""
        if fade:
            cx, cy = next(bands)
        else:
            if not model_cluts:
                x, y = next(bands)
                model_cluts.extend((x, y + k) for k in reversed(range(FADE_ROWS)))
            cx, cy = model_cluts.pop()
        palette, idx = quantize(_joined([img for img, _, _ in at]))
        clear = any(img.clear for img, _, _ in at)
        for row in range(FADE_ROWS if fade else 1):
            for k, (r, g, b) in enumerate(palette):
                fr, fg, fb = FADE_TO
                t, n = row, FADE_ROWS - 1
                faded = (r + (fr - r) * t // n, g + (fg - g) * t // n, b + (fb - b) * t // n)
                see_through = clear and max(r, g, b) < CLEAR_BELOW
                vram[cy + row][cx - VRAM_X + k] = 0 if see_through else rgb15(faded)
        for img, x, y in at:
            mine, idx = idx[: len(img.pixels)], idx[len(img.pixels) :]
            for ty in range(img.h):
                row = mine[ty * img.w : (ty + 1) * img.w] + [0] * (-img.w % 4)
                for tx in range(0, len(row), 4):
                    a, b, c, d = row[tx : tx + 4]
                    vram[y + ty][x - VRAM_X + tx // 4] = a | b << 4 | c << 8 | d << 12
        return cy << 6 | cx >> 4

    def small(img: Image) -> WorldTexture:
        expect(img.w == TEX and img.h == TEX, f"textures are {TEX}x{TEX} (got {img.w}x{img.h})")
        x, y = take(1, 1)
        clut = put((img, x, y))
        u0 = (x - VRAM_X) % TPAGE_COLUMN * 4
        v0 = y % PAGE_H
        tpage = TPAGE_FLAGS | (y // PAGE_H) << 4 | x // TPAGE_COLUMN
        pair = UvPair(u0, v0, clut, u0 + TEX - 1, v0, tpage)
        return WorldTexture([pair] * LOD_PAIRS, [pair] * DETAIL_PAIRS)

    def place(img: Image) -> Placed:
        expect(
            0 < img.w <= MAX_BIG and 0 < img.h <= MAX_BIG,
            f"a model texture is at most {MAX_BIG} x {MAX_BIG} (got {img.w} x {img.h})",
        )
        what = f"no room for a {img.w} x {img.h} model texture"
        x, y = take(*slots_for(img), what, img.corner)
        clut = put((img, x, y), fade=False)
        tpage = TPAGE_FLAGS | (y // PAGE_H) << 4 | x // TPAGE_COLUMN
        return Placed(clut, tpage, (x - VRAM_X) % TPAGE_COLUMN * 4, y % PAGE_H)

    def baked(detail: Image, tile: Image) -> WorldTexture:
        """A UV-baked record (``uvbake``): the far tile on its LOD pairs and
        whole-texture pair, the 64 x 64 detail image on its 2 x 2 and 4 x 4
        cell pairs (transposed orientations), one CLUT."""
        expect(detail.w == detail.h == DETAIL and tile.w == tile.h == TEX, "baked record size")
        dx, dy = take(DETAIL // TEX, DETAIL // TEX)
        tx, ty = take(1, 1)
        clut = put((detail, dx, dy), (tile, tx, ty))
        tu, tv = (tx - VRAM_X) % TPAGE_COLUMN * 4, ty % PAGE_H
        whole = UvPair(
            tu, tv, clut, tu + TEX - 1, tv, TPAGE_FLAGS | (ty // PAGE_H) << 4 | tx // TPAGE_COLUMN
        )
        du, dv = (dx - VRAM_X) % TPAGE_COLUMN * 4, dy % PAGE_H
        page = (dy // PAGE_H) << 4 | dx // TPAGE_COLUMN
        cells = [
            UvPair(
                du + r * size,
                dv + c * size,
                clut,
                du + r * size + size - 1,
                dv + c * size,
                page | orient,
            )
            for n, orient in ((2, ORIENT_2X2), (4, ORIENT_4X4))
            for size in [DETAIL // n]
            for r in range(n)
            for c in range(n)
        ]
        return WorldTexture([whole] * LOD_PAIRS, [whole, *cells])

    def take(
        across: int, down: int, what: str = "no room for a texture", corner: bool = False
    ) -> tuple[int, int]:
        """The VRAM (x, y) of the first free ``across`` x ``down`` block of slots
        in one texture-page column (in its ``corner``); marks it used."""
        for page, col, r, k in slots:
            if corner and (r or k):
                continue
            rect = [(page, col, r + i, k + j) for i in range(down) for j in range(across)]
            if all(s in free for s in rect):
                free.difference_update(rect)
                return _vram_xy((page, col, r, k))
        raise FormatError(what)

    textures = [small(img) for img in images[:lead]]
    placed = [place(img) for img in big]
    textures += [small(img) for img in images[lead:]]
    textures += [baked(d, t) for d, t in records]
    pages = []
    for p in range(2):
        rows = vram[p * PAGE_H : (p + 1) * PAGE_H]
        pages.append(b"".join(v.to_bytes(2, "little") for row in rows for v in row))
    return Packed(pages, textures, placed)


def checker(a: Rgb, b: Rgb, cells: int = 4) -> Image:
    """A 32 x 32 two-colour checkerboard of ``cells`` x ``cells`` squares."""
    step = TEX // cells
    return Image(
        TEX,
        TEX,
        [a if (x // step + y // step) % 2 == 0 else b for y in range(TEX) for x in range(TEX)],
    )
