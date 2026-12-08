"""geom.textures: packing textures into VRAM pages."""

from indigo import textures
from indigo.geom import textures as geom_textures


def test_texture_pack_writes_texels_and_records() -> None:
    red, blue = (248, 0, 0), (0, 0, 248)
    packed = geom_textures.pack([geom_textures.checker(red, blue)] * 3)
    assert [len(p) for p in packed.pages] == [0x40000, 0x40000]
    assert textures.decode(textures.encode(packed.textures)) == packed.textures
    rec = packed.textures[1].lod[0]
    # texture 1: the second 8-pixel slot of the first texture-page column
    assert (rec.u0, rec.v0, rec.u1, rec.tpage & 0x1F) == (32, 0, 63, 8)
    cx, cy = (rec.clut & 0x3F) * 16, rec.clut >> 6
    page1 = packed.pages[1]
    clut = [
        int.from_bytes(page1[2 * ((cy - 256) * 512 + cx - 512 + k) :][:2], "little") for k in (0, 1)
    ]
    assert sorted(clut) == sorted([geom_textures.rgb15(red), geom_textures.rgb15(blue)])
    texel0 = packed.pages[0][2 * 8] & 0xF  # VRAM x 520, y 0: texture 1's first texel
    assert clut[texel0] == geom_textures.rgb15(red)


def test_pack_places_big_textures_without_moving_small_ones() -> None:
    tiles = [geom_textures.checker((k, k, k), (0, 0, 0)) for k in range(6)]
    plain = geom_textures.pack(tiles)
    big = geom_textures.Image(256, 256, [(9, 9, 9)] * 256 * 256)
    packed = geom_textures.pack(tiles, [big], lead=4)
    assert packed.textures[:4] == plain.textures[:4]
    (p,) = packed.big
    assert (p.u0, p.v0) == (0, 0) and p.tpage & 0xF == 9  # the whole second column
    page_cols = {t.lod[0].tpage & 0xF for t in packed.textures}
    assert 9 not in page_cols
