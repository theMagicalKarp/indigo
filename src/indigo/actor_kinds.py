"""What level data needs per actor type, so a scene can place one by type alone.

``KINDS[type]`` gives the record fields the type wants unless the scene says
otherwise, its model's animation count (the scene's model is padded to it
with rest poses), its state block, the model asset it draws with unless the
scene names one, the models of the actors its code spawns (shards, prizes),
the host levels whose overlay runs it and, for path actors, how a path
becomes its state block. Types not listed take only what the scene gives
(``state`` as hex bytes).
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass, field

Vec3 = tuple[int, int, int]
# path nodes (world units) -> state block, its pointer words (offset -> target)
PathState = Callable[[list[Vec3]], tuple[bytes, dict[int, int]]]

PATH_ENEMY = 114  # ACTOR_TYPE_PATH_ENEMY (level 10's overlay)
EXTRA_LIFE = 14  # ACTOR_TYPE_EXTRA_LIFE: the 1-up pickup
KEY = 173  # ACTOR_TYPE_KEY (its model is resident)
LOCKED_CHEST = 174  # ACTOR_TYPE_LOCKED_CHEST
WOOD_CHEST = 194  # ACTOR_TYPE_WOOD_CHEST: any hit breaks it
WOBBLE_CHEST = 195  # ACTOR_TYPE_WOBBLE_CHEST: only a charge breaks it
LIFE_CHEST = 421  # ACTOR_TYPE_LIFE_CHEST
WISP_STATUE = 0xFA  # ACTOR_TYPE_DRAGON_STATUE: a trapped wisp (``rescue``)
STATUE_SHARD = 0xFB  # ACTOR_TYPE_STATUE_SHARD: what a statue bursts into
GROUND_VALID = -0x80000000  # ACTOR_GROUND_VALID: settles onto the ground below at load
KILL_NEVER_RESPAWN = 0x7D  # ACTOR_KILL_GROUP_NEVER_RESPAWN: chests, keys
GEM_5, GEM_25 = 85, 87  # ACTOR_TYPE_GEM_5 / _25, as drop_kind

# the shards a breaking chest throws (ACTOR_TYPE_WOOD_CHEST_SHARD 255..257,
# ACTOR_TYPE_SPARKLE_SHARD 309 and ACTOR_TYPE_WOOD_SHARD 310..311,
# ACTOR_TYPE_LIFE_CHEST_SHARD 423..425), each drawn with a model the level carries
PLANK, CHIP = "actors/plank", "actors/chip"
WOOD_SHARDS = {255: PLANK, 256: PLANK, 257: CHIP}
SPARKLE_SHARDS = {309: CHIP, 310: PLANK, 311: PLANK}
LIFE_SHARDS = {423: PLANK, 424: PLANK, 425: CHIP}

# host level ids whose overlay has an UpdateActors arm for the type
_ALL = {w * 10 + k for w in range(1, 7) for k in range(6)} - {65}
_FLIGHT = {15, 25, 35, 45, 55, 65}
# the overlays with an ACTOR_TYPE_DRAGON_STATUE arm (open-spyro's src/overlays/level_<index>_*)
_STATUE_INDICES = (0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 24, 25,
                   26, 27, 28, 30, 31, 32)  # fmt: skip


def walker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """WalkerState (path, timer, tgtIdx = -1: no partner, heading, speeds)
    followed by its PathData (count, cur, pad, dir -1, 0x10-byte nodes)."""
    head = struct.pack("<6i", 0, 0, -1, 0, 0, 0)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0: len(head)}


@dataclass(frozen=True)
class Ref:
    """A state word holding another actor's index in the level's actor list:
    the actor the property ``prop`` names, or else the scene's only actor of
    type ``type``."""

    prop: str
    offset: int
    type: int
    doc: str


@dataclass(frozen=True)
class Kind:
    name: str
    anims: int  # model animations the type's code plays (0..anims-1)
    fields: dict[str, int] = field(default_factory=dict)
    path: PathState | None = None  # None: the type takes no path
    state: bytes = b""  # its state block (a path or the scene's ``state`` replace it)
    model: str | None = None  # the model asset it draws with unless the scene names one
    spawns: dict[int, str] = field(default_factory=dict)  # spawned type -> its model asset
    hosts: frozenset[int] | None = None  # host level ids that run it (None: unchecked)
    ref: Ref | None = None
    rescue: bool = False  # a wisp statue: its state and cutscene come from ``rescue``
    doc: str = ""  # what it does, for the README


def _chest(**fields: int) -> dict[str, int]:
    """A drawn (render_list 0x20, as InitActorRenderDefaults gives spawned
    actors), never-respawning object settled onto the ground."""
    return dict(kill_group=KILL_NEVER_RESPAWN, render_list=0x20, ground_code=GROUND_VALID, **fields)


KINDS: dict[int, Kind] = {
    EXTRA_LIFE: Kind(
        "extra life",
        anims=1,
        state=bytes(0x18),  # PickupState
        fields=_chest(tint_mode=0xC),  # TINT_EXTRA_LIFE
        model="actors/extra_life",
        doc="a 1-up lying here: touching it adds a life",
    ),
    PATH_ENEMY: Kind(
        "path enemy",
        anims=10,  # the PENEMY_* poses
        fields=dict(render_list=0x20, cull_radius=32, update_dist=96, ground_code=GROUND_VALID),
        path=walker_state,
        hosts=frozenset({10}),
        doc="walks its path; flame or charge it",
    ),
    KEY: Kind(
        "key",
        anims=0,  # a resident model (assets/models/resident/key)
        state=struct.pack("<hBB", 0, 0, 0xFF),  # KeyState: no glint attached
        fields=_chest(),
        hosts=frozenset(_ALL),
        doc="touched, the player carries it to the level's locked chest",
    ),
    LOCKED_CHEST: Kind(
        "locked chest",
        anims=1,
        state=bytes(0x18),  # LockedChestState
        fields=_chest(drop_kind=GEM_25),
        model="actors/locked_chest",
        spawns=SPARKLE_SHARDS,
        hosts=frozenset({11, 12, 20, 21, 23, 24, 30, 40, 43, 44, 52, 54, 61}),
        ref=Ref("key", 0, KEY, "a locked chest's key: the key actor's name"),
        doc="opens when the player walks up facing it carrying its key (a supercharge "
        "bursts it too); drops `drop_kind`",
    ),
    WOOD_CHEST: Kind(
        "flammable chest",
        anims=1,
        state=bytes(8),  # BreakState
        fields=_chest(drop_kind=GEM_5),
        model="actors/wood_chest",
        spawns=WOOD_SHARDS,
        hosts=frozenset(_ALL - _FLIGHT),
        doc="flame or charge breaks it; drops `drop_kind`",
    ),
    WOBBLE_CHEST: Kind(
        "metal chest",
        anims=1,
        state=bytes(0x18),  # WobbleState
        fields=_chest(drop_kind=GEM_5),
        model="actors/metal_chest",
        spawns=SPARKLE_SHARDS,
        hosts=frozenset(_ALL - _FLIGHT - {10, 12}),
        doc="flame only rattles it; a charge breaks it; drops `drop_kind`",
    ),
    WISP_STATUE: Kind(
        "wisp statue",
        anims=1,
        state=bytes(0x54),  # DragonStatueState (``rescue.Statue``)
        fields=dict(
            kill_group=KILL_NEVER_RESPAWN,
            render_list=0x20,
            cull_radius=32,
            update_dist=16,
            sound_range=9,
        ),  # fmt: skip
        model="actors/wisp_statue",
        spawns={STATUE_SHARD: "actors/statue_shard"},
        hosts=frozenset((k // 6 + 1) * 10 + k % 6 for k in _STATUE_INDICES),
        rescue=True,
        doc="touched, frees its wisp: a cutscene (below), and the rescue count goes up",
    ),
    LIFE_CHEST: Kind(
        "life chest",
        anims=2,  # LIFECHEST_CLOSED, LIFECHEST_OPEN
        state=bytes(0x18),  # LifeChestState
        fields=_chest(drop_kind=EXTRA_LIFE),
        model="actors/life_chest",
        spawns={**LIFE_SHARDS, 422: "actors/life_chest_rider", EXTRA_LIFE: "actors/extra_life"},
        hosts=frozenset(
            {
                10,
                11,
                12,
                13,
                20,
                21,
                22,
                23,
                30,
                31,
                33,
                40,
                41,
                42,
                43,
                44,
                50,
                51,
                52,
                53,
                54,
                61,
                62,
            }
        ),  # fmt: skip
        doc="lifts its lid now and then to show its 1-up; any hit breaks it and drops `drop_kind`",
    ),
}
