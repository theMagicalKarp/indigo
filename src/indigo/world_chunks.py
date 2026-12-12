"""World chunks (bundle section 2), drawn only by hand-written ``RenderWorldChunks``.

Section payload: chunk count, then that many chunk offsets (relative to the
section's size word, minus 4), then the chunks back to back.

Chunk (offsets in bytes):

    0x00  cull centre x << 16 | y
    0x04  cull centre z << 16 | flags (3 bits) << 13 | radius (13 bits)
    0x08  origin x << 16 | y
    0x0C  origin z << 16 | OT offset
    0x10  LOD (far) mesh counts: vertices, colours, faces, 0
    0x14  detail (near) mesh counts: vertices, colours, faces, start word
    0x18  pending chunk-anim keyframe per deferred table (0xFF = none)
    0x1C  LOD mesh: vertex words, colour words, 2-word faces
          detail mesh: vertex words, colour words, second colour words, 4-word faces

Vertex words are ``x:11 | y:11 | z:10`` (high to low) relative to the origin;
both meshes map them to world space as ``(origin + v) * 16``. Colours are
0x00BBGGRR. The detail mesh carries two colour sets (``RenderWorldChunks``
depth-cues from the first towards the second).

A face lists its vertex and colour indices high byte/field first. A triangle
repeats its third vertex index as the fourth (and, on the real disc, its third
colour index too); a quad's last two colour indices may be equal.

LOD face: word 0 = vertex indices (four 6-bit fields from bit 26 down to bit
8), depth bias in bits 0..4, flag bits 5..7 (0x80: skip backface cull); word 1
= colour indices (same fields), bits 0..7 = draw-mode bits (0x4: translucent,
bits 0..1 its blend mode, 0xF8 OT bias).

Detail face: word 0 = vertex indices (four bytes), word 1 = colour indices
(four bytes), word 2 = texture (bits 0..6, record index; bit 7: translucent,
with the texture then in the signed top byte, -1 = untextured), UV rotation
(bits 8..9) and ``tex_aux`` (bits 10..23); word 3 = flags (bits 0..7: 0x1 far
OT, 0x2 flipped winding, 0x4 double-sided, 0x38 depth bias, 0x80 ...) and
``aux`` (bits 8..31).

Edge neighbours: word 2 bits 20..31 and word 3 bits 8..19 and 20..31 (and,
on a quad, word 2 bits 8..19) are signed offsets, one per edge, from the
face's slot in ``RenderWorldChunks``' per-face flag table to the slot of the
face across that edge (0: none). A chunk's ``ot_offset`` is its first face's
slot. The renderer marks how far it subdivided each face there and stitches
edges whose neighbour differs; ``geom.chunks.link_faces`` has the edge order.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo.binio import Spans, expect, i32, pack_words

HEADER_BYTES = 0x1C
NO_KEYFRAME = 0xFF

Vec3 = tuple[int, int, int]
Rgb = tuple[int, int, int]


@dataclass
class LodFace:
    verts: tuple[int, ...]  # 3 or 4 vertex indices (< 64)
    colors: tuple[int, ...]  # same count, colour indices (< 64)
    depth_bias: int = 0  # word 0 bits 0..4
    flags: int = 0  # word 0 bits 5..7
    mode: int = 0  # word 1 bits 0..7


@dataclass
class DetailFace:
    verts: tuple[int, ...]  # 3 or 4 vertex indices (< 256)
    colors: tuple[int, ...]  # same count
    texture: int = 0  # word 2 bits 0..7 (bit 7: translucent, texture in alt_texture)
    rotation: int = 0  # word 2 bits 8..9
    tex_aux: int = 0  # word 2 bits 10..23
    alt_texture: int = 0  # word 2 bits 24..31, signed
    flags: int = 0  # word 3 bits 0..7
    aux: int = 0  # word 3 bits 8..31


@dataclass
class LodMesh:
    verts: list[Vec3] = field(default_factory=list)
    colors: list[Rgb] = field(default_factory=list)
    faces: list[LodFace] = field(default_factory=list)


@dataclass
class DetailMesh:
    verts: list[Vec3] = field(default_factory=list)
    colors: list[Rgb] = field(default_factory=list)
    far_colors: list[Rgb] = field(default_factory=list)  # same length as colors
    faces: list[DetailFace] = field(default_factory=list)


@dataclass
class WorldChunk:
    center: Vec3
    radius: int
    cull_flags: int  # 3 bits
    origin: Vec3
    ot_offset: int
    lod: LodMesh
    detail: DetailMesh
    keyframes: bytes = bytes([NO_KEYFRAME] * 4)


def _vert(w: int) -> Vec3:
    return w >> 21, (w >> 10) & 0x7FF, w & 0x3FF


def _pack_vert(v: Vec3) -> int:
    x, y, z = v
    expect(0 <= x < 0x800 and 0 <= y < 0x800 and 0 <= z < 0x400, f"vertex {v} out of range")
    return x << 21 | y << 10 | z


def _rgb(w: int) -> Rgb:
    expect(w >> 24 == 0, "colour word has a nonzero top byte")
    return w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF


def _pack_rgb(c: Rgb) -> int:
    r, g, b = c
    return r | g << 8 | b << 16


def _face_indices(
    wv: int, wc: int, shifts: tuple[int, ...], mask: int
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """(vertex, colour) indices; a repeated third vertex index makes a triangle."""
    verts = tuple((wv >> s) & mask for s in shifts)
    colors = tuple((wc >> s) & mask for s in shifts)
    if verts[2] != verts[3]:
        return verts, colors
    expect(colors[2] == colors[3], "triangle whose fourth colour index is not its third")
    return verts[:3], colors[:3]


def _pack_face(
    verts: tuple[int, ...], colors: tuple[int, ...], shifts: tuple[int, ...], mask: int
) -> tuple[int, int]:
    expect(len(verts) in (3, 4), "faces have 3 or 4 vertices")
    expect(len(colors) == len(verts), "a face needs one colour index per vertex")
    expect(len(verts) == 3 or verts[2] != verts[3], "quad with equal third and fourth vertex")
    return _pack_indices(verts, shifts, mask), _pack_indices(colors, shifts, mask)


def _pack_indices(idx: tuple[int, ...], shifts: tuple[int, ...], mask: int) -> int:
    full = (*idx, idx[2]) if len(idx) == 3 else idx
    out = 0
    for i, s in zip(full, shifts, strict=True):
        expect(0 <= i <= mask, f"index {i} out of range")
        out |= i << s
    return out


LOD_SHIFTS = (26, 20, 14, 8)
DETAIL_SHIFTS = (24, 16, 8, 0)


def _u32s(data: bytes, off: int, n: int) -> list[int]:
    return list(struct.unpack_from(f"<{n}I", data, off))


def decode_chunk(data: bytes, o: int) -> tuple[WorldChunk, int]:
    c0, c1, o0, o1 = _u32s(data, o, 4)
    lv, lc, lf, l3, dv, dc, df, dstart = data[o + 0x10 : o + 0x18]
    keyframes = data[o + 0x18 : o + 0x1C]
    expect(l3 == 0, "LOD count byte 3 is nonzero")
    p = o + HEADER_BYTES
    lod = LodMesh([_vert(w) for w in _u32s(data, p, lv)])
    p += 4 * lv
    lod.colors = [_rgb(w) for w in _u32s(data, p, lc)]
    p += 4 * lc
    for k in range(lf):
        w0, w1 = _u32s(data, p + 8 * k, 2)
        lod.faces.append(
            LodFace(
                *_face_indices(w0, w1, LOD_SHIFTS, 0x3F),
                w0 & 0x1F,
                (w0 >> 5) & 7,
                w1 & 0xFF,
            )
        )
    p += 8 * lf
    expect(p - o == HEADER_BYTES + 4 * dstart, "detail mesh start word")
    det = DetailMesh([_vert(w) for w in _u32s(data, p, dv)])
    p += 4 * dv
    det.colors = [_rgb(w) for w in _u32s(data, p, dc)]
    p += 4 * dc
    det.far_colors = [_rgb(w) for w in _u32s(data, p, dc)]
    p += 4 * dc
    for k in range(df):
        w0, w1, w2, w3 = _u32s(data, p + 16 * k, 4)
        det.faces.append(
            DetailFace(
                *_face_indices(w0, w1, DETAIL_SHIFTS, 0xFF),
                w2 & 0xFF,
                (w2 >> 8) & 3,
                (w2 >> 10) & 0x3FFF,
                struct.unpack("b", bytes([w2 >> 24]))[0],
                w3 & 0xFF,
                w3 >> 8,
            )
        )
    p += 16 * df
    chunk = WorldChunk(
        center=(c0 >> 16, c0 & 0xFFFF, c1 >> 16),
        radius=c1 & 0x1FFF,
        cull_flags=(c1 >> 13) & 7,
        origin=(o0 >> 16, o0 & 0xFFFF, o1 >> 16),
        ot_offset=o1 & 0xFFFF,
        lod=lod,
        detail=det,
        keyframes=keyframes,
    )
    return chunk, p


def encode_chunk(ch: WorldChunk) -> bytes:
    lod, det = ch.lod, ch.detail
    expect(len(lod.verts) <= 64 and len(lod.colors) <= 64, "LOD mesh: at most 64 verts/colours")
    expect(len(lod.faces) < 256, "LOD mesh: at most 255 faces")
    expect(len(det.verts) < 256 and len(det.colors) < 256, "detail mesh: at most 255 verts/colours")
    expect(len(det.faces) < 256, "detail mesh: at most 255 faces")
    expect(len(det.far_colors) == len(det.colors), "detail mesh: far_colors length")
    lod_words = [_pack_vert(v) for v in lod.verts] + [_pack_rgb(c) for c in lod.colors]
    for f in lod.faces:
        wv, wc = _pack_face(f.verts, f.colors, LOD_SHIFTS, 0x3F)
        lod_words += [wv | (f.flags & 7) << 5 | (f.depth_bias & 0x1F), wc | (f.mode & 0xFF)]
    expect(len(lod_words) < 256, "LOD mesh too large for the detail start byte")
    det_words = (
        [_pack_vert(v) for v in det.verts]
        + [_pack_rgb(c) for c in det.colors]
        + [_pack_rgb(c) for c in det.far_colors]
    )
    for f in det.faces:
        expect(-128 <= f.alt_texture < 128, "alt_texture is a signed byte")
        wv, wc = _pack_face(f.verts, f.colors, DETAIL_SHIFTS, 0xFF)
        det_words += [
            wv,
            wc,
            (f.texture & 0xFF)
            | (f.rotation & 3) << 8
            | (f.tex_aux & 0x3FFF) << 10
            | (f.alt_texture & 0xFF) << 24,
            (f.flags & 0xFF) | (f.aux & 0xFFFFFF) << 8,
        ]
    cx, cy, cz = ch.center
    ox, oy, oz = ch.origin
    head = [
        cx << 16 | cy,
        cz << 16 | (ch.cull_flags & 7) << 13 | (ch.radius & 0x1FFF),
        ox << 16 | oy,
        oz << 16 | ch.ot_offset,
    ]
    counts = bytes(
        [len(lod.verts), len(lod.colors), len(lod.faces), 0]
        + [len(det.verts), len(det.colors), len(det.faces), len(lod_words)]
    ) + bytes(ch.keyframes)
    words = [w & 0xFFFFFFFF for w in head + lod_words + det_words]
    return struct.pack("<4I", *words[:4]) + counts + struct.pack(f"<{len(words) - 4}I", *words[4:])


def decode(data: bytes, spans: Spans | None = None) -> list[WorldChunk]:
    spans = spans or Spans()
    n = i32(data, 0)
    offs = [i32(data, 4 + 4 * k) for k in range(n)]
    p = 4 + 4 * n
    spans.add("table", 0, p)
    chunks = []
    for k, o in enumerate(offs):
        expect(o == p, f"chunk {k} is not where the previous one ended")
        ch, end = decode_chunk(data, o)
        spans.add(f"chunk[{k}]", o, end)
        chunks.append(ch)
        p = end
    expect(p == len(data), "world chunks section has trailing data")
    return chunks


def encode(chunks: list[WorldChunk]) -> bytes:
    blobs = [encode_chunk(ch) for ch in chunks]
    offs = []
    p = 4 + 4 * len(chunks)
    for b in blobs:
        offs.append(p)
        p += len(b)
    return pack_words([len(chunks), *offs]) + b"".join(blobs)
