"""Level runtime archive: the chunk ``BuildLoadedLevelRuntime`` builds a level's runtime from.

    0x00  spawn x, y, z; word 3 byte 2 = spawn yaw (8-bit)
    0x10  texture words: flame ribbon (2), actor shadow (2), sprite pairs
          (2 unread + 10 pairs), flame ribbon 2 (2), secondary actors (2)
    0x88  seven world-animation lists (see below)
          actors:   size, count, count x 0x58 Actor records, then zeroed room
                    for the dynamic pool
          state heap: size, the actors' state blocks (and the paths and
                    tables they point at)
          pickup groups: size, count, offsets (from the section) of
                    u16 actor-index lists, bit 15 on the last
          actor grid: size, 0x2000 zero bytes (filled at load)
          relocations: count, archive offsets of the words to rebase: per
                    actor its Actor.state, then the heap pointers it owns
          attract-demo pad frames (levels with a demo), to the end

Each world-animation list is a section ``size, count, offsets (from the
count word)`` of records that step through a table of steps:

    header  tag, flags (runtime), current step, countdown, then per kind
    step    4 bytes (texture frames, UV cycles): ctl = delay << 2 | flags,
            next, alt next, value; 8 bytes (keyframe kinds): ctl, delay, next,
            alt next, blend, key a, key b, pad. Flag bit 0 takes the alt next
            step, bit 1 stops.

Keyframe kinds (``TickWorldChunkAnimations`` / ``RenderWorldChunks``) copy or
blend fixed-size keyframes into a world chunk's mesh (vertex / colour words)
or, for the vertex-morph list, into a run of world collision triangles. A
morph keyframe's triangle has signed z deltas (``collision._pack_morph_tri``)
and no flags: the engine rebuilds each triangle's z word from it.

Pointers (Actor.state and the heap's internal pointers) are stored here
relative to the state heap, so the heap can move.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from indigo import collision, mesh, world_chunks
from indigo.binio import Spans, expect, expect_zero, i32, u32
from indigo.mesh import Rgba, Vec3

TEX_WORDS = 0x1E  # words between the spawn block and the first anim list
SPAWN_BYTES = 0x10
LIST_KINDS = (
    "texture_frames",
    "uv_cycles",
    "detail_verts",
    "lod_verts",
    "collision_morphs",
    "detail_colors",
    "lod_colors",
)
ACTOR_BYTES = 0x58
ACTOR_FORMAT = "<13i3h30B"
GRID_BYTES = 0x2000
PICKUP_LAST = 0x8000

ACTOR_BYTE_FIELDS = (
    "kill_group probe_dist anim next_anim frame next_frame frame_progress frame_rate "
    "anim_flags group rot_x rot_y rot_z ot_bias mode sub_mode gate_chunk render_list "
    "tint0 tint1 tint2 tint_mode cull_radius drawn update_dist drop_kind voice_row "
    "sound_range pool_index scale"
).split()


@dataclass
class Spawn:
    pos: Vec3
    yaw: int  # 8-bit angle
    aux: tuple[int, int, int] = (0, 0, 0)  # word 3 bytes 0, 1, 3 (unread)


@dataclass
class TexWords:
    flame_ribbon: tuple[int, int, int, int]  # words 0..1 and the later 2..3
    actor_shadow: tuple[int, int]
    sprite_pairs: list[tuple[int, int]]  # 10 (g_anLevelSpriteTexWordPairs)
    secondary_actors: tuple[int, int]
    unread: tuple[int, int] = (0, 0)  # the two words before the sprite pairs


@dataclass
class Step:
    ctl: int  # flag bits 0..1 (4-byte steps: delay << 2 | flags)
    next: int
    alt: int
    value: int = 0  # texture (texture frames) / signed phase delta (UV cycles)
    delay: int = 0  # 8-byte steps
    blend: int = 0  # 0: copy key a; else blend a -> b
    key_a: int = 0
    key_b: int = 0
    pad: int = 0


@dataclass
class AnimHead:
    tag: int
    flags: int
    step: int
    countdown: int


@dataclass
class TextureFrames:
    head: AnimHead
    texture: int  # the world texture rewritten from step.value's records
    steps: list[Step] = field(default_factory=list)


@dataclass
class UvCycle:
    head: AnimHead
    texture: int
    phase: int  # 7-bit, written into the texture's V bytes
    steps: list[Step] = field(default_factory=list)


@dataclass
class MeshKeyframes:
    """Detail/LOD keyframes for one world chunk: packed vertices (``*_verts``,
    x/y/z 11/11/10 as in world_chunks) or colour words (``*_colors``)."""

    head: AnimHead
    chunk: int
    steps: list[Step] = field(default_factory=list)
    keys: list[list[Vec3]] | list[list[Rgba]] = field(default_factory=list)


@dataclass
class CollisionMorph:
    head: AnimHead
    first_tri: int  # world collision triangle index
    steps: list[Step] = field(default_factory=list)
    # per key, per triangle: its corners and flags (a keyframe has no room for
    # flags: they read back 0, and the engine clears the triangle's)
    keys: list[list[tuple[tuple[Vec3, Vec3, Vec3], int]]] = field(default_factory=list)


WorldAnim = TextureFrames | UvCycle | MeshKeyframes | CollisionMorph


@dataclass
class Actor:
    type: int
    pos: Vec3
    state: int  # offset into the state heap
    flags: int = 0
    ground_code: int = 0
    grid_cell: int = 0
    floor_offset: int = 0
    bytes_: dict[str, int] = field(default_factory=dict)  # nonzero ACTOR_BYTE_FIELDS


@dataclass
class StateHeap:
    data: bytes  # pointer words hold heap offsets
    pointers: list[int] = field(default_factory=list)  # offsets of the pointer words
    # per pointer: the actor whose state relocation it follows in the list
    # (normally the actor whose state block holds it)
    owners: list[int] = field(default_factory=list)


@dataclass
class DemoFrame:
    buttons: int  # held buttons (PAD_*)
    lx: int
    ly: int


@dataclass
class Archive:
    spawn: Spawn
    tex: TexWords
    anims: dict[str, list[WorldAnim]]  # LIST_KINDS name -> records (empty lists omitted)
    actors: list[Actor]
    pool_reserve: int  # zero bytes after the actors (dynamic pool)
    heap: StateHeap
    pickup_lists: list[list[int]]  # actor indexes
    pickup_table: list[int]  # g_pLevelPickupTableEntries -> pickup_lists index
    demo: list[DemoFrame] = field(default_factory=list)
    # The level slot's archive chunk size when it has zero sectors past the
    # natural padding (level 15: the demo stops early); None = natural.
    chunk_bytes: int | None = None


# ---- world animations ---------------------------------------------------------


def _head(d: bytes, o: int) -> AnimHead:
    return AnimHead(*d[o : o + 4])


def _pack_head(h: AnimHead) -> bytes:
    return bytes([h.tag, h.flags, h.step, h.countdown])


def _steps4(d: bytes, o: int, end: int, signed: bool) -> list[Step]:
    out = []
    for p in range(o, end, 4):
        v = d[p + 3] - 256 if signed and d[p + 3] >= 128 else d[p + 3]
        out.append(Step(d[p], d[p + 1], d[p + 2], v))
    return out


def _pack_steps4(steps: list[Step]) -> bytes:
    return b"".join(bytes([s.ctl, s.next, s.alt, s.value & 0xFF]) for s in steps)


def _steps8(d: bytes, o: int, end: int) -> list[Step]:
    return [
        Step(d[p], d[p + 2], d[p + 3], 0, d[p + 1], d[p + 4], d[p + 5], d[p + 6], d[p + 7])
        for p in range(o, end, 8)
    ]


def _pack_steps8(steps: list[Step]) -> bytes:
    return b"".join(
        bytes([s.ctl, s.delay, s.next, s.alt, s.blend, s.key_a, s.key_b, s.pad]) for s in steps
    )


def _decode_anim(kind: str, d: bytes, o: int, end: int) -> WorldAnim:
    head = _head(d, o)
    if kind == "texture_frames":
        expect((end - o) % 4 == 0, "texture-frame record size")
        return TextureFrames(head, u32(d, o + 4), _steps4(d, o + 8, end, False))
    if kind == "uv_cycles":
        expect((end - o) % 4 == 0, "UV-cycle record size")
        tex, phase = struct.unpack_from("<HH", d, o + 4)
        return UvCycle(head, tex, phase, _steps4(d, o + 8, end, True))
    a, b, key_off = struct.unpack_from("<HHI", d, o + 4)
    expect((key_off - 0xC) % 8 == 0 and o + key_off <= end, f"{kind}: keyframe offset")
    steps = _steps8(d, o + 0xC, o + key_off)
    if kind == "collision_morphs":
        n_tris, first = a, b
        size = 12 * n_tris
        expect(size > 0 and (end - o - key_off) % size == 0, "collision morph keyframes")
        keys = []
        for k in range(o + key_off, end, size):
            ws = struct.unpack_from(f"<{3 * n_tris}I", d, k)
            keys.append(
                [(collision._unpack_morph_tri(*ws[3 * t : 3 * t + 3]), 0) for t in range(n_tris)]
            )
        return CollisionMorph(head, first, steps, keys)
    chunk, key_bytes = a, b
    expect(key_bytes % 4 == 0 and key_bytes > 0, f"{kind}: keyframe size")
    expect((end - o - key_off) % key_bytes == 0, f"{kind}: keyframes do not fill the record")
    if kind.endswith("_verts"):
        keys: list[list[Vec3]] | list[list[Rgba]] = [
            [world_chunks._vert(w) for w in struct.unpack_from(f"<{key_bytes // 4}I", d, k)]
            for k in range(o + key_off, end, key_bytes)
        ]
    else:
        keys = [
            mesh.decode_colors(d, k, key_bytes // 4) for k in range(o + key_off, end, key_bytes)
        ]
    return MeshKeyframes(head, chunk, steps, keys)


def _encode_anim(a: WorldAnim) -> bytes:
    h = _pack_head(a.head)
    if isinstance(a, TextureFrames):
        return h + struct.pack("<I", a.texture) + _pack_steps4(a.steps)
    if isinstance(a, UvCycle):
        return h + struct.pack("<HH", a.texture, a.phase) + _pack_steps4(a.steps)
    key_off = 0xC + 8 * len(a.steps)
    steps = _pack_steps8(a.steps)
    if isinstance(a, CollisionMorph):
        n = len(a.keys[0]) if a.keys else 0
        expect(n > 0 and all(len(k) == n for k in a.keys), "collision morph keyframe sizes")
        keys = b"".join(
            struct.pack(f"<{3 * n}i", *(w for v, _ in key for w in collision._pack_morph_tri(v)))
            for key in a.keys
        )
        return h + struct.pack("<HHI", n, a.first_tri, key_off) + steps + keys
    n = len(a.keys[0]) if a.keys else 0
    expect(n > 0 and all(len(k) == n for k in a.keys), "mesh keyframe sizes")
    raw = bytearray()
    for key in a.keys:
        for item in key:
            if len(item) == 3:
                x, y, z = item[0], item[1], item[2]
                raw += struct.pack("<I", world_chunks._pack_vert((x, y, z)))
            else:
                raw += bytes(item)
    return h + struct.pack("<HHI", a.chunk, 4 * n, key_off) + steps + bytes(raw)


def _decode_list(kind: str, d: bytes, p: int, spans: Spans) -> tuple[list[WorldAnim], int]:
    size, n = i32(d, p), i32(d, p + 4)
    expect(size >= 8 + 4 * n and p + size <= len(d), f"{kind}: section size")
    spans.add(kind, p, p + size)
    offs = [p + 4 + i32(d, p + 8 + 4 * k) for k in range(n)]
    expect(not offs or offs[0] == p + 8 + 4 * n, f"{kind}: records do not follow the offsets")
    expect(offs == sorted(offs), f"{kind}: records out of order")
    ends = (offs[1:] + [p + size]) if offs else []
    return [_decode_anim(kind, d, o, e) for o, e in zip(offs, ends, strict=True)], p + size


def _encode_list(anims: list[WorldAnim]) -> bytes:
    recs = [_encode_anim(a) for a in anims]
    offs, q = [], 4 + 4 * len(recs)
    for r in recs:
        offs.append(q)
        q += len(r)
    body = struct.pack(f"<i{len(offs)}i", len(recs), *offs) + b"".join(recs)
    return struct.pack("<i", len(body) + 4) + body


# ---- actors -------------------------------------------------------------------


def _decode_actor(d: bytes, o: int, heap_base: int) -> Actor:
    v = struct.unpack_from(ACTOR_FORMAT, d, o)
    state, grid_next, coll, x, y, z, flags, ground = v[:8]
    mtx, (cell, typ, floor), rest = v[8:13], v[13:16], v[16:]
    expect(grid_next == 0 and coll == 0 and not any(mtx), "actor: runtime fields set on disc")
    return Actor(
        typ,
        (x, y, z),
        state - heap_base,
        flags,
        ground,
        cell,
        floor,
        {k: v for k, v in zip(ACTOR_BYTE_FIELDS, rest, strict=True) if v},
    )


def _encode_actor(a: Actor, heap_base: int) -> bytes:
    rest = [a.bytes_.get(name, 0) for name in ACTOR_BYTE_FIELDS]
    return struct.pack(
        ACTOR_FORMAT,
        a.state + heap_base,
        0,
        0,
        *a.pos,
        a.flags,
        a.ground_code,
        0,
        0,
        0,
        0,
        0,
        a.grid_cell,
        a.type,
        a.floor_offset,
        *rest,
    )


# ---- archive --------------------------------------------------------------------


def decode(data: bytes, spans: Spans | None = None) -> Archive:
    spans = spans or Spans()
    d = data
    x, y, z = struct.unpack_from("<3i", d, 0)
    spawn = Spawn((x, y, z), d[0xE], (d[0xC], d[0xD], d[0xF]))
    spans.add("spawn", 0, SPAWN_BYTES)
    w = struct.unpack_from(f"<{TEX_WORDS}I", d, SPAWN_BYTES)
    tex = TexWords(
        (w[0], w[1], w[26], w[27]),
        (w[2], w[3]),
        [(w[6 + 2 * k], w[7 + 2 * k]) for k in range(10)],
        (w[28], w[29]),
        (w[4], w[5]),
    )
    spans.add("tex words", SPAWN_BYTES, SPAWN_BYTES + 4 * TEX_WORDS)
    p = SPAWN_BYTES + 4 * TEX_WORDS
    anims = {}
    for kind in LIST_KINDS:
        lst, p = _decode_list(kind, d, p, spans)
        if lst:
            anims[kind] = lst

    actor_sec, asz, an = p, i32(d, p), i32(d, p + 4)
    spans.add("actors", p, p + asz)
    heap_sec = p + asz
    hsz = i32(d, heap_sec)
    heap_base = heap_sec + 4
    spans.add("state heap", heap_sec, heap_sec + hsz)
    actors = [_decode_actor(d, p + 8 + ACTOR_BYTES * k, heap_base) for k in range(an)]
    dyn = p + 8 + ACTOR_BYTES * an
    expect_zero(d[dyn:heap_sec], "dynamic actor pool")

    p = heap_sec + hsz
    psz, pn = i32(d, p), i32(d, p + 4)
    spans.add("pickups", p, p + psz)
    pick_offs = [i32(d, p + 8 + 4 * k) for k in range(pn)]
    starts = sorted(set(pick_offs))
    lists, q = [], p + 8 + 4 * pn
    for s in starts:
        expect(p + s == q, "pickup lists not back to back")
        lst = []
        while True:
            h = struct.unpack_from("<H", d, q)[0]
            q += 2
            lst.append(h & ~PICKUP_LAST)
            if h & PICKUP_LAST:
                break
        lists.append(lst)
    expect((q + 3) & ~3 == p + psz, "pickup section size")
    expect_zero(d[q : p + psz], "pickup pad")
    table = [starts.index(o) for o in pick_offs]

    p += psz
    gsz = i32(d, p)
    expect(gsz == 4 + GRID_BYTES, "actor grid size")
    expect_zero(d[p + 4 : p + gsz], "actor grid")
    spans.add("actor grid", p, p + gsz)
    p += gsz

    rn = i32(d, p)
    relocs = list(struct.unpack_from(f"<{rn}i", d, p + 4))
    spans.add("relocations", p, p + 4 + 4 * rn)
    slot_index = {actor_sec + 8 + ACTOR_BYTES * k: k for k in range(an)}
    pointers, owners, last = [], [], -1
    for r in relocs:
        if r in slot_index:
            expect(slot_index[r] == last + 1, "relocations: actor states out of order")
            last += 1
        else:
            expect(last >= 0, "relocations: heap pointer before the first actor")
            pointers.append(r - heap_base)
            owners.append(last)
    expect(last == an - 1, "relocations: missing actor states")
    heap = bytearray(d[heap_base : heap_sec + hsz])
    for o in pointers:
        expect(0 <= o and o + 4 <= len(heap), "relocation outside the state heap")
        target = struct.unpack_from("<i", heap, o)[0] - heap_base
        expect(0 <= target <= len(heap), "heap pointer outside the state heap")
        struct.pack_into("<i", heap, o, target)
    for a in actors:
        expect(0 <= a.state <= len(heap), "actor state outside the state heap")
    p += 4 + 4 * rn

    demo_bytes = d[p:].rstrip(b"\0")
    n_frames = (len(demo_bytes) + 3) // 4
    if n_frames:
        spans.add("demo", p, p + 4 * n_frames)
    demo = [
        DemoFrame(u & 0xFFFF, (u >> 16) & 0xFF, u >> 24)
        for u in struct.unpack_from(f"<{n_frames}I", d, p)
    ]
    return Archive(
        spawn,
        tex,
        anims,
        actors,
        heap_sec - dyn,
        StateHeap(bytes(heap), pointers, owners),
        lists,
        table,
        demo,
    )


def encode(a: Archive) -> bytes:
    s = a.spawn
    out = bytearray(struct.pack("<3i", *s.pos))
    out += bytes([s.aux[0], s.aux[1], s.yaw, s.aux[2]])
    t = a.tex
    words = [*t.flame_ribbon[:2], *t.actor_shadow, *t.unread]
    for pair in t.sprite_pairs:
        words += list(pair)
    words += [*t.flame_ribbon[2:], *t.secondary_actors]
    expect(len(words) == TEX_WORDS, "texture words: need 10 sprite pairs")
    out += struct.pack(f"<{TEX_WORDS}I", *words)
    for kind in LIST_KINDS:
        out += _encode_list(a.anims.get(kind, []))

    actor_sec = len(out)
    asz = 8 + ACTOR_BYTES * len(a.actors) + a.pool_reserve
    heap_base = actor_sec + asz + 4
    out += struct.pack("<2i", asz, len(a.actors))
    for act in a.actors:
        out += _encode_actor(act, heap_base)
    out += bytes(a.pool_reserve)

    heap = bytearray(a.heap.data)
    for o in a.heap.pointers:
        struct.pack_into("<i", heap, o, struct.unpack_from("<i", heap, o)[0] + heap_base)
    out += struct.pack("<i", len(heap) + 4) + heap

    body = bytearray()
    starts = []
    pn = len(a.pickup_table)
    for lst in a.pickup_lists:
        expect(bool(lst), "empty pickup list")
        starts.append(8 + 4 * pn + len(body))
        for k, idx in enumerate(lst):
            body += struct.pack("<H", idx | (PICKUP_LAST if k == len(lst) - 1 else 0))
    body += bytes(-len(body) % 4)
    offs = [starts[k] for k in a.pickup_table]
    out += struct.pack(f"<2i{pn}i", 8 + 4 * pn + len(body), pn, *offs) + body

    out += struct.pack("<i", 4 + GRID_BYTES) + bytes(GRID_BYTES)
    expect(len(a.heap.owners) == len(a.heap.pointers), "one owner per heap pointer")
    relocs = []
    for k in range(len(a.actors)):
        relocs.append(actor_sec + 8 + ACTOR_BYTES * k)
        relocs += [
            heap_base + o for o, w in zip(a.heap.pointers, a.heap.owners, strict=True) if w == k
        ]
    out += struct.pack(f"<i{len(relocs)}i", len(relocs), *relocs)
    for f in a.demo:
        out += struct.pack("<I", f.buttons | f.lx << 16 | f.ly << 24)
    return bytes(out)
