"""Actor models (``Model`` / ``AnimationHeader``, model.h) and the player's animation stream.

A model blob is relocated in place by ``RelocateActorMeshHeader``; every
pointer in it is stored as an offset:

    0x00  animation count (< 0: a simple model, see below)
    0x04  16 sound ids (Model.m_Sounds)
    0x14  8 collision models: offset from the model, 0 = none; bit 31 makes the
          relocated pointer negative, which marks the actor hittable
    0x34  m_Data: offset of the mesh data
    0x38  per animation: AnimationHeader offset, -1 = none

An ``AnimationHeader`` (0x24 bytes + frame records) points at a face list,
a colour list and an optional far (``Lp``) face/colour pair, all relative to
m_Data. Actor animations have two words per frame:

    w0  sound << 24 | aux << 21 | vertex stream offset (from m_Data)
    w1  full-word count << 24 | collision << 21 | shadow << 16 | face patch link

(the patch link is a word offset from m_Data, 0 = none; the byte
``BuildActorDrawList`` reads as the shadow size is all of bits 16..23).
The player's own animations (``m_IsSpyroAnimation``) have one word per frame:
``sound << 24 | part start flags << 21 | frame offset``, and
m_AnimationVertices points at one base vector per vertex (bytes 8..10 of the
header are the cumulative vertex counts of the player's three body parts).

Everything after the header is a run of blocks (headers, face lists, colour
lists, vertex streams, ...) that the pointers reference, back to back with no
gaps. ``Model.blocks`` keeps them in file order; references are block indexes.
Blocks may be shared (several animations using one face list).

A **simple model** (negative count, drawn by ``RasterizeSpritePrimQueue``):
byte 0 vertex count, byte 1 face count, byte 2 shadow size, byte 3 0xFF;
then offsets of the vertices, colours and faces. Per-vertex normals (3 signed
bytes each) sit between the header and the vertices when present.

**The player's animation stream** (the level's data-ext model 0, installed into
the player's resident model by ``InstallSpyroAnimStream``): records of (animation
index, byte size, AnimationHeader, base vectors, frames), ended by -1. Its
face/colour offsets point into the player's resident model in ``pete``.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field, replace
from typing import Any

from indigo import mesh
from indigo.binio import FormatError, Spans, expect, i32, u32
from indigo.mesh import Rgba, Vec3

ANIMS_MAX = 0x80
COLLISION_SLOTS = 8
HEADER_BYTES = 0x38
ANIM_HEADER_BYTES = 0x24
COLLISION_TAG = 0x80000000
SIMPLE_HEADER_BYTES = 0x10


@dataclass
class AnimFields:
    """The AnimationHeader scalars (bytes 2..0xF)."""

    num_colors: int
    is_player: int = 0
    scale: int = 0
    short_shift: int = 0  # halfword deltas are scaled by 2 << short_shift
    radius: int = 0
    verts_near: int = 0  # player: end of body part 0
    verts_far: int = 0  # vertices the far mesh uses; the player: end of part 1
    pad2: int = 0  # player: end of part 2 (the vertex count)
    depth_scale: int = 0
    progress_per_tick: int = 0
    pad3: int = 0
    pad4: int = 0

    def pack(self, n_frames: int) -> bytes:
        return struct.pack(
            "<hH10BH",
            n_frames,
            self.num_colors,
            self.is_player,
            self.scale,
            self.short_shift,
            self.radius,
            self.verts_near,
            self.verts_far,
            self.pad2,
            self.depth_scale,
            self.progress_per_tick,
            self.pad3,
            self.pad4,
        )

    @classmethod
    def unpack(cls, data: bytes, o: int) -> tuple[int, AnimFields]:
        n, *rest = struct.unpack_from("<hH10BH", data, o)
        return n, cls(*rest)

    def player_counts(self) -> list[int]:
        ends = [self.verts_near, self.verts_far, self.pad2]
        return [ends[0], ends[1] - ends[0], ends[2] - ends[1]]


@dataclass
class ActorFrame:
    verts: int  # ActorVerts block
    patches: int | None = None  # FacePatches block
    sound: int = -1  # signed Model.m_Sounds index, < 0 none
    shadow: int = 0
    collision: int = 0  # word 1 bits 21..23 (the originals' 3..7; not the collision slot)
    # word 0 bits 21..23: the frame's Model.m_CollisionModels index, which
    # RefreshActorDerivedState loads into Actor.collision
    aux: int = 0


@dataclass
class PlayerFrameRef:
    frame: int  # PlayerFrame block (Model) or index into frame_data (stream)
    sound: int = 0xFF  # sfx id, 0xFF none


@dataclass
class ActorAnim:
    fields: AnimFields
    faces: int  # FaceList block
    colors: int  # ColorList block
    far_faces: int | None = None
    far_colors: int | None = None
    frames: list[ActorFrame] = field(default_factory=list)


@dataclass
class PlayerAnim:
    fields: AnimFields
    faces: int
    colors: int
    base: int  # BaseVectors block
    frames: list[PlayerFrameRef] = field(default_factory=list)


@dataclass
class FaceList:
    faces: list[mesh.Face]


@dataclass
class ColorList:
    colors: list[Rgba]


@dataclass
class ActorVerts:
    verts: list[mesh.ActorVertex]


@dataclass
class FacePatches:
    patches: list[mesh.FacePatch]


@dataclass
class BaseVectors:
    """Player: one packed base vector (x/y/z 11/11/10) per vertex."""

    vectors: list[Vec3]


Block = (
    ActorAnim
    | PlayerAnim
    | FaceList
    | ColorList
    | ActorVerts
    | FacePatches
    | BaseVectors
    | mesh.PlayerFrame
    | mesh.CollisionModel
)


@dataclass
class CollisionRef:
    block: int  # CollisionModel block
    hittable: bool = True  # stored with bit 31 (Actor.collision < 0)


@dataclass
class Model:
    sounds: bytes  # 16 sound ids
    collision: list[CollisionRef | None]  # 8 slots
    anims: list[int | None]  # per animation: ActorAnim / PlayerAnim block
    data: int  # the block m_Data points at
    blocks: list[Block] = field(default_factory=list)


@dataclass
class SimpleFace:
    verts: tuple[int, int, int, int]  # a triangle repeats its last vertex
    flags: int = 0  # word 0 bits 0..1 (bit 0: flat-lit, word 1 is a normal)
    colors: tuple[int, int, int, int] = (0, 0, 0, 0)
    depth_bias: int = 0  # word 1 bits 0..1
    normal: Vec3 = (0, 0, 0)  # flat-lit faces: signed bytes 3..1 of word 1
    aux: int = 0  # leftover bits (word 0 bits 30..31 | word 1 leftovers << 2)


@dataclass
class SimpleModel:
    shadow: int
    verts: list[Vec3]  # signed bytes
    colors: list[Rgba]
    faces: list[SimpleFace]
    normals: list[Vec3] | None = None


AnyModel = Model | SimpleModel


@dataclass
class StreamedPlayerAnim:
    index: int  # the player's m_Animations slot
    fields: AnimFields
    faces: int  # offset into the player's resident model's mesh data
    colors: int
    base: list[Vec3]
    frames: list[PlayerFrameRef]
    frame_data: list[mesh.PlayerFrame]  # file order
    lp: tuple[int, int] = (0, 0)  # m_LpFaces / m_LpColors (0 on disc)


@dataclass
class PlayerAnimStream:
    anims: list[StreamedPlayerAnim] = field(default_factory=list)


# ---- packed vectors ---------------------------------------------------------


def _base_vec(w: int) -> Vec3:
    return mesh._sext(w >> 21, 11), mesh._sext(w >> 10, 11), mesh._sext(w, 10)


def _pack_base_vec(v: Vec3) -> int:
    x, y, z = v
    expect(-1024 <= x < 1024 and -1024 <= y < 1024 and -512 <= z < 512, f"vector {v} out of range")
    return (x & 0x7FF) << 21 | (y & 0x7FF) << 10 | (z & 0x3FF)


# ---- simple models ----------------------------------------------------------


def _sb(b: int) -> int:
    return b - 256 if b >= 128 else b


def _vec3_bytes(data: bytes, o: int, n: int) -> list[Vec3]:
    return [
        (_sb(data[o + 3 * k]), _sb(data[o + 3 * k + 1]), _sb(data[o + 3 * k + 2])) for k in range(n)
    ]


def _pack_vec3_bytes(vs: list[Vec3]) -> bytes:
    out = bytearray()
    for v in vs:
        expect(all(-128 <= c < 128 for c in v), f"{v} does not fit signed bytes")
        out += bytes(c & 0xFF for c in v)
    return bytes(out) + bytes(-len(out) % 4)


def _idx4(w: int) -> tuple[int, int, int, int]:
    return (w >> 23) & 0x7F, (w >> 16) & 0x7F, (w >> 9) & 0x7F, (w >> 2) & 0x7F


def _pack_idx4(idx: tuple[int, ...]) -> int:
    expect(all(0 <= i < 0x80 for i in idx), "simple face index out of range")
    return idx[0] << 23 | idx[1] << 16 | idx[2] << 9 | idx[3] << 2


def _decode_simple_face(w0: int, w1: int) -> SimpleFace:
    flags = w0 & 3
    aux = w0 >> 30
    if flags & 1:
        normal = (_sb(w1 >> 24), _sb((w1 >> 16) & 0xFF), _sb((w1 >> 8) & 0xFF))
        return SimpleFace(_idx4(w0), flags, normal=normal, aux=aux | (w1 & 0xFF) << 2)
    return SimpleFace(_idx4(w0), flags, _idx4(w1), w1 & 3, aux=aux | (w1 >> 30) << 2)


def _encode_simple_face(f: SimpleFace) -> tuple[int, int]:
    w0 = _pack_idx4(f.verts) | f.flags | (f.aux & 3) << 30
    if f.flags & 1:
        expect(all(-128 <= c < 128 for c in f.normal), "face normal out of range")
        n = f.normal
        w1 = (n[0] & 0xFF) << 24 | (n[1] & 0xFF) << 16 | (n[2] & 0xFF) << 8 | f.aux >> 2
    else:
        w1 = _pack_idx4(f.colors) | f.depth_bias | (f.aux >> 2) << 30
    return w0, w1


def decode_simple(data: bytes) -> SimpleModel:
    n_verts, n_faces, shadow, tag = data[0], data[1], data[2], data[3]
    expect(tag == 0xFF, "simple model: byte 3 is not 0xFF")
    vo, co, fo = struct.unpack_from("<3I", data, 4)
    normals = None
    if vo != SIMPLE_HEADER_BYTES:
        expect(vo == SIMPLE_HEADER_BYTES + ((3 * n_verts + 3) & ~3), "simple model: normals size")
        normals = _vec3_bytes(data, SIMPLE_HEADER_BYTES, n_verts)
    expect(co == vo + ((3 * n_verts + 3) & ~3), "simple model: colours do not follow the vertices")
    expect(fo >= co and (fo - co) % 4 == 0, "simple model: colour list size")
    expect(fo + 8 * n_faces == len(data), "simple model: faces do not end the model")
    faces = [
        _decode_simple_face(*struct.unpack_from("<2I", data, fo + 8 * k)) for k in range(n_faces)
    ]
    model = SimpleModel(
        shadow,
        _vec3_bytes(data, vo, n_verts),
        mesh.decode_colors(data, co, (fo - co) // 4),
        faces,
        normals,
    )
    expect(encode_simple(model) == data, "simple model: padding is not zero")
    return model


def encode_simple(m: SimpleModel) -> bytes:
    n = len(m.verts)
    expect(n < 0x80 and len(m.faces) < 0x100, "simple model too large")
    normals = b""
    if m.normals is not None:
        expect(len(m.normals) == n, "simple model: one normal per vertex")
        normals = _pack_vec3_bytes(m.normals)
    verts = _pack_vec3_bytes(m.verts)
    colors = mesh.encode_colors(m.colors)
    vo = SIMPLE_HEADER_BYTES + len(normals)
    co = vo + len(verts)
    fo = co + len(colors)
    hdr = bytes([n, len(m.faces), m.shadow, 0xFF]) + struct.pack("<3I", vo, co, fo)
    faces = b"".join(struct.pack("<2I", *_encode_simple_face(f)) for f in m.faces)
    return hdr + normals + verts + colors + faces


# ---- full models ------------------------------------------------------------


class _Reader:
    """Collects blocks by offset, then checks they tile the model."""

    def __init__(self, data: bytes, spans: Spans) -> None:
        self.data = data
        self.spans = spans
        self.at: dict[int, tuple[Block, int]] = {}  # offset -> (block, end)

    def add(self, off: int, kind: type, parse) -> int:  # noqa: ANN001
        if off in self.at:
            expect(isinstance(self.at[off][0], kind), f"block at {off:#x} used as two kinds")
            return off
        expect(0 < off < len(self.data), f"{kind.__name__} offset {off:#x} outside the model")
        block, end = parse(off)
        self.at[off] = (block, end)
        self.spans.add(f"{kind.__name__}@{off:#x}", off, end)
        return off

    def index(self) -> tuple[list[int], dict[int, int]]:
        offs = sorted(self.at)
        return offs, {o: k for k, o in enumerate(offs)}


def _actor_anim(r: _Reader, a: int, data_off: int) -> tuple[ActorAnim, int]:
    d = r.data
    n, f = AnimFields.unpack(d, a)
    av, fa, co, lf, lc = struct.unpack_from("<5i", d, a + 0x10)
    expect(av == 0, "actor animation: m_AnimationVertices is not 0")
    expect(n >= 0, "negative frame count")
    n_verts = max(f.verts_near, f.verts_far)
    refs: dict[str, int] = {
        "faces": r.add(data_off + fa, FaceList, lambda o: _faces(d, o)),
        "colors": r.add(data_off + co, ColorList, lambda o: _colors(d, o, f.num_colors)),
    }
    if lf:
        refs["far_faces"] = r.add(data_off + lf, FaceList, lambda o: _faces(d, o))
        refs["far_colors"] = r.add(data_off + lc, ColorList, lambda o: _colors(d, o, f.num_colors))
    else:
        expect(lc == 0, "far colours without far faces")
    frames = []
    for k in range(n):
        w0, w1 = struct.unpack_from("<2I", d, a + ANIM_HEADER_BYTES + 8 * k)
        n_full = w1 >> 24
        vo = r.add(
            data_off + (w0 & 0x1FFFFF),
            ActorVerts,
            lambda o, nf=n_full: _verts(d, o, n_verts, nf),
        )
        po = None
        if w1 & 0xFFFF:
            po = r.add(data_off + 4 * (w1 & 0xFFFF), FacePatches, lambda o: _patches(d, o))
        frames.append(
            ActorFrame(
                vo, po, mesh._sext(w0 >> 24, 8), (w1 >> 16) & 0x1F, (w1 >> 21) & 7, (w0 >> 21) & 7
            )
        )
    anim = ActorAnim(
        f, refs["faces"], refs["colors"], refs.get("far_faces"), refs.get("far_colors"), frames
    )
    return anim, a + ANIM_HEADER_BYTES + 8 * n


def _player_anim(r: _Reader, a: int, data_off: int) -> tuple[PlayerAnim, int]:
    d = r.data
    n, f = AnimFields.unpack(d, a)
    av, fa, co, lf, lc = struct.unpack_from("<5i", d, a + 0x10)
    expect(lf == 0 and lc == 0, "Player animation with far faces")
    counts = f.player_counts()
    faces = r.add(data_off + fa, FaceList, lambda o: _faces(d, o))
    colors = r.add(data_off + co, ColorList, lambda o: _colors(d, o, f.num_colors))
    base = r.add(data_off + av, BaseVectors, lambda o: _base(d, o, f.pad2))
    frames = []
    for k in range(n):
        w = u32(d, a + ANIM_HEADER_BYTES + 4 * k)
        fo = r.add(
            data_off + (w & 0x1FFFFF),
            mesh.PlayerFrame,
            lambda o, w=w: mesh.decode_player_frame(d, o, (w >> 21) & 7, counts),
        )
        frames.append(PlayerFrameRef(fo, w >> 24))
        got = r.at[fo][0]
        assert isinstance(got, mesh.PlayerFrame)
        expect(got.start_flags() == (w >> 21) & 7, "Player frame word: start flags disagree")
    return PlayerAnim(f, faces, colors, base, frames), a + ANIM_HEADER_BYTES + 4 * n


def _faces(d: bytes, o: int) -> tuple[FaceList, int]:
    faces, end = mesh.decode_faces(d, o)
    return FaceList(faces), end


def _colors(d: bytes, o: int, n: int) -> tuple[ColorList, int]:
    expect(o + 4 * n <= len(d), "colour list runs past the model")
    return ColorList(mesh.decode_colors(d, o, n)), o + 4 * n


def _verts(d: bytes, o: int, n: int, n_full: int) -> tuple[ActorVerts, int]:
    verts, end = mesh.decode_actor_verts(d, o, n, n_full)
    return ActorVerts(verts), end


def _patches(d: bytes, o: int) -> tuple[FacePatches, int]:
    patches, end = mesh.decode_patches(d, o)
    return FacePatches(patches), end


def _base(d: bytes, o: int, n: int) -> tuple[BaseVectors, int]:
    return BaseVectors([_base_vec(u32(d, o + 4 * k)) for k in range(n)]), o + 4 * n


def _tail_blocks(d: bytes, p: int, spans: Spans) -> list[Block]:
    """Unreferenced data after the last block: a face + colour list (the player's model)."""
    rest = d[p:]
    if not rest:
        return []
    try:
        faces, end = mesh.decode_faces(d, p)
        if (len(d) - end) % 4 == 0:
            spans.add("tail faces", p, end)
            spans.add("tail colours", end, len(d))
            return [FaceList(faces), ColorList(mesh.decode_colors(d, end, (len(d) - end) // 4))]
    except FormatError, struct.error:
        pass
    raise FormatError(f"{len(rest)} unreferenced bytes at the end of the model")


def decode_model(data: bytes, spans: Spans | None = None) -> AnyModel:
    spans = spans or Spans()
    if i32(data, 0) < 0:
        spans.add("simple model", 0, len(data))
        return decode_simple(data)
    n = i32(data, 0)
    expect(n < ANIMS_MAX, f"model: {n} animations")
    hdr_end = HEADER_BYTES + 4 * n
    spans.add("model header", 0, hdr_end)
    r = _Reader(data, spans)
    data_off = i32(data, 0x34)
    coll: list[CollisionRef | None] = []
    for k in range(COLLISION_SLOTS):
        c = u32(data, 0x14 + 4 * k)
        if c == 0:
            coll.append(None)
            continue
        o = r.add(c & ~COLLISION_TAG, mesh.CollisionModel, lambda o: mesh.decode_collision(data, o))
        coll.append(CollisionRef(o, bool(c & COLLISION_TAG)))
    anims: list[int | None] = []
    for k in range(n):
        a = i32(data, HEADER_BYTES + 4 * k)
        if a == -1:
            anims.append(None)
            continue
        expect(a + 4 < len(data), "animation header offset outside the model")
        if data[a + 4]:
            anims.append(r.add(a, PlayerAnim, lambda o: _player_anim(r, o, data_off)))
        else:
            anims.append(r.add(a, ActorAnim, lambda o: _actor_anim(r, o, data_off)))
    offs, index = r.index()
    p = hdr_end
    for o in offs:
        expect(o == p, f"model: {'gap' if o > p else 'overlap'} before the block at {o:#x}")
        p = r.at[o][1]
    blocks: list[Block] = [r.at[o][0] for o in offs]
    expect(data_off in index, "m_Data does not point at a block")
    tail = _tail_blocks(data, p, spans)

    def remap(o: int | None) -> int | None:
        return None if o is None else index[o]

    for b in blocks:
        if isinstance(b, ActorAnim):
            b.faces, b.colors = index[b.faces], index[b.colors]
            b.far_faces, b.far_colors = remap(b.far_faces), remap(b.far_colors)
            for fr in b.frames:
                fr.verts, fr.patches = index[fr.verts], remap(fr.patches)
        elif isinstance(b, PlayerAnim):
            b.faces, b.colors, b.base = index[b.faces], index[b.colors], index[b.base]
            for sf in b.frames:
                sf.frame = index[sf.frame]
    for c in coll:
        if c is not None:
            c.block = index[c.block]
    model = Model(data[4:0x14], coll, [remap(a) for a in anims], index[data_off], blocks + tail)
    return model


def _anim_bytes(b: ActorAnim | PlayerAnim) -> int:
    per = 8 if isinstance(b, ActorAnim) else 4
    return ANIM_HEADER_BYTES + per * len(b.frames)


def _layout(m: Model) -> tuple[list[bytes | None], dict[int, int], list[int]]:
    """Each block's bytes (None for animation headers), full-word counts, file offsets."""
    expect(len(m.sounds) == 16 and len(m.collision) == COLLISION_SLOTS, "model header shape")
    body: list[bytes | None] = []
    n_full: dict[int, int] = {}
    for k, b in enumerate(m.blocks):
        if isinstance(b, ActorAnim | PlayerAnim):
            body.append(None)
        elif isinstance(b, FaceList):
            body.append(mesh.encode_faces(b.faces))
        elif isinstance(b, ColorList):
            body.append(mesh.encode_colors(b.colors))
        elif isinstance(b, ActorVerts):
            raw, n_full[k] = mesh.encode_actor_verts(b.verts)
            body.append(raw)
        elif isinstance(b, FacePatches):
            body.append(mesh.encode_patches(b.patches))
        elif isinstance(b, BaseVectors):
            body.append(struct.pack(f"<{len(b.vectors)}I", *map(_pack_base_vec, b.vectors)))
        elif isinstance(b, mesh.PlayerFrame):
            body.append(mesh.encode_player_frame(b))
        else:
            body.append(mesh.encode_collision(b))
    offs = []
    p = HEADER_BYTES + 4 * len(m.anims)
    for b, raw in zip(m.blocks, body, strict=True):
        offs.append(p)
        if isinstance(b, ActorAnim | PlayerAnim):
            p += _anim_bytes(b)
        elif raw is not None:
            p += len(raw)
    return body, n_full, offs


def first_frames(m: Model) -> Model:
    """``m`` with each actor animation cut to its first frame, dropping the
    blocks only its later frames used."""
    blocks: list[Block] = [
        replace(b, frames=b.frames[:1]) if isinstance(b, ActorAnim) else b for b in m.blocks
    ]
    used = {m.data} | {a for a in m.anims if a is not None}
    used |= {c.block for c in m.collision if c is not None}
    for b in blocks:
        expect(not isinstance(b, PlayerAnim), "a player animation keeps its frames")
        if isinstance(b, ActorAnim):
            used |= {b.faces, b.colors} | {k for k in (b.far_faces, b.far_colors) if k is not None}
            for fr in b.frames:
                used |= {fr.verts} | ({fr.patches} if fr.patches is not None else set())
    new = {old: k for k, old in enumerate(sorted(used))}

    def at(k: int | None) -> int | None:
        return None if k is None else new[k]

    def remapped(b: Block) -> Block:
        if not isinstance(b, ActorAnim):
            return b
        frames = [replace(fr, verts=new[fr.verts], patches=at(fr.patches)) for fr in b.frames]
        return replace(b, faces=new[b.faces], colors=new[b.colors], far_faces=at(b.far_faces),
                       far_colors=at(b.far_colors), frames=frames)  # fmt: skip

    return Model(
        m.sounds,
        [None if c is None else replace(c, block=new[c.block]) for c in m.collision],
        [at(a) for a in m.anims],
        new[m.data],
        [remapped(blocks[k]) for k in sorted(used)],
    )


def data_offsets(m: Model) -> list[int]:
    """Each block's offset from m_Data, as the model's pointers store it."""
    offs = _layout(m)[2]
    return [o - offs[m.data] for o in offs]


def encode_model(m: AnyModel) -> bytes:
    if isinstance(m, SimpleModel):
        return encode_simple(m)
    body, n_full, offs = _layout(m)
    data_off = offs[m.data]

    def rel(k: int) -> int:
        expect(offs[k] >= data_off, "block before m_Data")
        return offs[k] - data_off

    for k, b in enumerate(m.blocks):
        if isinstance(b, ActorAnim):
            expect((b.far_faces is None) == (b.far_colors is None), "far faces without colours")
            expect(b.far_faces is None or rel(b.far_faces) != 0, "far faces at m_Data read as none")
            hdr = b.fields.pack(len(b.frames)) + struct.pack(
                "<5i",
                0,
                rel(b.faces),
                rel(b.colors),
                0 if b.far_faces is None else rel(b.far_faces),
                0 if b.far_colors is None else rel(b.far_colors),
            )
            words = []
            for fr in b.frames:
                link = 0 if fr.patches is None else rel(fr.patches) // 4
                expect(link < 0x10000 and rel(fr.verts) < 0x200000, "animation data too large")
                words += [
                    (fr.sound & 0xFF) << 24 | fr.aux << 21 | rel(fr.verts),
                    n_full[fr.verts] << 24 | fr.collision << 21 | fr.shadow << 16 | link,
                ]
            body[k] = hdr + struct.pack(f"<{len(words)}I", *words)
        elif isinstance(b, PlayerAnim):
            hdr = b.fields.pack(len(b.frames)) + struct.pack(
                "<5i", rel(b.base), rel(b.faces), rel(b.colors), 0, 0
            )
            words = []
            for sf in b.frames:
                fr_block = m.blocks[sf.frame]
                assert isinstance(fr_block, mesh.PlayerFrame)
                words.append(sf.sound << 24 | fr_block.start_flags() << 21 | rel(sf.frame))
            body[k] = hdr + struct.pack(f"<{len(words)}I", *words)
    coll = [0 if c is None else COLLISION_TAG * c.hittable | offs[c.block] for c in m.collision]
    anims = [-1 if a is None else offs[a] for a in m.anims]
    head = struct.pack(f"<i16s8Ii{len(anims)}i", len(anims), m.sounds, *coll, data_off, *anims)
    return head + b"".join(raw for raw in body if raw is not None)


def decode_last(chunk: bytes, off: int, decode, spans: Spans) -> tuple[Any, int]:  # noqa: ANN001
    """Decode the last blob of a zero-padded chunk, whose end only the content knows.

    Tries the zero-trimmed (word-aligned) end first, then each longer one, so a
    model that itself ends in zero bytes still decodes. Returns (model, end).
    """
    end = max(off, (len(chunk.rstrip(b"\0")) + 3) & ~3)
    while True:
        try:
            return decode(chunk[off:end], spans), end
        except FormatError, struct.error:
            if end >= len(chunk):
                raise
            end += 4


# ---- The player's animation stream ------------------------------------------------


def decode_player_stream(data: bytes, spans: Spans | None = None) -> PlayerAnimStream:
    spans = spans or Spans()
    out = []
    p = 0
    while True:
        idx = i32(data, p)
        if idx < 0:
            expect(idx == -1 and p + 4 == len(data), "Player anim stream: bad terminator")
            return PlayerAnimStream(out)
        size = i32(data, p + 4)
        a = p + 8
        n, f = AnimFields.unpack(data, a)
        av, fa, co, lf, lc = struct.unpack_from("<5i", data, a + 0x10)
        base_off = a + ANIM_HEADER_BYTES + 4 * n
        expect(av == 0, "Player anim stream: vertices do not follow the frame records")
        base = [_base_vec(u32(data, base_off + 4 * k)) for k in range(f.pad2)]
        words = [u32(data, a + ANIM_HEADER_BYTES + 4 * k) for k in range(n)]
        r = _Reader(data, spans.child(f"anim {idx}", 0))
        counts = f.player_counts()
        for w in words:
            r.add(
                base_off + (w & 0x1FFFFF),
                mesh.PlayerFrame,
                lambda o, w=w, c=counts: mesh.decode_player_frame(data, o, (w >> 21) & 7, c),
            )
        offs, index = r.index()
        q = base_off + 4 * f.pad2
        for o in offs:
            expect(o == q, "Player anim stream: frames not back to back")
            q = r.at[o][1]
        expect(q == a + size, "Player anim stream: record size")
        frames = [PlayerFrameRef(index[base_off + (w & 0x1FFFFF)], w >> 24) for w in words]
        frame_data = [b for o in offs if isinstance(b := r.at[o][0], mesh.PlayerFrame)]
        for fr, w in zip(frames, words, strict=True):
            got = frame_data[fr.frame]
            assert isinstance(got, mesh.PlayerFrame)
            expect(got.start_flags() == (w >> 21) & 7, "Player frame word: start flags disagree")
        out.append(StreamedPlayerAnim(idx, f, fa, co, base, frames, frame_data, (lf, lc)))
        p = a + size


def encode_player_stream(stream: PlayerAnimStream) -> bytes:
    out = bytearray()
    for s in stream.anims:
        expect(len(s.base) == s.fields.pad2, "Player anim: one base vector per vertex")
        frames_raw = [mesh.encode_player_frame(f) for f in s.frame_data]
        rel, q = [], 4 * len(s.base)
        for raw in frames_raw:
            rel.append(q)
            q += len(raw)
        words = [
            sf.sound << 24 | s.frame_data[sf.frame].start_flags() << 21 | rel[sf.frame]
            for sf in s.frames
        ]
        rec = (
            s.fields.pack(len(s.frames))
            + struct.pack("<5i", 0, s.faces, s.colors, *s.lp)
            + struct.pack(f"<{len(words)}I", *words)
            + struct.pack(f"<{len(s.base)}I", *map(_pack_base_vec, s.base))
            + b"".join(frames_raw)
        )
        out += struct.pack("<2i", s.index, len(rec)) + rec
    return bytes(out) + struct.pack("<i", -1)
