"""Level builder: a whole level data slot and ``pete`` authored from plain geometry.

    lvl = Level()
    grass = lvl.texture(geom_textures.checker((60, 140, 60), (40, 100, 40)))
    lvl.floor(0x8000, 0x8000, 0x18000, 0x18000, 0x1000, grass)
    lvl.spawn = Spawn((0x10000, 0x10000, 0x1000 + PLAYER_RADIUS), yaw=0)
    built = lvl.build()  # LevelSlot + MeshDirectory, encodable

Everything in the result is generated: world mesh, collision, texture pages
and records, sky, sound samples, the runtime archive (spawn point and the
engine's texture words), the player's model with every animation the EXE's
descriptor table names (``game.PLAYER_ANIM_FRAMES``), and crude versions of
the resident models. The game's code, including the host level's overlay
(its actor code, chosen by ``level_id``), comes from open-spyro's build.

Rendered and collision geometry come from the same calls, so what is drawn
is what the player stands on.
"""

from __future__ import annotations

import math
import struct
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from indigo import (
    actor_kinds,
    archive,
    assets,
    bundle,
    dragon,
    game,
    level,
    mesh,
    model,
    pete,
    png,
    rescue,
    sample_bank,
    sky,
    world_chunks,
    world_tables,
)
from indigo.binio import SECTOR, FormatError, expect, pad_to
from indigo.collision import CollisionTri
from indigo.geom import ambience as geom_ambience
from indigo.geom import chunks as geom_chunks
from indigo.geom import collision as geom_collision
from indigo.geom import models as geom_models
from indigo.geom import player as geom_player
from indigo.geom import samples as geom_samples
from indigo.geom import sky as geom_sky
from indigo.geom import textures as geom_textures
from indigo.geom import uvbake
from indigo.textures import UvPair

if TYPE_CHECKING:
    from indigo.player_asset import PlayerModel

Vec3 = tuple[int, int, int]
Rgb = tuple[int, int, int]

PLAYER_RADIUS = (
    0x164  # spyro_state.h: the spawn point is the player's centre, this far above the floor
)
HOST_LEVEL = 10
FLIGHT_DROP = 0x400  # a flight level drops the player this far below its spawn point
FLIGHT_TIME_MAX = 59  # the flight clock shows two digits of seconds
HUD_STATE = 0xA0  # sizeof(HudState)
HUD_TYPES, HUD_TINTS = 0x74, 0x84  # HudState.types / .tint: per class
FLIGHT_DEFAULT_ICON = 387  # a flight level without targets: the HUD's (hidden) icon
STONE_HILL = 11
LEVEL_IDS = frozenset(w * 10 + k for w in range(1, 7) for k in range(6)) - {65}  # 10..64
SOUNDS = 80  # sound-bank entries, one tone each; sound ids 0..SOUNDS-1 map to them
PETE_MAX = 237568  # the disc's pete: it loads below the stack, above the level's work area
POOL_RESERVE = 0x5000  # zeroed room after the archive's actors for the dynamic actor pool
WISP_STATUE, STATUE_SHARD = 0xFA, 0xFB  # ACTOR_TYPE_DRAGON_STATUE / _STATUE_SHARD

# The resident models ``pete`` carries besides the player (g_apActorMeshTable
# slots: gems, HUD icons, letters, ...), all simple models; the code indexes
# them without checks. Slots 58 and 506 carry per-vertex normals.
RESIDENT_SLOTS = (
    85, 86, 34, 84, 83, 87, 58, 75, 76, 173, 260, 261, 262, 263, 264, 265,
    266, 267, 268, 269, 272, 277, 278, 327, 426, 427, 428, 429, 430, 431, 432,
    433, 434, 435, 436, 437, 438, 439, 440, 441, 442, 443, 444, 445, 446, 447,
    448, 449, 450, 451, 471, 473, 506,
)  # fmt: skip
RESIDENT_NORMALS = frozenset({58, 506})
GEM_SLOTS = frozenset({83, 84, 85, 86, 87})
GEM_TYPES = {1: 83, 2: 84, 5: 85, 10: 86, 25: 87}  # gem value -> ACTOR_TYPE_GEM_*

# Actor record bytes level data gives every actor unless it says otherwise
# (the real discs' values: no activation group or chunk gate, InitActorRenderDefaults'
# OT bias, kill group 0x7F = outside the kill sets, no fixed death drop).
ACTOR_DEFAULTS = {
    "kill_group": 0x7F,
    "frame_rate": 0x20,
    "group": 0xFF,
    "ot_bias": 4,
    "gate_chunk": 0xFF,
    "cull_radius": 24,
    "update_dist": 64,
    "drop_kind": 0xFF,
    "voice_row": 0x7F,
    "sound_range": 16,
}
# an actor's ``group``: BuildActiveActorList marks an active actor's group in a
# 0x20-byte table, then wakes every actor in that group's list (the archive's
# pickup lists, g_pLevelPickupTableEntries); 0xFF is none
ACTIVATION_GROUPS, NO_GROUP = 0x20, 0xFF
EMIT_EFFECTS = 64  # g_apEmitTextureTable's entries: an emit record's effect id indexes it
PORTAL_GUIDE = 398  # ACTOR_TYPE_PORTAL_GUIDE (portal.h PortalState)
KILL_NEVER_RESPAWN = 0x7D  # ACTOR_KILL_GROUP_NEVER_RESPAWN (gems, chests, ...)
PICKUP_STATE = 0x18  # sizeof(PickupState), padded

# tpage semi-transparency (bits 5..6) of the archive's texture words, as the
# engine draws them: the flame ribbon and secondary actors add, the actor
# shadow subtracts.
TRIGGER_REGION_NONE = 0x3F  # a ground code's low 6 bits: this many regions at most
TRIGGER_HAZARD = 0  # data: instant death, g_nSpyroHazardKind
TRIGGER_LIFT = 1
TRIGGER_CHARGE_HOLD = 4  # a charge held on it speeds up downhill into a supercharge
TRIGGER_REBOUND = 5  # bounces the player off, spawning ACTOR_TYPE_REBOUND_FX
TRIGGER_PORTAL = 6  # data: level id, portal index
TRIGGER_DAMAGE = 7  # data: the g_anLevelTriggerStateSlots slot that arms it

SHEEN_SIZE = (192, 128)  # textures/engine/sheen.png

ABR_ADD = 1 << 5
ABR_SUB = 2 << 5


# An affine transform in world units: 3 rows of (x, y, z, translation).
Affine = tuple[tuple[float, float, float, float], ...]
IDENTITY: Affine = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0))
STEP_TICKS = 2  # ticks per blending step: keyframe motion moves every other tick
MAX_STEPS = 0xFF  # a step's ``next`` is a byte
MAX_DELAY = 0xFF
STEP_HALT = 0x2  # a step's flag (CHUNK_ANIM_HALTED): arriving there stops the animation


def translate(dx: float, dy: float, dz: float) -> Affine:
    return ((1, 0, 0, dx), (0, 1, 0, dy), (0, 0, 1, dz))


def transform(m: Affine, p: Vec3) -> tuple[float, float, float]:
    x, y, z = p
    a, b, c = (r[0] * x + r[1] * y + r[2] * z + r[3] for r in m)
    return a, b, c


def _round(p: tuple[float, float, float]) -> Vec3:
    return round(p[0]), round(p[1]), round(p[2])


Segment = tuple[int, int, int]  # key a, key b, ticks: show a, blending to b over the ticks


@dataclass
class Rescue:
    """A wisp statue's cutscene (``rescue``): the freed wisp, whose first
    animation plays through it (faces' UVs are texels of ``texture``), the
    camera path and the wisp's voice (SPU ADPCM). The player's stand-in is
    added at build, from the player's model."""

    wisp: model.Model
    texture: geom_textures.Image | None
    camera: list[dragon.CamKey]
    voice: bytes


@dataclass
class _Mover:
    """World geometry moved by keyframes: ``keys`` are transforms of the
    geometry as authored (key 0 normally the identity), ``segments`` the loop
    of blends between them. The animation halts on arriving at a segment in
    ``halts`` (one in segment 0 starts halted) until an actor resumes its
    ``tag`` (``ModifyWorldChunkAnimFlags``)."""

    keys: list[Affine]
    segments: list[Segment]
    tag: int
    halts: frozenset[int] = frozenset()
    holds: frozenset[int] = frozenset()
    counts: tuple[int, ...] = ()  # each segment's steps (empty: STEP_TICKS ticks a step)
    glow: Rgb | None = None  # its colours fade to this as it moves
    shape: tuple[Vec3, ...] = ()  # points of what moves, to measure how far (``weights``)
    still: bool = False  # it only glows: its geometry stays put
    tris: list[CollisionTri] = field(default_factory=list)

    def steps(self) -> list[archive.Step]:
        return motion_steps(self.segments, self.halts, self.holds, self.counts)

    def weights(self) -> list[float]:
        """How far each key takes it from the first, of the farthest (0..1)."""
        away = [
            math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q, strict=True)))
            for p, q in ((self._corners(k), self._corners(self.keys[0])) for k in self.keys)
        ]
        return [d / max(away) if max(away) else 0.0 for d in away]

    def _corners(self, key: Affine) -> list[float]:
        return [x for p in self.shape for x in transform(key, p)]

    def head(self) -> archive.AnimHead:
        flags = STEP_HALT if 0 in self.halts else 0
        return archive.AnimHead(self.tag, flags, 0, self.steps()[0].delay)


def motion_steps(
    segments: list[Segment],
    halts: frozenset[int] = frozenset(),
    holds: frozenset[int] = frozenset(),
    counts: tuple[int, ...] = (),
) -> list[archive.Step]:
    """Keyframe steps looping through ``segments``: a step shows key_a blended
    ``blend``/256 of the way to key_b for ``delay`` ticks. A hold (a == b) is
    one step (chained past 255 ticks); a blend takes STEP_TICKS-tick steps. The
    first step of each segment in ``halts`` stops the animation there. A
    segment in ``holds`` repeats until an actor sets the animation's BRANCH
    flag (``CHUNK_ANIM_BRANCH``), then goes on; every other step's alt next is
    its next, so a set BRANCH changes nothing else. ``counts`` gives how many
    steps each segment takes instead."""
    expect(not counts or len(counts) >= len(segments),
           f"counts has {len(counts)} entries for {len(segments)} segments")  # fmt: skip
    steps: list[archive.Step] = []
    loops: list[tuple[int, int]] = []  # (first step, last step) of each hold
    for seg, (a, b, ticks) in enumerate(segments):
        expect(ticks > 0, "a keyframe segment lasts at least a tick")
        first = len(steps)
        if counts:
            n = counts[seg]
            expect(n <= ticks <= n * MAX_DELAY, f"a segment of {ticks} ticks takes no {n} steps")
            for j in range(n):
                d = ticks // n + (1 if j < ticks % n else 0)
                blend = j * 256 // n if a != b else 0
                steps.append(archive.Step(0, 0, 0, delay=d, blend=blend, key_a=a, key_b=b))
        elif a == b:
            while ticks > 0:
                d = min(ticks, MAX_DELAY)
                steps.append(archive.Step(0, 0, 0, delay=d, key_a=a, key_b=a))
                ticks -= d
        else:
            n = max(1, ticks // STEP_TICKS)
            for j in range(n):
                d = ticks // n + (1 if j < ticks % n else 0)
                steps.append(archive.Step(0, 0, 0, delay=d, blend=j * 256 // n, key_a=a, key_b=b))
        if seg in halts:
            steps[first].ctl |= STEP_HALT
        if seg in holds:
            loops.append((first, len(steps) - 1))
    expect(len(steps) <= MAX_STEPS, f"{len(steps)} keyframe steps (at most {MAX_STEPS})")
    for k, s in enumerate(steps):
        s.next = s.alt = (k + 1) % len(steps)
    for first, last in loops:
        steps[last].next = first
    return steps


def _lift_segments(hold: int, travel: int) -> list[Segment]:
    """Hold at key 0, rise to key 1 over ``travel`` 2-tick steps, hold, sink back."""
    expect(0 < hold < 0x100 and 0 < travel < 0x7F, "lift timing")
    t = travel * STEP_TICKS
    return [(0, 0, hold), (0, 1, t), (1, 1, hold), (1, 0, t)]


def _mix(a: Vec3, b: Vec3, f: float, rnd: Callable[[float], int]) -> Vec3:
    """``a`` moved ``f`` of the way to ``b``, each coordinate rounded by ``rnd``."""
    return (
        rnd(a[0] + (b[0] - a[0]) * f),
        rnd(a[1] + (b[1] - a[1]) * f),
        rnd(a[2] + (b[2] - a[2]) * f),
    )


def _shown_poses(
    keys: list[list[geom_collision.Tri]], steps: list[archive.Step]
) -> list[list[geom_collision.Tri]]:
    """Per triangle of a collision morph (``keys[key][tri]``), every pose its
    steps show: each step's key A blended ``blend``/256 of the way to key B
    (rounded both ways), so the cell index lists the triangle everywhere it
    passes, not only at the keys."""
    shown: list[set[geom_collision.Tri]] = [set() for _ in keys[0]]
    for s in steps:
        for j, ta in enumerate(keys[s.key_a]):
            if s.blend == 0 or s.key_a == s.key_b:
                shown[j].add(ta)
                continue
            tb = keys[s.key_b][j]
            f = s.blend / 256
            for rnd in (math.floor, math.ceil):
                shown[j].add(
                    (
                        _mix(ta[0], tb[0], f, rnd),
                        _mix(ta[1], tb[1], f, rnd),
                        _mix(ta[2], tb[2], f, rnd),
                    )
                )
    for key in keys:
        for j, t in enumerate(key):
            shown[j].add(t)
    return [sorted(s) for s in shown]


@dataclass
class Built:
    level_id: int
    slot: level.LevelSlot
    pete: pete.MeshDirectory


@dataclass
class Level:
    """A level under construction. ``level_id`` picks the host overlay (and so
    the actor types the level may place)."""

    level_id: int = HOST_LEVEL
    spawn: archive.Spawn = field(default_factory=lambda: archive.Spawn((0, 0, 0), 0))
    sky_color: Rgb = (96, 128, 192)
    sky_dome: bool = False  # a sphere of sky chunks round the camera, not just the colour
    # modelled sky meshes, drawn in order (over the dome, if any): ``sky_mesh``
    sky_meshes: list[geom_sky.SkyMesh] = field(default_factory=list)
    # PNGs replacing the engine's flame / shadow / sprite textures in this level
    engine_textures: dict[str, Path] = field(default_factory=dict)
    images: list[geom_textures.Image] = field(default_factory=list)
    faces: list[geom_chunks.Face] = field(default_factory=list)
    # images UV-mapped faces sample, and those faces (textures baked at build)
    sources: list[uvbake.Source] = field(default_factory=list)
    uv_faces: list[uvbake.UvFace] = field(default_factory=list)
    # per face: its vis zone and its animation group (-1 static; else a mover's
    # index: its faces get world chunks of their own)
    face_groups: list[tuple[int, int]] = field(default_factory=list)
    group: int = -1
    movers: list[_Mover] = field(default_factory=list)
    vram_rows: int = 2 * geom_textures.PAGE_H  # of the texture pages' rows, how many it may use
    anims: dict[str, list[archive.WorldAnim]] = field(default_factory=dict)
    zone: int = 0  # the vis zone geometry is added to (``vis_zone``)
    zone_sees: dict[int, list[int]] = field(default_factory=dict)
    tris: list[CollisionTri] = field(default_factory=list)
    actors: list[archive.Actor] = field(default_factory=list)
    heap: bytearray = field(default_factory=bytearray)
    pointers: list[tuple[int, int]] = field(default_factory=list)  # heap offset, owner actor
    models: dict[int, model.Model] = field(default_factory=dict)
    model_textures: dict[int, geom_textures.Image] = field(default_factory=dict)  # by mesh slot
    triggers: list[world_tables.TriggerRegion] = field(default_factory=list)
    portals: list[bundle.Portal] = field(default_factory=list)
    # the skies of the levels the disc carries, by level id: a portal to one
    # shows that sky (as the originals' do), not a dome of its ``sky_color``
    destination_skies: dict[int, sky.Sky] = field(default_factory=dict)
    rescues: list[Rescue] = field(default_factory=list)  # the level's dragon chunks
    # a flight level's clock at the start, seconds (``game.FLIGHT_LEVELS``)
    flight_time: int = actor_kinds.FLIGHT_TIME

    def trigger(self, type_: int, *data: int) -> int:
        """A trigger region (``TriggerRegionType`` and its data words); returns
        the ground code that puts triangles in it (``quad`` / ``surface``)."""
        expect(len(self.triggers) < TRIGGER_REGION_NONE, "too many trigger regions")
        self.triggers.append(world_tables.TriggerRegion(type_, list(data)))
        return len(self.triggers) - 1

    def add_model(
        self, mesh_slot: int, m: model.Model, texture: geom_textures.Image | None = None
    ) -> None:
        """An actor model the level carries (``g_apActorMeshTable[mesh_slot]``,
        normally the actor type that draws with it). Its textured faces'
        UVs are texels of ``texture`` (up to 256 x 256), which the build packs
        into the texture pages and points the faces at."""
        expect(mesh_slot not in self.models and mesh_slot not in RESIDENT_SLOTS, "slot taken")
        heads = [a for a in m.anims if a is not None]
        # the game relocates each animation header in place, once per animation
        expect(len(set(heads)) == len(heads), "two animations share one animation header")
        self.models[mesh_slot] = m
        if texture is not None:
            self.model_textures[mesh_slot] = texture

    def actor(
        self,
        type_: int,
        pos: Vec3,
        state: bytes = b"",
        pointers: dict[int, int] | None = None,
        **fields: int,
    ) -> int:
        """Place an actor the host overlay implements: ``state`` is its state
        block, ``pointers`` maps the offsets of its pointer words to the offsets
        (both within ``state``) they point at, ``fields`` override
        ACTOR_DEFAULTS' record bytes (archive.ACTOR_BYTE_FIELDS) and ``flags`` /
        ``ground_code``. Returns its index in the level's actor list."""
        words = {k: fields.pop(k) for k in ("flags", "ground_code") if k in fields}
        unknown = set(fields) - set(archive.ACTOR_BYTE_FIELDS)
        expect(not unknown, f"unknown actor fields {sorted(unknown)}")
        offset = len(self.heap)
        block = bytearray(state + bytes(-len(state) % 4))
        for at, target in (pointers or {}).items():
            expect(at % 4 == 0 and at + 4 <= len(block), f"pointer word at {at:#x}")
            struct.pack_into("<i", block, at, offset + target)
            self.pointers.append((offset + at, len(self.actors)))
        self.heap += block
        self.actors.append(
            archive.Actor(type_, pos, offset, bytes_={**ACTOR_DEFAULTS, **fields}, **words)
        )
        return len(self.actors) - 1

    def rescue(self, r: Rescue) -> int:
        """Add a wisp-rescue cutscene; returns its index (a statue's ``cutsceneId``)."""
        expect(len(self.rescues) < level.DRAGON_CHUNKS_MAX,
               f"at most {level.DRAGON_CHUNKS_MAX} wisp cutscenes per level")  # fmt: skip
        self.rescues.append(r)
        return len(self.rescues) - 1

    def gem(self, x: int, y: int, floor_z: int, value: int = 1) -> int:
        """A gem worth ``value`` (1, 2, 5, 10 or 25) lying on the floor at
        ``floor_z``; it settles onto the ground below at load."""
        expect(value in GEM_TYPES, f"no gem worth {value}")
        type_ = GEM_TYPES[value]
        return self.actor(
            type_,
            (x, y, floor_z),
            bytes(PICKUP_STATE),
            kill_group=KILL_NEVER_RESPAWN,
            tint_mode=type_ - GEM_TYPES[1] + 1,  # TINT_GEM_1..25
            ground_code=-0x80000000,  # ACTOR_GROUND_VALID
        )

    def texture(self, img: geom_textures.Image) -> int:
        """Add a 32 x 32 world texture; returns its index."""
        self.images.append(img)
        return len(self.images) - 1

    def source(self, src: uvbake.Source) -> int:
        """Add an image UV-mapped faces sample (``add_uv_face``); returns its index."""
        self.sources.append(src)
        return len(self.sources) - 1

    def add_uv_face(self, face: geom_chunks.Face, source: int, uvs: uvbake.TriUV) -> None:
        """A drawn triangle (as ``add_face``) textured with ``source`` through its
        corners' UVs: the build bakes its texture (``uvbake``) and sets the
        face's texture, rotation and corner order."""
        expect(len(face.verts) == 3 and 0 <= source < len(self.sources), "UV face shape")
        self.add_face(face)
        a, b, c = face.verts
        self.uv_faces.append(uvbake.UvFace(len(self.faces) - 1, source, (a, b, c), uvs))

    def quad(
        self,
        corners: tuple[Vec3, Vec3, Vec3, Vec3],
        texture: int,
        color: Rgb = (128, 128, 128),
        collide: bool = True,
        ground_code: int | None = None,
    ) -> None:
        """A quad with corners counter-clockwise seen from the side it faces:
        drawn, and (``collide``) solid; ``ground_code`` puts its triangles in
        that trigger region."""
        a, b, c, d = corners
        # strip order; triangle (0, 1, 2) clockwise seen from the front, as the disc's
        self.add_face(geom_chunks.Face((a, d, b, c), (color,) * 4, texture=texture))
        if collide:
            for t in geom_collision.quad_tris(corners):
                self.add_collision_tri(t, ground_code, ccw=False)

    def add_face(self, face: geom_chunks.Face) -> None:
        """A drawn face as is (strip order: triangle (0, 1, 2) clockwise seen
        from the front), in the current vis zone and mover."""
        self.faces.append(face)
        self.face_groups.append((self.zone, self.group))

    def add_collision_tri(
        self, tri: geom_collision.Tri, ground_code: int | None = None, ccw: bool = True
    ) -> None:
        """A solid triangle, its corners counter-clockwise seen from the side it
        faces (``ccw``; else clockwise, as the collision format stores them)."""
        a, b, c = tri
        t = geom_collision.make_tri((a, c, b) if ccw else tri, ground_code, self.zone)
        self.tris.append(t)
        if self.group >= 0 and not self.movers[self.group].still:
            self.movers[self.group].tris.append(t)

    def lift(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        z_low: int,
        z_high: int,
        texture: int,
        hold: int = 60,
        travel: int = 30,
        tag: int = 1,
    ) -> None:
        """A platform that rises from ``z_low`` to ``z_high`` and back, forever:
        it waits ``hold`` ticks at each end and takes ``travel`` 2-tick steps
        each way. Drawn by world chunks of its own whose vertices the chunk
        keyframe animations move (detail and LOD), and solid through a
        collision morph of its triangles, so it carries the player. ``tag`` is the
        animations' id (``ModifyWorldChunkAnimFlags``)."""
        expect(z_high > z_low, "a lift rises")
        expect((z_high - z_low) % geom_collision.UNIT == 0, "lift travel: multiples of 16")
        keys = [IDENTITY, translate(0, 0, z_high - z_low)]
        with self.moving(keys, _lift_segments(hold, travel), tag):
            top = (150, 120, 200), (120, 90, 170)
            self.floor(x0, y0, x1, y1, z_low, texture, top)

    @contextmanager
    def moving(
        self,
        keys: list[Affine],
        segments: list[Segment],
        tag: int = 1,
        halts: frozenset[int] = frozenset(),
        holds: frozenset[int] = frozenset(),
        counts: tuple[int, ...] = (),
        glow: Rgb | None = None,
        shape: tuple[Vec3, ...] = (),
        still: bool = False,
    ) -> Generator[None]:
        """Geometry added inside the block moves: ``keys`` transform it as
        authored (world units), ``segments`` (key a, key b, ticks) loop through
        blends between them. Drawn by world chunks of its own whose vertices
        the chunk keyframe animations move (detail and LOD), and solid through
        a collision morph of its triangles, so it carries the player. Linear blends
        between keys: rotations need keys close together. ``tag`` is the
        animations' id (``ModifyWorldChunkAnimFlags``); arriving at a segment in
        ``halts`` stops them until an actor resumes the tag (one in segment 0
        starts them stopped); a segment in ``holds`` repeats until an actor
        branches the tag on; ``counts`` gives each segment's steps
        (``motion_steps``). ``glow``: its colours fade to this one the farther
        a key takes ``shape`` (points of what moves) from the first (fully at
        the farthest); ``still``: it does only that, staying where it is."""
        expect(self.group < 0, "moving blocks do not nest")
        expect(1 < len(keys) <= 0x100, "a mover has 2..256 keys")
        expect(all(0 <= a < len(keys) and 0 <= b < len(keys) for a, b, _ in segments), "key index")
        self.group = len(self.movers)
        expect(all(0 <= n < len(segments) for n in halts), "halts: segment index")
        expect(all(0 <= n < len(segments) for n in holds), "holds: segment index")
        self.movers.append(
            _Mover(
                list(keys),
                list(segments),
                tag,
                frozenset(halts),
                frozenset(holds),
                counts,
                glow,
                shape,
                still,
            )
        )
        try:
            yield
        finally:
            self.group = -1

    def animated_texture(self, frames: list[geom_textures.Image], delay: int = 8) -> int:
        """A world texture that cycles through ``frames`` (``delay`` ticks each,
        a texture-frames animation copying each frame's records over it);
        returns the texture to put on faces (the first frame)."""
        expect(1 < len(frames) < 0x100, "an animated texture has 2..255 frames")
        expect(0 < delay < 0x40, f"animated texture delay {delay}: 1..63 ticks")
        ids = [self.texture(img) for img in frames]
        steps = [
            archive.Step(delay << 2, (k + 1) % len(ids), 0, value=t) for k, t in enumerate(ids)
        ]
        head = archive.AnimHead(0, 0, 0, delay)
        self.anims.setdefault("texture_frames", []).append(
            archive.TextureFrames(head, ids[0], steps)
        )
        return ids[0]

    def portal(
        self,
        ring: list[Vec3],
        normal: Vec3,
        level_id: int,
        through: tuple[Vec3, Vec3],
        sky_color: Rgb = (96, 128, 192),
        dest_yaw: int = 0,
    ) -> int:
        """A portal to level ``level_id``: its ring of points, the ring plane's
        normal (4096 long), the destination's sky (a background colour, under a
        dome of it, unless ``destination_skies`` has the destination's) and a
        portal-guide actor (type 398) that flies the player along ``through``, two
        points either side of the ring. The guide wakes when the player touches the
        portal's trigger region and starts the level load once the camera
        touches it too, so the region must be on surfaces both pass through
        (the ring's plane). Returns that region's ground code."""
        expect(level_id in LEVEL_IDS, f"no level {level_id}")
        state = struct.pack("<6i", 0, 0, 0, 0, 0, dest_yaw) + struct.pack("<i", -1)
        path = struct.pack("<BB4xh", 2, 1, 1)  # count, index, step direction
        path += b"".join(struct.pack("<4i", *p, 0) for p in through)
        mx, my, mz = (sum(p[k] for p in through) // 2 for k in range(3))
        guide = self.actor(
            PORTAL_GUIDE, (mx, my, mz), state + path, {0: len(state)},
            render_list=0x20, update_dist=16, cull_radius=0, frame_rate=0, sound_range=16,
        )  # fmt: skip
        # the transition waits on drawing the destination sky: it needs chunks
        self.portals.append(bundle.Portal(list(ring), normal, -1, guide, level_id, _sky(sky_color)))
        return self.trigger(TRIGGER_PORTAL, level_id, len(self.portals) - 1)

    def sky_mesh(self, name: str, tris: list[geom_sky.SkyTri]) -> None:
        """Modelled sky: ``tris`` (directions from the camera, with colours) drawn
        round the camera over the sky meshes before it (and the dome)."""
        mesh = geom_sky.SkyMesh(name, tris)
        geom_sky.on_sphere(mesh)  # its errors now, naming it
        self.sky_meshes.append(mesh)

    def built_sky(self) -> sky.Sky:
        """The sky section ``build`` gives the level."""
        return _sky(self.sky_color, self.sky_dome, self.sky_meshes)

    @property
    def has_sky_chunks(self) -> bool:
        """Whether the sky is drawn with chunks (a dome or modelled), as a level
        another one leads to needs: a level transition waits on drawing them."""
        return self.sky_dome or any(m.tris for m in self.sky_meshes)

    def vis_zone(self, zone: int, sees: list[int]) -> None:
        """Geometry added from now on is in visibility zone ``zone``: while the
        camera stands over its ground, only the zones in ``sees`` are drawn.
        A level without zones is one zone seeing itself (``split_chunks``)."""
        expect(0 <= zone < 0xFF and all(0 <= z < 0xFF for z in sees), "vis zone id")
        self.zone = zone
        self.zone_sees[zone] = list(sees)

    def floor(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        z: int,
        texture: int,
        colors: tuple[Rgb, Rgb] = ((112, 112, 112), (144, 144, 144)),
        step: int = geom_collision.CELL // 2,
    ) -> None:
        """A flat floor at height ``z``, tiled ``step`` units square in a checker
        of vertex colours."""
        self.surface(x0, y0, x1, y1, lambda x, y: z, texture, colors, step)

    def surface(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        height: Callable[[int, int], int],
        texture: int,
        colors: tuple[Rgb, Rgb] = ((112, 112, 112), (144, 144, 144)),
        step: int = geom_collision.CELL // 2,
        ground_code: int | None = None,
    ) -> None:
        """Ground over the rectangle at ``height(x, y)`` (sampled at the tile
        corners: slopes, ramps, hills), facing up, tiled ``step`` square."""
        for q in geom_collision.grid_quads(x0, y0, x1, y1, 0, step):
            a, b, c, d = ((x, y, height(x, y)) for x, y, _ in q)
            color = colors[(a[0] // step + a[1] // step) % 2]
            self.quad((a, b, c, d), texture, color, ground_code=ground_code)

    def ramp(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        z0: int,
        z1: int,
        texture: int,
        along_y: bool = False,
        step: int = geom_collision.CELL // 2,
    ) -> None:
        """A plane rising from ``z0`` at x0 (y0 with ``along_y``) to ``z1`` at x1 (y1)."""

        def height(x: int, y: int) -> int:
            t = (y - y0) / (y1 - y0) if along_y else (x - x0) / (x1 - x0)
            return round(z0 + (z1 - z0) * t)

        self.surface(x0, y0, x1, y1, height, texture, step=step)

    def wall(
        self,
        p0: tuple[int, int],
        p1: tuple[int, int],
        z0: int,
        z1: int,
        texture: int,
        color: Rgb = (160, 140, 120),
        step: int = geom_collision.CELL // 2,
    ) -> None:
        """A vertical wall from ``p0`` to ``p1`` (x, y) between heights ``z0`` and
        ``z1``, facing right of the direction p0 -> p1 seen from above; tiled so
        no triangle is wider or taller than the collision format allows."""
        (ax, ay), (bx, by) = p0, p1
        length = max(abs(bx - ax), abs(by - ay))
        n = max(1, -(-length // step))
        for i in range(n):
            u0, u1 = ax + (bx - ax) * i // n, ax + (bx - ax) * (i + 1) // n
            v0, v1 = ay + (by - ay) * i // n, ay + (by - ay) * (i + 1) // n
            for z in range(z0, z1, step):
                ze = min(z + step, z1)
                self.quad(((u0, v0, z), (u1, v1, z), (u1, v1, ze), (u0, v0, ze)), texture, color)

    def box(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        z0: int,
        z1: int,
        texture: int,
        top: Rgb = (150, 170, 150),
        side: Rgb = (110, 120, 110),
    ) -> None:
        """A solid block (a ledge, platform or pillar): its top at ``z1`` and four
        outward-facing sides down to ``z0``."""
        self.floor(x0, y0, x1, y1, z1, texture, (top, top))
        self.wall((x0, y0), (x1, y0), z0, z1, texture, side)
        self.wall((x1, y0), (x1, y1), z0, z1, texture, side)
        self.wall((x1, y1), (x0, y1), z0, z1, texture, side)
        self.wall((x0, y1), (x0, y0), z0, z1, texture, side)

    def spawn_on(self, x: int, y: int, floor_z: int, yaw: int = 0) -> None:
        """The player starts standing at (x, y) on a floor at ``floor_z``."""
        self.spawn = archive.Spawn((x, y, floor_z + PLAYER_RADIUS), yaw)

    def spawn_flying(self, x: int, y: int, z: int, yaw: int = 0) -> None:
        """In a flight level: the player starts flying with their centre at
        (x, y, z) (the game drops them FLIGHT_DROP below the spawn point)."""
        self.spawn = archive.Spawn((x, y, z + FLIGHT_DROP), yaw)

    def spawn_at(self, x: int, y: int, z: int, yaw: int = 0) -> archive.Spawn:
        """The spawn point at (x, y, z) in this level: standing there, or flying."""
        up = FLIGHT_DROP if self.level_id in game.FLIGHT_LEVELS else PLAYER_RADIUS
        return archive.Spawn((x, y, z + up), yaw)

    def split_chunks(
        self,
        faces: list[geom_chunks.Face] | None = None,
        groups: list[tuple[int, int]] | None = None,
    ) -> tuple[list[world_chunks.WorldChunk], world_tables.VisZones, dict[int, list[int]]]:
        """World chunks of ``faces`` (default: the level's) in their ``groups``
        (default: the level's), built per vis zone and animation group (no
        chunk spans two), the zone lists, and each mover's chunk indices."""
        faces_ = self.faces if faces is None else faces
        groups_ = self.face_groups if groups is None else groups
        # a level without zones is one zone seeing itself: while the camera is
        # over ground in a zone the engine draws twice as far (SetupFrameOT:
        # 0x28000 world units, not 0x14000)
        zone_sees = self.zone_sees or {0: [0]}
        zones = sorted(zone_sees)
        expect(zones == list(range(len(zones))), "vis zones must be numbered 0..n-1")
        unknown = sorted({z for sees in zone_sees.values() for z in sees} - set(zones))
        expect(not unknown, f"vis zones {unknown} are seen but never declared")
        keys = sorted(set(groups_))
        by_key = {k: [f for f, g in zip(faces_, groups_, strict=True) if g == k] for k in keys}
        # small chunks whose far mesh is the whole detail mesh, if they fit the
        # chunk limit; else the far meshes are simplified (faces drop out far off)
        try:
            built_by = {k: geom_chunks.build_chunks(by_key[k], lossless=True) for k in keys}
        except FormatError:  # one group alone needs over 255 lossless chunks
            built_by = {}
        if not built_by or sum(len(b) for b in built_by.values()) > geom_chunks.MAX_CHUNKS:
            built_by = {k: geom_chunks.build_chunks(by_key[k]) for k in keys}
        chunks: list[world_chunks.WorldChunk] = []
        owned: dict[int, list[int]] = {z: [] for z in zones}
        movers: dict[int, list[int]] = {}
        anim_group: list[int] = []  # per chunk: its mover, -1 for still geometry
        for key in keys:
            built = built_by[key]
            ids = list(range(len(chunks), len(chunks) + len(built)))
            owned[key[0]] += ids
            if key[1] >= 0:
                movers.setdefault(key[1], []).extend(ids)
            chunks += built
            # what only glows stays put, so it links to the still geometry round it
            still = key[1] >= 0 and self.movers[key[1]].still
            anim_group += [-1 if still else key[1]] * len(built)
        expect(len(chunks) <= geom_chunks.MAX_CHUNKS, f"{len(chunks)} world chunks")
        unlinked = geom_chunks.link_faces(chunks, anim_group)
        if unlinked:
            print(
                f"indigo: {unlinked} world face edges left unlinked (they may crack when "
                f"subdivided near the camera)",
                file=sys.stderr,
            )
        lists = [bytes(sorted({c for z in zone_sees[k] for c in owned[z]})) for k in zones]
        return chunks, world_tables.VisZones(lists, [b""] * len(zones)), movers

    def _mover_anims(
        self,
        chunks: list[world_chunks.WorldChunk],
        tris: list[CollisionTri],
        movers: dict[int, list[int]],
        anims: dict[str, list[archive.WorldAnim]],
    ) -> dict[int, list[geom_collision.Tri]]:
        """Add each mover's keyframe animations to ``anims`` (rebasing its
        chunks so every key fits); returns the other collision poses of its
        triangles (for the cell index)."""
        poses: dict[int, list[geom_collision.Tri]] = {}
        index = {id(t): k for k, t in enumerate(tris)}
        for n, mv in enumerate(self.movers):
            steps, head = mv.steps(), mv.head()
            for c in movers.get(n, []):
                if mv.glow is not None:
                    near, far = geom_chunks.glowing(chunks[c], mv.glow, mv.weights())
                    for kind, colors in (("detail_colors", near), ("lod_colors", far)):
                        anims.setdefault(kind, []).append(
                            archive.MeshKeyframes(head, c, steps, colors)
                        )
                if mv.still:
                    continue
                detail, lod = geom_chunks.keyed(
                    chunks[c], [lambda p, m=m: transform(m, p) for m in mv.keys]
                )
                anims.setdefault("detail_verts", []).append(
                    archive.MeshKeyframes(head, c, steps, detail)
                )
                anims.setdefault("lod_verts", []).append(archive.MeshKeyframes(head, c, steps, lod))
            if not mv.tris:
                continue
            own = sorted(mv.tris, key=lambda t: index[id(t)])
            ks = [index[id(t)] for t in own]
            expect(ks == list(range(ks[0], ks[0] + len(ks))), "mover triangles not contiguous")
            per_tri = []
            for t in own:
                a, b, c_ = t.verts
                moved = [
                    (_round(transform(m, a)), _round(transform(m, b)), _round(transform(m, c_)))
                    for m in mv.keys
                ]
                per_tri.append(geom_collision.morph_tris(moved, t.flags))
            keys = [
                [(tri_poses[j], t.flags) for tri_poses, t in zip(per_tri, own, strict=True)]
                for j in range(len(mv.keys))
            ]
            anims.setdefault("collision_morphs", []).append(
                archive.CollisionMorph(head, ks[0], steps, keys)
            )
            for k, shown in zip(
                ks, _shown_poses([[v for v, _ in key] for key in keys], steps), strict=True
            ):
                poses[k] = shown
        return poses

    def _ordered_tris(self) -> list[CollisionTri]:
        """The collision triangles, ground-coded ones first (the codes are a
        prefix table), each mover's still contiguous (a collision morph
        rewrites a run): a mover with both kinds straddles the boundary, its
        coded triangles last in the prefix and its plain ones first after it,
        so only one mover can mix them."""
        mixed = [mv for mv in self.movers if len({t.ground_code is None for t in mv.tris}) > 1]
        expect(
            len(mixed) <= 1,
            f"{len(mixed)} moving objects mix ground-coded and plain triangles: at most one can",
        )
        straddle = {id(t) for t in mixed[0].tris} if mixed else set()

        def key(t: CollisionTri) -> tuple[bool, bool]:
            plain = t.ground_code is None
            return plain, (id(t) in straddle) != plain

        return sorted(self.tris, key=key)

    def build(self) -> Built:
        """The level's data slot and ``pete``."""
        expect(bool(self.faces and self.tris), "a level needs some geometry")
        self._check_spawn()
        self._check_cutscenes()
        self._check_flight_bounds()
        actors, heap, flight_models = self._flight()
        engine = _engine_textures(self.engine_textures)
        n = len(engine)
        from indigo import player_asset  # it imports the glTF importer, which imports us

        counts = list(game.PLAYER_ANIM_FRAMES)
        player_model = player_asset.load(game.PLAYER_ANIM_FRAMES)
        skin = player_model.texture if player_model else None
        room = uvbake.WORLD_TEXTURES - len(self.images)
        assigned = uvbake.assign(self.uv_faces, room)
        # statues sharing a wisp asset share its (cached) texture: pack it once
        rescue_textures = list(
            {id(r.texture): r.texture for r in self.rescues if r.texture is not None}.values()
        )
        models_, model_textures = self._with_engine_models()
        models_ |= flight_models
        sheen = [_sheen_map()] if any(map(_has_sheen, models_.values())) else []
        self._check_texture_budget(
            n, skin, model_textures, len(assigned.records), rescue_textures, sheen
        )
        faces, groups = self._quads(self._uv_faces(assigned), assigned)
        records = [uvbake.bake(self.sources[r.source], r) for r in assigned.records]
        faces = _far_colors(faces, self.images + [tile for _, tile in records])
        # the engine's textures first, then the player's skin: they land in the same
        # VRAM spot in every level, which ``pete`` (shared by all of them) needs;
        # then the models', then the world's
        big = sorted(model_textures)
        packed = geom_textures.pack(
            list(engine.values()) + self.images,
            ([skin] if skin else []) + sheen + [model_textures[k] for k in big] + rescue_textures,
            lead=n,
            records=records,
            vram_rows=self.vram_rows,
        )
        placed_big = packed.big[1:] if skin else packed.big
        sheen_at = placed_big[: len(sheen)]
        placed_big = placed_big[len(sheen) :]
        placed = dict(zip(big, placed_big[: len(big)], strict=True))
        rescue_placed = {
            id(img): p for img, p in zip(rescue_textures, placed_big[len(big) :], strict=True)
        }
        recs = dict(zip(engine, packed.textures[:n], strict=True))

        def pair(name: str, abr: int = 0) -> tuple[int, int]:
            p = recs[name].lod[0]
            return _words(UvPair(p.u0, p.v0, p.clut, p.u1, p.v1, p.tpage | abr))

        # a particle's frame is the whole 32 x 32 rectangle (a world record keeps
        # only its top row: v1 = v0) on a plain tpage
        p = recs["particle"].lod[0]
        particle = _signed(_words(UvPair(p.u0, p.v0, p.clut, p.u1, p.v0 + 31, p.tpage & 0xFF)))
        sprite = pair("sprite")
        flame = pair("flame", ABR_ADD)
        tex = archive.TexWords(
            (*flame, *flame),
            pair("shadow", ABR_SUB),
            [sprite] * 10,
            _sheen_words(sheen_at[0]) if sheen_at else pair("sprite", ABR_ADD),
        )
        chunks, vis, mover_chunks = self.split_chunks(faces, groups)
        sky_ = self.built_sky()
        # every zone sees the whole sky
        vis.sky_zones = [bytes(range(len(sky_.chunks)))] * len(vis.zones)
        tris = self._ordered_tris()
        anims = {k: list(v) for k, v in self.anims.items()}
        poses = self._mover_anims(chunks, tris, mover_chunks, anims)
        arc = archive.Archive(
            self.spawn,
            tex,
            {k: v for k, v in anims.items() if v},
            actors,
            POOL_RESERVE,
            archive.StateHeap(heap, [p for p, _ in self.pointers], [a for _, a in self.pointers]),
            act_groups := _activation_groups(actors),
            list(range(len(act_groups))),
        )
        world = bundle.WorldBundle(
            packed.textures[n:],
            chunks,
            # ground-coded triangles first (the codes are a prefix table)
            geom_collision.collision(tris, poses),
            sky_,
            vis_zones=vis,
            triggers=list(self.triggers),
            sample_bank=_sounds(),
            portals=[
                replace(p, sky=self.destination_skies.get(p.level_id, p.sky)) for p in self.portals
            ],
            # every particle effect's texture (a record whose table entry is
            # missing draws from whatever sits at address 0, which can crash)
            emit_textures=[world_tables.EmitTexture(k, [particle]) for k in range(EMIT_EFFECTS)],
        )
        stream = level.StreamedModel(0, _empty_stream())
        models = [stream] + [
            level.StreamedModel(
                k, _point_faces(m, placed[k]) if isinstance(m, model.Model) and k in placed else m
            )
            for k, m in sorted(models_.items())
        ]
        if skin is not None:
            p = packed.big[0]
            at = (p.clut, p.tpage & ~geom_textures.TPAGE_FLAGS, p.u0, p.v0)
        else:
            r = recs["player"].lod[0]
            at = (r.clut, r.tpage & ~geom_textures.TPAGE_FLAGS, r.u0, r.v0)
        kinds = [actor_kinds.KINDS[t] for t in {a.type for a in actors} & set(actor_kinds.KINDS)]
        for t in sorted({k.stand_in for k in kinds if k.stand_in is not None}):
            if t not in models_:
                models.append(level.StreamedModel(t, _stand_in(player_model, at)))
        chunks_ = []
        if self.rescues:
            stand_in = _stand_in(player_model, at)
            for r in self.rescues:
                m = r.wisp
                if r.texture is not None:
                    m = _point_faces(m, rescue_placed[id(r.texture)])
                chunks_.append(dragon.DragonRescue(r.voice, m, stand_in, r.camera))
        data_ext = _data_ext(models, chunks_)
        slot = level.LevelSlot(packed.pages, world, data_ext, arc, dragon_chunks=chunks_)
        if player_model is None:
            player = geom_player.resident_model(_face_texture(recs["player"].lod[0]), counts)
        else:
            player = player_asset.resident_model(player_model, *at)
        built_pete = _pete(player)
        size = len(pete.encode(built_pete))
        if size > PETE_MAX:
            frames = len(player_model.poses) if player_model else sum(counts)
            raise FormatError(
                f"pete is {size} bytes, over the disc's {PETE_MAX}: the player has {frames} "
                "distinct frames; animate fewer actions, or use fewer vertices"
            )
        return Built(self.level_id, slot, built_pete)

    def _flight(self) -> tuple[list[archive.Actor], bytes, dict[int, model.SimpleModel]]:
        """The level's actors and state heap, and in a flight level
        (``game.FLIGHT_LEVELS``) the flight HUD's part: each flight target's
        class (one per target type, in ``actor_kinds.KINDS``' order, at most
        FLIGHT_CLASSES of FLIGHT_CLASS_TARGETS each), the HUD controller
        (its clock starting at ``flight_time``, the classes' tally icons) and
        the simple models it and the targets spawn (``FLIGHT_SIMPLE``)."""
        from indigo import resident_assets  # it imports the glTF importer, which imports us

        actors, heap = list(self.actors), bytearray(self.heap)
        tallied = [
            (a, k)
            for a in actors
            if (k := actor_kinds.KINDS.get(a.type)) is not None and k.tally is not None
        ]
        if self.level_id not in game.FLIGHT_LEVELS:
            expect(not tallied, f"flight targets in level {self.level_id}, not a flight level")
            return actors, bytes(heap), {}
        expect(1 <= self.flight_time <= FLIGHT_TIME_MAX,
               f"flight time {self.flight_time}: 1..{FLIGHT_TIME_MAX} seconds")  # fmt: skip
        # one class per target type, in KINDS' order (ring, target, chest, flame target)
        order = list(actor_kinds.KINDS)
        classes = sorted({a.type for a, _ in tallied}, key=order.index)
        for a, kind in tallied:
            struct.pack_into("<i", heap, a.state + (kind.tally or 0), classes.index(a.type))
        expect(len(classes) <= actor_kinds.FLIGHT_CLASSES,
               f"flight target types {classes}: the HUD tallies at most "
               f"{actor_kinds.FLIGHT_CLASSES}")  # fmt: skip
        for t in classes:
            n = sum(a.type == t for a, _ in tallied)
            expect(n <= actor_kinds.FLIGHT_CLASS_TARGETS,
                   f"{n} flight targets of type {t}: a class holds at most "
                   f"{actor_kinds.FLIGHT_CLASS_TARGETS}")  # fmt: skip
        icons = [actor_kinds.KINDS[t].icon or 0 for t in classes] or [FLIGHT_DEFAULT_ICON]
        # classes the level leaves empty show (hidden) the first class's icon
        icons += [icons[0]] * (actor_kinds.FLIGHT_CLASSES - len(icons))
        hud = bytearray(HUD_STATE)
        struct.pack_into("<i", hud, 0, self.flight_time * actor_kinds.TICKS_PER_SECOND)
        struct.pack_into("<4i", hud, HUD_TYPES, *icons)
        struct.pack_into("<4i", hud, HUD_TINTS, *actor_kinds.FLIGHT_TINTS)
        actors.append(
            archive.Actor(
                actor_kinds.FLIGHT_HUD,
                self.spawn.pos,
                len(heap),
                bytes_={**ACTOR_DEFAULTS, "render_list": 0x20, "cull_radius": 0, "update_dist": 16},
            )
        )
        heap += hud
        slots = sorted(set(icons)) + [actor_kinds.TIME_BONUS + k for k in range(3)]
        slots.append(actor_kinds.GLYPH_CARET)
        simple = {s: resident_assets.load_asset(actor_kinds.FLIGHT_SIMPLE[s]) for s in slots}
        return actors, bytes(heap), simple

    def _check_flight_bounds(self) -> None:
        """In a flight level the spawn point and every actor lie inside the
        world's flight bounds (``game.FLIGHT_BOUNDS``): past them the flying
        player is steered back."""
        if self.level_id not in game.FLIGHT_LEVELS:
            return
        cx, cy, r = game.FLIGHT_BOUNDS[self.level_id]
        for what, p in [("the spawn point", self.spawn.pos)] + [
            (f"actor {k} (type {a.type})", a.pos) for k, a in enumerate(self.actors)
        ]:
            d = math.hypot(p[0] - cx, p[1] - cy)
            expect(d <= r,
                   f"{what} at {p} is {round(d)} units across from flight level "
                   f"{self.level_id}'s centre ({cx}, {cy}); the player is steered back past "
                   f"{r}: move it in (a scene's `indigo_origin`)")  # fmt: skip

    def _with_engine_models(
        self,
    ) -> tuple[dict[int, model.AnyModel], dict[int, geom_textures.Image]]:
        """The level's models and their textures, plus the models of what the
        engine spawns in any level (``actor_kinds.ENGINE_MODELS``: the companion,
        and a death drop's roll) where the level names none of its own."""
        from indigo import model_assets  # it imports the glTF importer, which imports us

        models: dict[int, model.AnyModel] = dict(self.models)
        textures = dict(self.model_textures)
        for slot, asset in actor_kinds.ENGINE_MODELS.items():
            if slot not in models:
                baked = model_assets.default(asset)
                models[slot] = baked.model
                if baked.texture is not None:
                    textures[slot] = baked.texture
        return models, textures

    def _uv_faces(self, assigned: uvbake.Assigned) -> list[geom_chunks.Face]:
        """The level's faces with the UV-mapped ones pointed at their baked
        records (texture, rotation, corner order turned as ``assign`` says)."""
        faces = list(self.faces)
        base = len(self.images)
        for k, (rec, rot, turn) in assigned.faces.items():
            f = faces[k]
            verts, colors = list(f.verts), list(f.colors)
            faces[k] = replace(
                f,
                verts=verts[turn:] + verts[:turn],
                colors=colors[turn:] + colors[:turn],
                texture=base + rec,
                rotation=rot,
            )
        return faces

    def _quads(
        self, faces: list[geom_chunks.Face], assigned: uvbake.Assigned
    ) -> tuple[list[geom_chunks.Face], list[tuple[int, int]]]:
        """``faces`` (``_uv_faces``) with each record's two halves joined into
        one quad where they meet on the diagonal (T (1, 0) to (0, 1)) with the
        same colours there, flags and group, and the faces' groups. A quad
        covers all of T, so it draws the same texels in half the face slots;
        the renderer splits it on that diagonal, as the triangles were."""
        uppers: dict[tuple, list[int]] = {}
        for k, (_, rot, _) in assigned.faces.items():
            f = faces[k]
            if rot == 2:
                key = (f.texture, f.verts[2], f.verts[1], f.colors[2], f.colors[1], f.flags)
                uppers.setdefault((*key, self.face_groups[k]), []).append(k)
        out = list(faces)
        gone: set[int] = set()
        for k, (_, rot, _) in assigned.faces.items():
            f = faces[k]
            if rot != 0:
                continue
            key = (f.texture, f.verts[1], f.verts[2], f.colors[1], f.colors[2], f.flags)
            if not (match := uppers.get((*key, self.face_groups[k]))):
                continue
            j = match.pop()
            gone.add(j)
            # strip order: triangles (0, 1, 2) and (1, 2, 3), corner 3 at T (1, 1)
            u = faces[j]
            out[k] = replace(f, verts=[*f.verts, u.verts[0]], colors=[*f.colors, u.colors[0]])
        keep = [k for k in range(len(out)) if k not in gone]
        return [out[k] for k in keep], [self.face_groups[k] for k in keep]

    def _check_spawn(self) -> None:
        """The spawn floor (a flight level's: where the player starts flying) is at or
        above the host's death plane: below it the player never lands, falling in
        place at the spawn point."""
        flight = self.level_id in game.FLIGHT_LEVELS
        what = "flying start" if flight else "spawn floor"
        floor = self.spawn.pos[2] - (FLIGHT_DROP if flight else PLAYER_RADIUS)
        plane = game.death_plane(self.level_id)
        expect(
            floor >= plane,
            f"the {what} is at z {floor}, below host level {self.level_id}'s death "
            f"plane at {plane}: raise the level (a scene's `indigo_origin` z) above it",
        )

    def _check_cutscenes(self) -> None:
        """Every cutscene a statue may play exists, the host's rewrites
        (``rescue.played``) included: a missing one streams in nothing."""
        for a in self.actors:
            if a.type != WISP_STATUE:
                continue
            expect(
                a.state + rescue.STATE_BYTES <= len(self.heap),
                f"wisp statue at {a.pos}: state under {rescue.STATE_BYTES:#x} bytes",
            )
            (cutscene,) = struct.unpack_from("<i", self.heap, a.state + rescue.CUTSCENE_AT)
            had = "none" if cutscene == rescue.NONE else f"cutscene {cutscene}"
            for k in sorted(rescue.played(self.level_id, cutscene)):
                expect(k < len(self.rescues),
                       f"level {self.level_id} plays wisp cutscene {k} at a statue with "
                       f"{had}, but has {len(self.rescues)}; add cutscene statues")  # fmt: skip

    def _check_texture_budget(
        self,
        engine: int,
        skin: geom_textures.Image | None,
        model_textures: dict[int, geom_textures.Image],
        records: int = 0,
        rescues: list[geom_textures.Image] | None = None,
        sheen: Sequence[geom_textures.Image] = (),
    ) -> None:
        """Fail, naming the biggest users, when the textures overflow the pages
        or the world texture table (7-bit indices)."""
        world = len(self.images) + records
        if world > uvbake.WORLD_TEXTURES:
            raise FormatError(
                f"textures: {world} world textures, at most {uvbake.WORLD_TEXTURES} "
                f"({len(self.images)} whole-face, {records} UV-baked records of "
                f"{len(self.uv_faces)} UV-mapped triangles): reuse UV layouts (tiling "
                "faces with matching UVs share records) or use fewer textures"
            )
        rescues = rescues or []
        models = len(model_textures) + (skin is not None) + len(rescues) + len(sheen)
        slots = geom_textures.capacity(engine + world, models, self.vram_rows)
        users = [("engine", engine), ("world tiles", len(self.images))]
        if records:
            users.append(("UV-baked records", geom_textures.RECORD_SLOTS * records))
        if skin is not None:
            users.append(("the player's skin", math.prod(geom_textures.slots_for(skin))))
        users += [("the sheen map", math.prod(geom_textures.slots_for(img))) for img in sheen]
        users += [
            (f"model {k}", a * d)
            for k, img in sorted(model_textures.items())
            for a, d in [geom_textures.slots_for(img)]
        ]
        users += [
            (f"wisp texture {k}", math.prod(geom_textures.slots_for(img)))
            for k, img in enumerate(rescues)
        ]
        need = sum(n for _, n in users)
        if need > slots:
            top = ", ".join(f"{k} {n}" for k, n in sorted(users, key=lambda u: -u[1])[:4])
            raise FormatError(f"textures: {need} slots needed, {slots} free: {top}")


def _data_ext(
    models: list[level.StreamedModel], chunks: list[dragon.DragonRescue]
) -> level.DataExt:
    """The data-ext chunk, laid out for wisp cutscenes: a cutscene streams
    in over the start of the chunk, up to the statue's model (actor type
    WISP_STATUE; the game reloads the rest afterwards), so the statue's
    model and its shards' come last, far enough in (leading zeros) for the
    largest cutscene to fit before them in one read."""
    order = list(range(len(models)))
    if not chunks:
        return level.DataExt(models, order)
    last = [k for k, m in enumerate(models) if m.mesh_slot in (WISP_STATUE, STATUE_SHARD)]
    order = [k for k in order if k not in last] + sorted(last, key=lambda k: models[k].mesh_slot)
    statues = [k for k in last if models[k].mesh_slot == WISP_STATUE]
    expect(len(statues) == 1, "wisp cutscenes without a wisp statue's model")
    statue = statues[0]
    before = sum(len(level.encode_streamed(models[k])) for k in order[: order.index(statue)])
    need = max(len(pad_to(dragon.encode(c), SECTOR)) for c in chunks)
    return level.DataExt(models, order, max(0, need - before + 3) & ~3)


def _stand_in(player: PlayerModel | None, at: tuple[int, int, int, int]) -> model.Model:
    """The player's stand-in in a wisp cutscene: the player's idle animation
    (a crude box without a player asset)."""
    if player is None:
        return geom_models.box_actor([2], (0x50, 0x40, 0x2C0), ((200, 120, 40), (160, 90, 30)), 0)
    poses = [player.poses[k] for k in player.frames[0]]  # SPYRO_ANIMID_IDLE
    return rescue.stand_in(player.faces, player.colors, poses, at)


def _point_faces(m: model.Model, p: geom_textures.Placed) -> model.Model:
    """``m`` with its textured faces' texel UVs moved onto its packed texture
    (model faces carry a plain tpage, without the world records' bit 15)."""
    tpage = p.tpage & ~geom_textures.TPAGE_FLAGS

    def face(f: mesh.Face) -> mesh.Face:
        if f.texture is None or f.flags & mesh.FACE_SHEEN:
            return f
        uvs = tuple((p.u0 + u, p.v0 + v) for u, v in f.texture.uvs)
        return replace(f, texture=mesh.FaceTexture(p.clut, tpage, uvs))

    blocks = [
        model.FaceList([face(f) for f in b.faces]) if isinstance(b, model.FaceList) else b
        for b in m.blocks
    ]
    return replace(m, blocks=blocks)


def _far_colors(
    faces: list[geom_chunks.Face], textures: list[geom_textures.Image]
) -> list[geom_chunks.Face]:
    """``faces`` with their far colours: each colour times its texture's
    average, as the GPU modulates it (128 = as is). Far off a face fades to
    them and its chunk's LOD mesh draws them, untextured, so the switch to
    the textured mesh does not change its colour (the disc's levels do this)."""
    average = []
    for img in textures:
        n = len(img.pixels)
        average.append(tuple(sum(p[k] for p in img.pixels) / n for k in range(3)))
    out = []
    for f in faces:
        if not 0 <= f.texture < len(average):
            out.append(f)
            continue
        avg = average[f.texture]
        far = [tuple(min(255, round(c[k] * avg[k] / 128)) for k in range(3)) for c in f.colors]
        out.append(replace(f, far_colors=far))
    return out


def _sky(color: Rgb, dome: bool = True, meshes: list[geom_sky.SkyMesh] | None = None) -> sky.Sky:
    """The sky: background ``color``, under the generated ``dome`` (shaded from
    it) and modelled ``meshes``, drawn in that order."""
    r, g, b = color
    dome_ = [geom_sky.dome(color, _scale(color, 0.6), _scale(color, 0.35))] if dome else []
    return sky.Sky(b << 16 | g << 8 | r, geom_sky.chunks(dome_ + list(meshes or [])))


def _scale(c: Rgb, k: float) -> Rgb:
    r, g, b = (round(x * k) for x in c)
    return r, g, b


ENGINE_TEXTURES = ("player", "flame", "shadow", "sprite", "particle")
LEVEL_TEXTURES = ENGINE_TEXTURES[1:]  # a level may override these, not the player's skin


def _engine_textures(overrides: dict[str, Path]) -> dict[str, geom_textures.Image]:
    """Textures the engine draws besides the world's: the player's skin and the
    archive's texture words (flame, actor shadow, sprites) and the particles', from
    ``assets/textures/engine/<name>.png`` or the level's ``overrides``."""
    expect(not set(overrides) - set(LEVEL_TEXTURES), f"only {LEVEL_TEXTURES} are per level")
    base = assets.root() / "textures/engine"
    out = {k: geom_textures.load_png(overrides.get(k, base / f"{k}.png")) for k in ENGINE_TEXTURES}
    # particles draw unblended: their texture's black must be see-through
    out["particle"] = replace(out["particle"], clear=True)
    return out


def _sheen_map() -> geom_textures.Image:
    """What sheen faces (``mesh.FACE_SHEEN``) draw in: u is their vertices'
    heading (0..191, 128 a turn), v their pitch (4..124)."""
    path = assets.root() / "textures/engine/sheen.png"
    w, h, px = png.decode(path.read_bytes())
    expect((w, h) == SHEEN_SIZE, f"{path}: {w} x {h}, not {SHEEN_SIZE[0]} x {SHEEN_SIZE[1]}")
    return geom_textures.Image(w, h, [(p[0], p[1], p[2]) for p in px], corner=True)


def _has_sheen(m: model.AnyModel) -> bool:
    """Whether a face draws in the sheen map: a tinted one has the flag, but no texture words."""
    sheen = mesh.FACE_SHEEN | mesh.FACE_TEXTURED
    lists = [b for b in getattr(m, "blocks", []) if isinstance(b, model.FaceList)]
    return any(f.flags & sheen == sheen and len(f.verts) == 3 for b in lists for f in b.faces)


def _sheen_words(p: geom_textures.Placed) -> tuple[int, int]:
    """The archive's secondary actor words: the map's CLUT and page (its UVs unread)."""
    return p.clut << 16, (p.tpage & ~geom_textures.TPAGE_FLAGS | ABR_ADD) << 16


def _words(p: UvPair) -> tuple[int, int]:
    return p.clut << 16 | p.v0 << 8 | p.u0, p.tpage << 16 | p.v1 << 8 | p.u1


def _signed(words: tuple[int, int]) -> tuple[int, int]:
    a, b = (w - (1 << 32) if w & 0x80000000 else w for w in words)
    return a, b


def _face_texture(p: UvPair) -> mesh.FaceTexture:
    """A model face texture over a packed 32 x 32 texture (model faces carry a
    plain tpage, without the world records' bit 15)."""
    u0, v0 = p.u0, p.v0
    u1, v1 = u0 + geom_textures.TEX - 1, v0 + geom_textures.TEX - 1
    return mesh.FaceTexture(p.clut, p.tpage & 0x7FFF, ((u0, v0), (u1, v0), (u0, v1), (u1, v1)))


def _empty_stream() -> model.PlayerAnimStream:
    return model.PlayerAnimStream([])


def _activation_groups(actors: list[archive.Actor]) -> list[list[int]]:
    """The actor indices of each activation group, 0..n-1 (the original levels
    number theirs so, one pickup list each)."""
    groups: dict[int, list[int]] = {}
    for k, a in enumerate(actors):
        g = a.bytes_.get("group", NO_GROUP)
        if g != NO_GROUP:
            expect(g < ACTIVATION_GROUPS,
                   f"actor {k} (type {a.type}): group {g}; 0..{ACTIVATION_GROUPS - 1} or "
                   f"{NO_GROUP} (none)")  # fmt: skip
            groups.setdefault(g, []).append(k)
    n = len(groups)
    expect(sorted(groups) == list(range(n)),
           f"activation groups {sorted(groups)}: number them 0..{n - 1}")  # fmt: skip
    return [groups[g] for g in range(n)]


@cache
def _sound_samples() -> tuple[tuple[bytes, bool], ...]:
    """Each sound id's sample and whether it loops: the background sounds
    (``geom.ambience``), else a one-shot tone."""
    out = []
    for k in range(SOUNDS):
        make, loop = geom_ambience.VOICES.get(k, (None, False))
        pcm = make() if make else geom_samples.tone(220.0 * (1 + k % 12) / 2, 1024)
        out.append((geom_samples.adpcm(pcm, loop), loop))
    return tuple(out)


def _sounds() -> sample_bank.SampleBank:
    """SOUNDS samples, sound id k -> entry k (ids past them -> entry 0)."""
    ids = bytes(k if k < SOUNDS else 0 for k in range(sample_bank.SOUND_IDS))
    samples = [data for data, _ in _sound_samples()]
    entries = [
        sample_bank.SampleEntry(k, int(loop), 50, 1024, 0, 0, 0)
        for k, (_, loop) in enumerate(_sound_samples())
    ]
    return sample_bank.SampleBank(ids, entries, samples)


def _hue(k: int) -> Rgb:
    import colorsys

    r, g, b = colorsys.hsv_to_rgb((k * 0.381966) % 1.0, 0.6, 0.9)
    return int(r * 255), int(g * 255), int(b * 255)


def _pete(player: model.Model) -> pete.MeshDirectory:
    """The player and the resident models: from ``assets/models/resident``
    where a slot has an asset (``synth.resident_assets``), else octahedra."""
    from indigo import resident_assets  # it imports the glTF importer, which imports us

    models = [pete.ResidentModel(0, player)]
    for s in RESIDENT_SLOTS:
        m = resident_assets.load(s, s in RESIDENT_NORMALS)
        if m is None:
            radius = 60 if s in GEM_SLOTS else 40
            m = geom_models.octahedron(radius, _hue(s), 16, normals=s in RESIDENT_NORMALS)
        models.append(pete.ResidentModel(s, m))
    return pete.MeshDirectory(models)
