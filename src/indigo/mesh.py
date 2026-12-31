"""Actor-model leaves: face lists, colours, vertex streams, player frames, collision shapes.

Readers (all hand-written asm): ``EmitActorDrawList`` /
``EmitSecondaryActorPrimitives`` (actor frames, faces, face patches),
``RasterizeSpyroModel`` (player frames), ``DispatchActorContactAtSphere``
(collision shapes), ``RefreshActorDerivedState`` (frame -> collision model).

Several packed fields share bits with their neighbours (the decoders' shifts
overlap). Every field below is stored as the decoder reads it; encoding
checks that the fields agree on the shared bits and raises otherwise.

**Face list**: size word (bytes after it), then records. Word 0 bit 31 picks
a quad, flag bits 0..3 (``FACE_*``); a textured face adds three texture words
(``FaceTexture``).

    tri     w0 = v0 << 22 | v1 << 13 | v2 << 4 | flags
            w1 = depth << 28 | c0 << 19 | c1 << 10 | c2 << 1 | translucent
    quad    w0 = 1 << 31 | (as tri), w1 as tri, w2 = c3 << 11 | v3 << 2
    sprite  quad with FACE_SPRITE: one vertex and colour, w1 holds
            c0 << 19 | width << 10 | height << 1; always textured (5 words)

**Actor vertex stream** (one per frame): the first vertex is a full word, and
bit 0 of every vertex says whether the next one is a halfword delta. Full
words come first (their count is in the frame record), then the halfwords,
zero-padded to 4.

    full   x = w[21:31], y = w[11:21], z = w[1:11]   (signed; z x4: the
           reader sign-extends w[0:12], flag bit included, and doubles it)
    delta  dx = h[11:15], dy = h[6:10], dz = h[1:5]  (signed; scaled by
           2 << m_ShortEncodeShift; y and z are subtracted)

**Player frame**: 0x18-byte header (two words, a 3 x 10-bit byte-stream offset
word, a 2 x 16-bit halfword-stream offset word, two packed origin vectors),
then the halfword streams of the player's three body parts, their byte streams,
zero pad. A vertex is one op; the op before it (or the frame word, for a
part's first vertex) says whether it comes from the halfword stream:

    byte   (dict << 1 | next): EXE delta table entry + the anim's base vector
    short  (next << 14 | v), v = x[7:13] y[2:8] z[0:3], + base vector
    long   two halfwords, 1 << 15 | next << 14 | ...: absolute x/y/z (11/11/10)
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo.binio import expect, expect_zero, pack_words, u16, u32

# Face flag bits (word 0 bits 0..3).
FACE_BIT0 = 0x1  # tri/quad: passed to the backface test
FACE_TEXTURED = 0x2
FACE_SPRITE = 0x4  # quads only: a camera-facing textured sprite
# tris only, on the secondary draw list (``render_list`` 0x80 on) with a tint mode:
# drawn in the level's sheen map by its vertices' normals, reddened by the glow; without
# a tint mode, and untextured: flat, in the actor's tint, lit by its facing
FACE_SHEEN = 0x4
FACE_HIDDEN = 0x8  # skipped by the draw loop

Rgba = tuple[int, int, int, int]  # r, g, b, top byte (unread by the renderers)


@dataclass
class FaceTexture:
    """The three texture words: clut << 16 | uv0, tpage << 16 | uv1, uv3 << 16 | uv2."""

    clut: int
    tpage: int
    uvs: tuple[tuple[int, int], ...]  # (u, v) per corner, 4 (a triangle's 4th unread)

    @classmethod
    def unpack(cls, w0: int, w1: int, w2: int) -> FaceTexture:
        def uv(h: int) -> tuple[int, int]:
            return h & 0xFF, (h >> 8) & 0xFF

        return cls(w0 >> 16, w1 >> 16, (uv(w0), uv(w1), uv(w2), uv(w2 >> 16)))

    def pack(self) -> list[int]:
        expect(len(self.uvs) == 4, "face texture needs four UVs")
        h = [u | v << 8 for u, v in self.uvs]
        return [self.clut << 16 | h[0], self.tpage << 16 | h[1], h[3] << 16 | h[2]]


Vec3 = tuple[int, int, int]


def _sext(v: int, bits: int) -> int:
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def _field(v: int, lo: int, bits: int) -> int:
    return (v >> lo) & ((1 << bits) - 1)


# ---- colours --------------------------------------------------------------


def decode_colors(data: bytes, o: int, n: int) -> list[Rgba]:
    return [(data[q], data[q + 1], data[q + 2], data[q + 3]) for q in range(o, o + 4 * n, 4)]


def encode_colors(colors: list[Rgba]) -> bytes:
    return b"".join(bytes(c) for c in colors)


# ---- faces ----------------------------------------------------------------


@dataclass
class Face:
    verts: tuple[int, ...]  # 3 (tri), 4 (quad) or 1 (sprite) vertex indices
    colors: tuple[int, ...]  # one colour index per vertex
    flags: int = 0  # FACE_* bits
    depth_bias: int = 0  # signed, added to the OT depth
    translucent: bool = False
    texture: FaceTexture | None = None
    size: tuple[int, int] = (0, 0)  # sprite width, height
    aux: int = 0  # bits no reader decodes (quad word 2 / sprite word 0 leftovers)

    @property
    def kind(self) -> str:
        if self.flags & FACE_SPRITE and len(self.verts) == 1:
            return "sprite"
        return "quad" if len(self.verts) == 4 else "tri"


QUAD_W2_MASK = 0x1FF << 11 | 0x1FF << 2
SPRITE_W0_MASK = 1 << 31 | 0x1FF << 22 | 0xF


def _face_w1(depth: int, c: tuple[int, ...], translucent: bool) -> int:
    return (
        (depth & 0xF) << 28
        | (c[0] & 0x1FF) << 19
        | (c[1] & 0x1FF) << 10
        | (c[2] & 0x1FF) << 1
        | int(translucent)
    )


def decode_face(data: bytes, o: int) -> tuple[Face, int]:
    w0, w1 = u32(data, o), u32(data, o + 4)
    flags = w0 & 0xF
    depth = _sext(w1 >> 28, 4)
    translucent = bool(w1 & 1)
    c3 = (_field(w1, 19, 9), _field(w1, 10, 9), _field(w1, 1, 9))
    v3 = (_field(w0, 22, 9), _field(w0, 13, 9), _field(w0, 4, 9))
    if w0 >> 31 and flags & FACE_SPRITE:
        tex = FaceTexture.unpack(u32(data, o + 8), u32(data, o + 12), u32(data, o + 16))
        face = Face(
            (v3[0],),
            (c3[0],),
            flags,
            depth,
            translucent,
            tex,
            (c3[1], c3[2]),
            w0 & ~SPRITE_W0_MASK,
        )
        return face, o + 20
    if w0 >> 31:
        w2 = u32(data, o + 8)
        verts = (*v3, _field(w2, 2, 9))
        colors = (*c3, _field(w2, 11, 9))
        aux = w2 & ~QUAD_W2_MASK
        n = 12
    else:
        verts, colors, aux, n = v3, c3, 0, 8
    tex = None
    if flags & FACE_TEXTURED:
        tex = FaceTexture.unpack(u32(data, o + n), u32(data, o + n + 4), u32(data, o + n + 8))
        n += 12
    return Face(verts, colors, flags, depth, translucent, tex, (0, 0), aux), o + n


def encode_face(f: Face) -> bytes:
    def w0(v: tuple[int, ...], quad: bool) -> int:
        return int(quad) << 31 | v[0] << 22 | v[1] << 13 | v[2] << 4 | f.flags

    expect(all(0 <= v < 0x200 for v in (*f.verts, *f.colors)), "face index out of range")
    expect(0 <= f.flags < 0x10, "face flags out of range")
    if f.kind == "sprite":
        expect(f.texture is not None, "sprite face needs a texture")
        sw, sh = f.size
        out = [
            1 << 31 | f.verts[0] << 22 | f.flags | f.aux,
            _face_w1(f.depth_bias, (f.colors[0], sw, sh), f.translucent),
            *(f.texture.pack() if f.texture else ()),
        ]
        return pack_u32(out)
    expect(len(f.verts) in (3, 4) and len(f.colors) == len(f.verts), "face arity")
    expect(bool(f.flags & FACE_TEXTURED) == (f.texture is not None), "texture vs FACE_TEXTURED")
    quad = len(f.verts) == 4
    expect(not (quad and f.flags & FACE_SPRITE), "a quad with FACE_SPRITE decodes as a sprite")
    out = [w0(f.verts, quad), _face_w1(f.depth_bias, f.colors[:3], f.translucent)]
    if quad:
        out.append(f.colors[3] << 11 | f.verts[3] << 2 | f.aux)
    if f.texture is not None:
        out += f.texture.pack()
    return pack_u32(out)


def pack_u32(values: list[int]) -> bytes:
    return struct.pack(f"<{len(values)}I", *values)


def decode_faces(data: bytes, o: int) -> tuple[list[Face], int]:
    """A size-prefixed face list at ``o``; returns the faces and the end offset."""
    end = o + 4 + u32(data, o)
    expect(end <= len(data), "face list runs past the model")
    p, faces = o + 4, []
    while p < end:
        f, p = decode_face(data, p)
        faces.append(f)
    expect(p == end, "face list: last record overruns the size word")
    return faces, end


def encode_faces(faces: list[Face]) -> bytes:
    body = b"".join(encode_face(f) for f in faces)
    return pack_words([len(body)]) + body


# ---- actor vertex streams -------------------------------------------------


@dataclass
class FullVertex:
    x: int
    y: int
    z: int


@dataclass
class DeltaVertex:
    dx: int
    dy: int
    dz: int


ActorVertex = FullVertex | DeltaVertex


def _full_word(v: FullVertex) -> int:
    w = (v.x & 0x7FF) << 21 | (v.y & 0x7FF) << 11 | (v.z & 0x7FF) << 1
    got = (_sext(w >> 21, 11), _sext(w >> 11, 11), _sext(w >> 1, 11))
    expect(got == (v.x, v.y, v.z), f"vertex {v} does not fit (x/y and y/z share a bit)")
    return w


def _delta_half(v: DeltaVertex) -> int:
    expect(all(-16 <= d < 16 for d in (v.dx, v.dy, v.dz)), f"delta {v} out of range")
    return (v.dx & 0x1F) << 11 | (v.dy & 0x1F) << 6 | (v.dz & 0x1F) << 1


def decode_actor_verts(data: bytes, o: int, n: int, n_full: int) -> tuple[list[ActorVertex], int]:
    verts: list[ActorVertex] = []
    w, h = o, o + 4 * n_full
    delta = False
    for _ in range(n):
        if delta:
            x = u16(data, h)
            h += 2
            verts.append(DeltaVertex(_sext(x >> 11, 5), _sext(x >> 6, 5), _sext(x >> 1, 5)))
        else:
            x = u32(data, w)
            w += 4
            verts.append(FullVertex(_sext(x >> 21, 11), _sext(x >> 11, 11), _sext(x >> 1, 11)))
        delta = bool(x & 1)
    expect(w == o + 4 * n_full, "vertex stream: full-word count disagrees with the frame")
    end = (h + 3) & ~3
    expect_zero(data[h:end], "vertex stream pad")
    return verts, end


def encode_actor_verts(verts: list[ActorVertex]) -> tuple[bytes, int]:
    """The stream and its full-word count."""
    expect(not verts or isinstance(verts[0], FullVertex), "first vertex must be a full word")
    full, half = [], []
    for k, v in enumerate(verts):
        nxt = int(k + 1 < len(verts) and isinstance(verts[k + 1], DeltaVertex))
        if isinstance(v, FullVertex):
            full.append(_full_word(v) | nxt)
        else:
            half.append(_delta_half(v) | nxt)
    out = pack_u32(full) + struct.pack(f"<{len(half)}H", *half)
    return out + bytes(-len(out) % 4), len(full)


# ---- per-frame face patches -----------------------------------------------


@dataclass
class FacePatch:
    """Overwrite ``len(words)`` words at byte ``offset`` of the near face list."""

    offset: int
    words: list[int]
    aux: int = 0  # header bits 16..23, unread


def decode_patches(data: bytes, o: int) -> tuple[list[FacePatch], int]:
    out = []
    while True:
        w = u32(data, o)
        n = (w >> 24) & 0x7F
        out.append(
            FacePatch(w & 0xFFFF, list(struct.unpack_from(f"<{n}I", data, o + 4)), (w >> 16) & 0xFF)
        )
        o += 4 + 4 * n
        if w >> 31:
            return out, o


def encode_patches(patches: list[FacePatch]) -> bytes:
    expect(bool(patches), "empty face patch list")
    out = []
    for k, p in enumerate(patches):
        expect(len(p.words) < 0x80 and 0 <= p.offset < 0x10000, "face patch too large")
        last = int(k == len(patches) - 1)
        out += [last << 31 | len(p.words) << 24 | p.aux << 16 | p.offset, *p.words]
    return pack_u32(out)


# ---- player frames ---------------------------------------------------------


@dataclass
class DictOp:
    index: int  # EXE delta table entry (0..127)


@dataclass
class ShortOp:
    x: int  # bits 7..13
    y: int  # bits 2..8
    z: int  # bits 0..3


@dataclass
class LongOp:
    x: int  # 11 bits
    y: int  # 11 bits
    z: int  # 10 bits


PlayerOp = DictOp | ShortOp | LongOp
PLAYER_PARTS = 3


def _short_half(op: ShortOp) -> int:
    h = (op.x & 0x7F) << 7 | (op.y & 0x7F) << 2 | (op.z & 0xF)
    got = (_sext(h >> 7, 7), _sext(h >> 2, 7), _sext(h, 4))
    expect(got == (op.x, op.y, op.z), f"{op} does not fit (fields share bits)")
    return h


def _long_halves(op: LongOp) -> tuple[int, int]:
    h1 = (op.x & 0x7FF) << 3 | (op.y & 0x7FF) >> 7
    h2 = (op.y & 0x7F) << 9 | (op.z & 0x3FF)
    got = _long_fields(h1, h2)
    expect(got == (op.x, op.y, op.z), f"{op} does not fit (fields share bits)")
    return h1, h2


def _long_fields(h1: int, h2: int) -> Vec3:
    return _sext(h1 >> 3, 11), _sext((h1 & 0xF) << 7 | h2 >> 9, 11), _sext(h2, 10)


@dataclass
class PlayerFrame:
    head: tuple[int, int]  # words 0 and 1 (not read by RasterizeSpyroModel)
    origins: tuple[int, int]  # words 4 and 5: packed part origin vectors
    parts: list[list[PlayerOp]] = field(default_factory=list)

    def start_flags(self) -> int:
        """Bits 21..23 of the frame word: part p starts in the halfword stream."""
        return sum(
            1 << p for p, ops in enumerate(self.parts) if ops and not isinstance(ops[0], DictOp)
        )


def decode_player_frame(
    data: bytes, o: int, flags: int, counts: list[int]
) -> tuple[PlayerFrame, int]:
    w = struct.unpack_from("<6I", data, o)
    boffs = (w[2] >> 20, (w[2] >> 10) & 0x3FF, w[2] & 0x3FF)
    hoffs = (0, w[3] >> 16, w[3] & 0xFFFF)
    base = o + 0x18
    parts = []
    hp, bp = 0, boffs[0]
    for p in range(PLAYER_PARTS):
        expect(hoffs[p] == hp, "Player frame: halfword streams not back to back")
        expect(boffs[p] == bp, "Player frame: byte streams not back to back")
        h, b = base + hp, base + bp
        ops: list[PlayerOp] = []
        half = bool(flags >> p & 1)
        for _ in range(counts[p]):
            if half:
                x = u16(data, h)
                h += 2
                if x & 0x8000:
                    ops.append(LongOp(*_long_fields(x & 0x7FFF, u16(data, h))))
                    h += 2
                else:
                    ops.append(ShortOp(_sext(x >> 7, 7), _sext(x >> 2, 7), _sext(x, 4)))
                half = bool(x & 0x4000)
            else:
                x = data[b]
                b += 1
                ops.append(DictOp(x >> 1))
                half = bool(x & 1)
        parts.append(ops)
        hp, bp = h - base, b - base
    expect(boffs[0] == hp, "Player frame: byte streams do not follow the halfwords")
    end = base + ((bp + 3) & ~3)
    expect_zero(data[base + bp : end], "Player frame pad")
    return PlayerFrame((w[0], w[1]), (w[4], w[5]), parts), end


def encode_player_frame(fr: PlayerFrame) -> bytes:
    expect(len(fr.parts) == PLAYER_PARTS, "Player frame needs three parts")
    halves: list[list[int]] = []
    bytes_: list[bytearray] = []
    for ops in fr.parts:
        hs: list[int] = []
        bs = bytearray()
        for k, op in enumerate(ops):
            nxt = int(k + 1 < len(ops) and not isinstance(ops[k + 1], DictOp))
            if isinstance(op, DictOp):
                expect(0 <= op.index < 0x80, "Player dict index out of range")
                bs.append(op.index << 1 | nxt)
            elif isinstance(op, ShortOp):
                hs.append(nxt << 14 | _short_half(op))
            else:
                h1, h2 = _long_halves(op)
                hs += [0x8000 | nxt << 14 | h1, h2]
        halves.append(hs)
        bytes_.append(bs)
    h_off = [0, 2 * len(halves[0]), 2 * (len(halves[0]) + len(halves[1]))]
    b0 = 2 * sum(len(h) for h in halves)
    b_off = [b0, b0 + len(bytes_[0]), b0 + len(bytes_[0]) + len(bytes_[1])]
    expect(all(b < 0x400 for b in b_off) and b_off[0] < 0x1000, "Player frame too large")
    hdr = [
        fr.head[0],
        fr.head[1],
        b_off[0] << 20 | b_off[1] << 10 | b_off[2],
        h_off[1] << 16 | h_off[2],
        fr.origins[0],
        fr.origins[1],
    ]
    body = b"".join(struct.pack(f"<{len(h)}H", *h) for h in halves) + b"".join(bytes_)
    body += bytes(-len(body) % 4)
    return pack_u32(hdr) + body


# ---- collision shapes -----------------------------------------------------

SHAPE_SPHERE = 0  # around the actor's position
SHAPE_OFFSET_SPHERE = 1  # centre raised along z
SHAPE_CAPSULE = 2  # z range + radius
SHAPE_VERTEX_SPHERE = 3  # around one vertex of the current frame
SHAPE_WORDS = {SHAPE_SPHERE: 0, SHAPE_OFFSET_SPHERE: 1, SHAPE_CAPSULE: 3, SHAPE_VERTEX_SPHERE: 1}

SHAPE_LAST = 0x1  # header bit: the list ends here
SHAPE_PASS_THROUGH = 0x2  # reports the touch but never stops a mover
SHAPE_NO_HIT_BITS = 0x4  # touching it does not raise the attacker's hit bits


@dataclass
class CollisionShape:
    kind: int  # SHAPE_*
    radius: int
    flags: int = 0  # SHAPE_PASS_THROUGH | SHAPE_NO_HIT_BITS (+ 0xF8 unread)
    params: list[int] = field(default_factory=list)  # kind-specific words
    events: int = 0  # bits OR'd into the toucher's trigger-event word


@dataclass
class CollisionModel:
    """Header ``radius:u16, n:u16``. With n = 0, a shape list (actor contact,
    ``DispatchActorContactAtSphere``); otherwise a triangle mesh over the
    current frame's first n + 1 full-word vertices (``CastRayWorldAndActors``):
    words ``a << 24 | b << 16 | c << 8 | 0xFF``, ended by -1."""

    radius: int  # bounding radius
    shapes: list[CollisionShape] = field(default_factory=list)
    mesh_verts: int = 0  # n (triangle mesh: vertices - 1)
    tris: list[tuple[int, int, int]] = field(default_factory=list)


def decode_collision(data: bytes, o: int) -> tuple[CollisionModel, int]:
    radius, n = struct.unpack_from("<HH", data, o)
    p, shapes = o + 4, []
    if n:
        tris = []
        while (w := u32(data, p)) != 0xFFFFFFFF:
            expect(w & 0xFF == 0xFF and w >> 31 == 0, f"collision triangle word {w:#x}")
            tris.append((w >> 24, (w >> 16) & 0xFF, (w >> 8) & 0xFF))
            p += 4
        return CollisionModel(radius, [], n, tris), p + 4
    while True:
        w = u32(data, p)
        kind = (w >> 8) & 0xFF
        expect(kind in SHAPE_WORDS, f"collision shape kind {kind}")
        n = SHAPE_WORDS[kind]
        params = list(struct.unpack_from(f"<{n}I", data, p + 4))
        shapes.append(CollisionShape(kind, w >> 16, w & 0xFE, params, u32(data, p + 4 + 4 * n)))
        p += 8 + 4 * n
        if w & SHAPE_LAST:
            return CollisionModel(radius, shapes), p


def encode_collision(c: CollisionModel) -> bytes:
    out = struct.pack("<HH", c.radius, c.mesh_verts)
    if c.mesh_verts:
        expect(not c.shapes and all(max(t) < 0x80 for t in c.tris), "bad collision mesh")
        return out + pack_u32(
            [a << 24 | b << 16 | e << 8 | 0xFF for a, b, e in c.tris] + [0xFFFFFFFF]
        )
    expect(bool(c.shapes), "collision model without shapes")
    for k, s in enumerate(c.shapes):
        expect(len(s.params) == SHAPE_WORDS.get(s.kind, -1), f"shape kind {s.kind} params")
        last = int(k == len(c.shapes) - 1)
        out += pack_u32([s.radius << 16 | s.kind << 8 | s.flags | last, *s.params, s.events])
    return out
