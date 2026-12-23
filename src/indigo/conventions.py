"""The Blender conventions: every custom property and object name a scene's
importer reads, declared once.

    role = conventions.ROLE.get(node.extras)      # the value, or its default
    conventions.by_scope(conventions.MATERIAL)    # every material property

The importer (``gltf_import``, ``model_assets``, ``player_asset``) reads its
keys, defaults and name fallbacks from here. ``update_readme`` writes the
reference tables into ``assets/README.md`` between ``<!-- BEGIN
conventions:<table> -->`` / ``<!-- END ... -->`` markers, leaving the prose
around them (``indigo docs``; a test fails while they are stale), and
``schema()`` is what ``indigo edit``'s Blender add-on validates against.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from indigo import actor_kinds, archive, game
from indigo.builder import (
    ACTOR_DEFAULTS,
    GEM_TYPES,
    HOST_LEVEL,
    LEVEL_TEXTURES,
    TRIGGER_CHARGE_HOLD,
    TRIGGER_DAMAGE,
    TRIGGER_HAZARD,
    TRIGGER_REBOUND,
    Level,
)
from indigo.geom import player as geom_player

Vec3 = tuple[int, int, int]

SCALE = 1024  # world units per metre
ORIGIN: Vec3 = (0x10000, 0x10000, 0x2000)  # where the glTF origin lands
PIT_DEPTH = 0x1C00  # the default origin's least height above the host's death plane


def origin_z(level_id: int) -> int:
    """The default origin's height in host ``level_id``: ORIGIN's, or PIT_DEPTH
    above the death plane where that is higher (the player only lands above it)."""
    return max(ORIGIN[2], game.death_plane(level_id) + PIT_DEPTH)


def origin_xy(level_id: int) -> tuple[int, int]:
    """The default origin's x and y in host ``level_id``: ORIGIN's, or a
    flight level's flight bounds' centre (the flying player is kept near it)."""
    if level_id in game.FLIGHT_BOUNDS:
        cx, cy, _ = game.FLIGHT_BOUNDS[level_id]
        return cx, cy
    return ORIGIN[0], ORIGIN[1]


SCENE, OBJECT, ACTOR, MATERIAL = "scene", "object", "actor", "material"
SCOPES = (SCENE, OBJECT, ACTOR, MATERIAL)


@dataclass(frozen=True)
class Prop:
    """One custom property. ``type`` is as the README shows it: ``int``,
    ``float``, ``string``, ``bool``, ``int[3]`` (a 3-long array), ``int[]``
    (an array) or ``names`` (a list of names or one comma-separated string)."""

    scope: str
    key: str
    type: str
    doc: str
    default: Any = None  # what an absent property means (None: nothing, or required)
    values: tuple = ()  # the allowed values (empty: any of the type)
    fallback: str = ""  # what stands in for it when absent, for the docs

    def get(self, extras: Mapping[str, Any]) -> Any:
        return extras.get(self.key, self.default)


# ---- objects ---------------------------------------------------------------------


@dataclass(frozen=True)
class Role:
    """A value of an object's ``indigo`` property, and the names that imply it
    (case-insensitive, Blender's ``.001`` suffixes ignored)."""

    value: str | None  # None: no role, plain world geometry
    mesh: bool  # a mesh object (else an empty)
    becomes: str
    prefixes: tuple[str, ...] = ()
    suffixes: tuple[str, ...] = ()
    other: bool = False  # every other object of its kind without a role

    def named(self, base: str) -> bool:
        return any(base.startswith(p) for p in self.prefixes) or any(
            base.endswith(s) for s in self.suffixes
        )


ROLES = (
    Role(None, True, "world geometry: drawn and solid", other=True),
    Role("render", True, "drawn, not solid", suffixes=("-nocol", "_nocol")),
    Role("collision", True, "solid, not drawn", suffixes=("-col", "_col")),
    Role("model", True, "an actor model (not world geometry), named by actors"),
    Role(
        "portal",
        True,
        "a portal's opening (below): drawn both sides and solid; running "
        "into it takes the player to its `level`",
    ),
    Role(
        "sky",
        True,
        "drawn as the sky round the camera, by its vertex colours: only its "
        "vertices' directions from the scene's origin count (below)",
    ),
    Role(
        "spawn",
        False,
        "the player's start, standing here facing the empty's +X",
        prefixes=("spawn",),
    ),  # fmt: skip
    Role("gem", False, "a gem on the floor here, worth its `value`", prefixes=("gem",)),
    Role("actor", False, "an actor (below)"),
    Role(
        "area",
        False,
        "another scene, `levels/<scene>`, included with its origin here (below)",
    ),
    Role("point", False, "a named place, for paths and `scenario.toml`", other=True),
)
ROLE_VALUES = tuple(r.value for r in ROLES if r.value is not None)


def base_name(name: str) -> str:
    """A Blender name as the fallbacks read it: lower case, ``.001`` dropped."""
    return re.sub(r"\.\d+$", "", name).lower()


def role_by_name(name: str, mesh: bool) -> str | None:
    """The role an object's name implies (``mesh``: a mesh object, else an empty)."""
    base = base_name(name)
    roles = [r for r in ROLES if r.mesh == mesh]
    for r in roles:
        if r.named(base):
            return r.value
    return next(r.value for r in roles if r.other)


# ---- materials -------------------------------------------------------------------


@dataclass(frozen=True)
class Ground:
    """A named ``indigo_ground``: the trigger region type its triangles are in
    and the region's data unless ``indigo_trigger_data`` says otherwise. A
    material whose name starts with the ground's name (``HazardWater``,
    ``booster_ramp``) has that ground without the property."""

    name: str
    type: int
    data: tuple[int, ...]
    doc: str  # what the data words do
    check: Callable[[list[int]], str | None] | None = None  # data -> a problem, or None
    hosts: frozenset[int] | None = None  # host level ids it works in (None: any)
    spawns: dict[int, str] = field(default_factory=dict)  # spawned type -> its model asset
    by_name: bool = True  # a material named ``<Name>...`` has it


HAZARD_KINDS = 3  # g_anHazardEnterSpawnType / g_anHazardTimeoutSpawnType entries


DAMAGE_SLOTS = 10  # g_anLevelTriggerStateSlots entries
# the host levels whose overlay ticks the rebound puff (and despawns it when its
# animation ends): anywhere else it stays
REBOUND_HOSTS = frozenset({11, 13, 14, 22, 41, 54})


def _no_data(data: list[int]) -> str | None:
    return f"takes no data, not {data}" if data else None


def _damage_data(data: list[int]) -> str | None:
    if len(data) != 1 or not 0 <= data[0] < DAMAGE_SLOTS:
        return f"damage data is [slot], slot 0..{DAMAGE_SLOTS - 1}, not {data}"
    return None


def _hazard_data(data: list[int]) -> str | None:
    if len(data) != 2:
        return f"hazard data is [instant death, kind], not {data}"
    if not 0 <= data[1] < HAZARD_KINDS:
        return f"hazard kind {data[1]}: 0..{HAZARD_KINDS - 1}"
    return None


GROUNDS = {
    "hazard": Ground(
        "hazard",
        TRIGGER_HAZARD,
        (0, 0),
        "`[instant death, kind]`. Instant death 0: entering costs one health and "
        "the player has about a second to jump out (Cross) before it kills them; "
        "nonzero: entering kills. Kind 0, 1 or 2 only picks the splash and death "
        "effects (actor types 477 / 405, 363 / 364, 507 / 508).",
        _hazard_data,
    ),
    "booster": Ground(
        "booster",
        TRIGGER_CHARGE_HOLD,
        (),
        "none: a booster pad (below)",
    ),
    "rebound": Ground(
        "rebound",
        TRIGGER_REBOUND,
        (),
        "none: touching it bounces the player off (as a charge into a wall does), with a "
        "puff (actor type 234, the `actors/rebound_puff` model asset); only host levels "
        f"{', '.join(map(str, sorted(REBOUND_HOSTS)))} clear the puff away",
        _no_data,
        REBOUND_HOSTS,
        {actor_kinds.REBOUND_PUFF: "actors/rebound_puff"},
    ),
    "damage": Ground(
        "damage",
        TRIGGER_DAMAGE,
        (0,),
        f"`[slot]`, 0..{DAMAGE_SLOTS - 1}: standing on it hurts while the level's trigger "
        "slot `slot` is set, which only a beating war drum with that `slot` does (type 461, "
        "host levels 40 and 41); otherwise it is plain ground",
        _damage_data,
        by_name=False,  # ``DamagedStone`` is no damage ground
    ),
}


def ground_by_name(name: str) -> str | None:
    """The ground a material's name implies (``Hazard...``, ``Booster...``)."""
    base = base_name(name)
    return next((g for g, v in GROUNDS.items() if v.by_name and base.startswith(g)), None)


# ---- the properties --------------------------------------------------------------

LEVEL = Prop(SCENE, "indigo_level", "int", "the host level id, whose overlay runs the actors",
             HOST_LEVEL)  # fmt: skip
SKY = Prop(SCENE, "indigo_sky", "int[3]", "sky colour, `[r, g, b]` 0..255", Level.sky_color)
SKY_DOME = Prop(SCENE, "indigo_sky_dome", "bool",
                "true: a generated dome of sky chunks round the camera, shaded from "
                "`indigo_sky` (under any `sky` meshes); false: the flat colour alone, or "
                "the `sky` meshes over it. A level another one leads to (`scenario.toml` "
                "`levels`) needs one or the other: a level transition waits on drawing "
                "the arriving level's sky chunks", Level.sky_dome)  # fmt: skip
SCALE_PROP = Prop(SCENE, "indigo_scale", "float", "world units per metre", SCALE)
ORIGIN_PROP = Prop(SCENE, "indigo_origin", "int[3]",
                   "where the scene's origin lands, `[x, y, z]` world units (z: at least "
                   "7 m above the host's death plane; a flight level's x and y: its flight "
                   "bounds' centre). A hub (10, 20, ..., 60) or level 11, 21 or 22 placing a "
                   "balloon takes none: it is "
                   "placed so its spawn stands where a balloon flight sets the player down",
                   ORIGIN)  # fmt: skip
FLIGHT_TIME = Prop(SCENE, "indigo_flight_time", "int",
                   "a flight level's clock at the start, seconds (1..59); time bonuses add "
                   "to it, and at 0 the run ends", actor_kinds.FLIGHT_TIME)  # fmt: skip
TEXTURES = {
    name: Prop(
        SCENE,
        f"indigo_tex_{name}",
        "string",
        f"a PNG (relative to the scene) replacing the engine's {name} texture in this level",
    )  # fmt: skip
    for name in LEVEL_TEXTURES
}
TEX_PLAYER = "indigo_tex_player"  # refused: the player's skin is shared by every level

ROLE = Prop(OBJECT, "indigo", "string", "the object's role (below)", values=ROLE_VALUES,
            fallback="its name")  # fmt: skip
GEM_VALUE = Prop(OBJECT, "value", "int", "on a `gem`: what it is worth", 1,
                 values=tuple(GEM_TYPES))  # fmt: skip
ZONE = Prop(OBJECT, "indigo_zone", "int",
            "a mesh's visibility zone (0, 1, ... with no gaps): while the camera is over "
            "a zone's ground, only the zones it sees are drawn", 0)  # fmt: skip
SEES = Prop(OBJECT, "indigo_sees", "int[]",
            "the zones drawn from this mesh's zone (the union over the zone's meshes)",
            fallback="its own zone")  # fmt: skip
GLOW = Prop(OBJECT, "indigo_glow", "int[3]",
            "a mesh's colours fade to this one, `[r, g, b]` (128 its texture's own brightness), "
            "the farther its animation takes it from its first key",
            fallback="no glow")  # fmt: skip
GLOW_WITH = Prop(OBJECT, "indigo_glow_with", "string",
                 "on a mesh with an `indigo_glow` that stays put: the moving object it glows with, "
                 "or itself, its own animation then only making it glow",
                 fallback="it moves, glowing by its own animation")  # fmt: skip
PORTAL_LEVEL = Prop(OBJECT, "level", "int", "on a `portal`: the level id it leads to (required)")
SCENE_NAME = Prop(OBJECT, "scene", "string",
                  "on an `area`: the scene of `levels/` it includes (required)")  # fmt: skip
OPEN_SIDE = Prop(OBJECT, "open_side", "string",
             "on an `area`: the side its scene's walls leave open there, `-x`, `+x`, `-y` or `+y` "
             "(Blender's axes): the upright faces along that edge of the scene are left out",
             fallback="none: they stand all round, as in its own scene")  # fmt: skip
PACE = Prop(OBJECT, "pace", "int",
            "on a point of a path runner's or the warlord's `path`: how fast (world units a "
            "frame, a multiple of 4) it runs there; 0 its own speed", 0)  # fmt: skip
LEAP = Prop(OBJECT, "leap", "string",
            "on a point of a path runner's or the warlord's (his escape's) `path`: the jump it "
            "takes off for it with: `low`, `mid` or `high`", "", fallback="none")  # fmt: skip
PORTAL_SKY = Prop(OBJECT, "sky", "int[3]",
                  "on a `portal`: the destination's sky colour, `[r, g, b]`, shown (as a "
                  "dome) as the player goes through when the disc lacks the destination; "
                  "else the portal shows that level's own sky", Level.sky_color)  # fmt: skip

TYPE = Prop(ACTOR, "type", "int", "the actor type id (required)")
MODEL = Prop(ACTOR, "model", "string",
             "what the type draws with: a model asset (`actors/walker`) or an "
             '`indigo = "model"` mesh in the scene (`WalkerModel`)',
             fallback="the type's (below)")  # fmt: skip
ANIMS = Prop(ACTOR, "anims", "names",
             'the action per model animation (`""` keeps the rest pose), padded with '
             "rest poses to the type's animation count",
             fallback="the model asset's `model.toml`")  # fmt: skip
ANIM_COUNT = Prop(ACTOR, "anim_count", "int", "the model animations the type plays",
                  fallback="the type's (below), else as many as `anims`")  # fmt: skip
PATH = Prop(ACTOR, "path", "names",
            "a path actor's route: the objects it walks between. A cycling flight "
            "target's: up to four routes, `;` between them (`\"A, B; C, D\"`), flown in "
            "turn. A loot thief's: two (its way in; the loop it flies) or four (its ring; the "
            "cross path from the ring's first point to its last; the spur from its first out to "
            "where the thief hovers; the spur from its last). The masked healer's: four (his first "
            "place; the way to his second; the way to his third; two points the camera watches "
            "those from). The storm wizard's: four (the way to his second place; the way to "
            "his third; his round at the second; his round at the third). "
            "The jester's: seven, one a hop, each ending where he rests (of up to 3, 3, 1, 3, 1, 2 "
            "points and, the last, any number)")  # fmt: skip
STATE = Prop(ACTOR, "state", "string", "any other actor's state block, as hex bytes",
             fallback="the type's (below)")  # fmt: skip
KEY = Prop(ACTOR, "key", "string", "a locked chest's key: the key actor's name",
           fallback="the scene's only key")  # fmt: skip
CUTSCENE = Prop(ACTOR, "cutscene", "bool",
                "a wisp statue's: false frees the wisp at once, without one", True)  # fmt: skip
WISP = Prop(ACTOR, "wisp", "string",
            "a wisp statue's freed wisp: a model asset, whose `model.toml`'s first "
            "action plays through the cutscene", "actors/wisp")  # fmt: skip
CAMERA = Prop(ACTOR, "camera", "string",
              "a wisp statue's cutscene camera: an animated empty, looking along its +X "
              "through its action", fallback="a swing round the wisp")  # fmt: skip
BANNER = Prop(ACTOR, "banner", "int",
              "a wisp statue's banner: which of the host game's names it shows",
                   0)  # fmt: skip
HEIGHT = Prop(ACTOR, "height", "int",
              "a whirlwind's: how far above its empty it lifts the player, world units "
              f"(more than {actor_kinds.WHIRL_LOWEST - 1:#x})",
              actor_kinds.WHIRL_HEIGHT)  # fmt: skip
RADIUS = Prop(ACTOR, "radius", "int",
              "a whirlwind's: how near its empty (across) the player is lifted, world units",
              actor_kinds.WHIRL_RADIUS)  # fmt: skip
ARMORED = Prop(ACTOR, "armored", "int",
               "a breakable wall's: 1 for the armored kind, which only a supercharge breaks. A "
               "hatch's: 1 the sealed kind, holding a mine (only a charge opens it)",
               0, values=(0, 1))  # fmt: skip
LOOP = Prop(ACTOR, "loop", "int",
            "a path walker's: 1 walks its `path` as a ring, wrapping at its ends; 0 turns back "
            "there", 0, values=(0, 1))  # fmt: skip
DRIVES = Prop(ACTOR, "drives", "string",
              "a flame trigger's, flame switch's, sequenced prop's, war drum's, singing path "
              "walker's, reward burst's, humming bell's, vault key's, hub path gate's, "
              "villager's, boulder thrower's, gatekeeper's, lantern's or flame flight "
              "target's: an animated mesh object; the animation moving it stands still until the "
              "actor starts it")  # fmt: skip
SLOT = Prop(ACTOR, "slot", "int",
            f"a war drum's: the trigger slot its beats set, 0..{DAMAGE_SLOTS - 1} (the damage "
            "ground with that `[slot]` hurts while it is set); also the id of the animation "
            "it drives, so no other animation may have it (an undriven one's is 1 + its "
            "index). A roaming ram's: the slot that traps it inside its `trap`. A humming "
            "bell's: the id of the animation it drives: 3, 4, 5 or 7",
            fallback="0 for a war drum; none for a roaming ram; 3 for a humming bell")  # fmt: skip
TRAP = Prop(ACTOR, "trap", "string",
            "a roaming ram's: a mesh object; while its `slot` is set, a ram inside the mesh's "
            "bounds (across) is trapped there, and knocked away once the slot clears")  # fmt: skip
WAIT = Prop(ACTOR, "wait", "int", "a war drum's: frames before its first beat",
            actor_kinds.DRUM_FIRST_WAIT)  # fmt: skip
RELOAD = Prop(ACTOR, "reload", "int",
              "a war drum's: frames between beats, after each beat's "
              f"{actor_kinds.DRUM_BEAT_TICKS:#x}. A bomb lobber's: frames between its lobs. A "
              "burst gunner's: frames between its bursts",
              fallback=f"{actor_kinds.DRUM_RELOAD_TICKS} for a war drum, "
              f"{actor_kinds.LOBBER_RELOAD} for a bomb lobber, 80 for a burst "
              "gunner")  # fmt: skip
POST = Prop(ACTOR, "post", "int",
            "a shepherd's: what it does at its post: 0 guards (swings at a player just above "
            "it), 1 runs its `path` with its `group`, then guards, 2 loiters (chases a player "
            "who comes near facing it), 3 guards level ground, 4 throws crooks and sends its "
            "`partner`, 5 leaps on its `partner`, 6 patrols with its `partner`, 7 patrols, 9 "
            "watches (chases a player who lands near), 10 covers its `partner` and `friend`. A "
            "guard captain's: 0 stands by its `partner` (a shepherd), 1 is a lookout, 2 carries "
            "a leaping shepherd, 3 fights, 4 patrols once its `partner` falls, 5 waits for its "
            "`partner` (a villager)", fallback="0 for a "
            "shepherd, 3 for a guard captain")  # fmt: skip
SEQUENCE = Prop(ACTOR, "sequence", "string",
                "a pressure switch's: the sequenced prop it cues",
                fallback="the scene's only sequenced prop")  # fmt: skip
RANGE = Prop(ACTOR, "range", "int",
             "a swooper's: how near (in 1024 units, about metres) the player must come before "
             "it dives at them. A charging guard's: how near before it charges them. A "
             "shooter's: how near before it wakes and walks its `path` toward them. A bolt "
             "guard's: how near before it runs its `path`. A two-path runner's: how near a "
             "route's end before it runs it. An unguarded bolt sentry's: how near before it "
             "summons its guards. A lob gunner's: beyond how far (world units) it lobs at "
             "its `path`'s points instead of the player. A hooded guard's: how near a player "
             "rouses it. A horn lookout's: how near before it calls its guard. A lookout "
             "guard captain's: how near before it rouses its group. An advancing boulder "
             "thrower's or lunging guard's: how near (world units) before it walks its "
             "`path`. A fleeing walker's: how near (world units) a player sends it scurrying at "
             "them",
             fallback=f"{actor_kinds.SWOOP_DEFAULT_RANGE} for a swooper, "
             f"{actor_kinds.CHARGER_DEFAULT_RANGE} for a charging guard, 0 (none) for a "
             f"shooter, {actor_kinds.BGUARD_DEFAULT_RANGE} for a bolt guard, "
             f"{actor_kinds.RUNNER_DEFAULT_RANGE} for a two-path runner, 0 for a bolt "
             f"sentry, none for a lob gunner, {actor_kinds.SGUARD_DEFAULT_RANGE} for a hooded "
             f"guard, {actor_kinds.LOOKOUT_DEFAULT_RANGE} for a horn lookout, "
             f"{actor_kinds.GCAPTAIN_DEFAULT_RANGE} for a guard captain, "
             f"{actor_kinds.BTHROW_DEFAULT_ADVANCE:#x} for a boulder thrower, "
             f"{actor_kinds.LGUARD_DEFAULT_PACE:#x} for a lunging guard, "
             f"{actor_kinds.FWALK_DEFAULT_RANGE:#x} for a fleeing walker")  # fmt: skip
STANCE = Prop(ACTOR, "stance", "int",
              "a charging guard's: what it does until it charges: 0 stands facing the "
              "player, 1 patrols (walks between random points of its `path`, 2 or more), 2 "
              "holds (charges once the player nears its path's second or third point, "
              "circling its first). A post guard's: 0 picks the post (its path's two points) "
              "nearer the player, 1 patrols its path, 2 watches, 3 ambushes with its "
              "`partner`", 0)  # fmt: skip
DIVE = Prop(ACTOR, "dive", "int",
            "a swooper's: how it dives: -1 weaving to a random side each time, 0 or 1 weaving "
            "to one side, 2 straight at the player's height", -1,
            values=actor_kinds.SWOOP_KINDS)  # fmt: skip
SING = Prop(ACTOR, "sing", "int",
            "a singing path walker's: frames it sings when hit (and "
            f"{actor_kinds.SINGER_SING_END:#x} more) before the animation it `drives` plays "
            "back", actor_kinds.SINGER_DEFAULT_SING)  # fmt: skip
PARTNER = Prop(ACTOR, "partner", "string",
               "a power pod's: the automaton it feeds. A boulder thrower's or "
               "gatekeeper's (with a `catcher`): the next one up once it is flung. "
               "a path guard's: the other path guard of its ring pair, which names it back; "
               "the two circle their paths' first point. A formation escort's: the lead escort "
               "of its formation (two wings name each lead). An ambushing post guard's: the "
               "other ambusher, which names it back. A lookout bog gunner's: the toppling prop "
               "beside it; a patrolling one's: the charging guard behind it. A roaming ram's: the "
               "lookout bog gunner it runs to rouse. A rock thrower's: the superflame giver it "
               "walks after. A shepherd's: the shepherd or guard captain it sends, rides, "
               "walks with or covers. A guard captain's: the shepherd it keeps by, or the "
               "villager that wakes it. A paired singer's (`role` 2): the other, which names it "
               "back. "
               "A paired villager's (`role` 2): the villager it talks in turn with, or captain "
               "it wakes, "
               "which names it back. A lunging guard's: the comet cannon it cues",
               fallback="none: a path guard stands at its path's first point, an escort "
               "leads")  # fmt: skip
AWAKE = Prop(ACTOR, "awake", "int",
             "a charging ram's: 1 starts it awake, watching; a player facing it within "
             f"{actor_kinds.CRAM_REAR_RANGE:#x} units makes it rear and charge", 0,
             values=(0, 1))  # fmt: skip
GUARD = Prop(ACTOR, "guard", "int",
             "a shooter's role: 0 dozes until the player comes near, 1 stands guard behind its "
             "shield from the start; a lunger's guard kind: 1..3 take the spot a flame finds "
             "it as home", 0)  # fmt: skip
HITS = Prop(ACTOR, "hits", "int",
            "a lunger's: the flames it takes before the one that knocks it away, each making "
            "it recoil and leap", 1, values=(0, 1))  # fmt: skip
FREES = Prop(ACTOR, "frees", "string",
             "a sinking block's: the formation escort it cages, freed when it is struck",
             fallback="the scene's only formation escort")  # fmt: skip
LEADER = Prop(ACTOR, "leader", "string",
              "a formation escort's: the whirlwind its formation rings, off until the "
              "formation breaks away. An escorting carrier's: the carrier it escorts. "
              "A charging guard's: the bog gunner it walks after",
              fallback="a formation escort's: the scene's only whirlwind")  # fmt: skip
CHECKPOINT = Prop(ACTOR, "checkpoint", "string",
                  "a wisp statue's: the checkpoint it stands on, which takes no touch until the "
                  "wisp is freed and is then where the player comes back")  # fmt: skip
ARMER = Prop(ACTOR, "armer", "string",
             "a save host's: the wisp statue whose rescue arms it",
             fallback="the scene's only wisp statue")  # fmt: skip
ANCHOR = Prop(ACTOR, "anchor", "string",
              "a save host's: the checkpoint the player stands still at to open the save menu",
              fallback="the scene's only checkpoint")  # fmt: skip
RESPAWNS = Prop(ACTOR, "respawns", "int",
                "a respawner's: the type of actor it brings back home once gone and far from "
                "the player")  # fmt: skip
PERIOD = Prop(ACTOR, "period", "int", "a respawner's: frames between its rounds; a humming "
              "bell's: frames between its hums; a power pod's: frames it stays open",
              fallback=f"{actor_kinds.RESPAWN_TICKS} for a respawner, "
              f"{actor_kinds.HBELL_DEFAULT_PERIOD} for a humming bell, "
              f"{actor_kinds.POD_DEFAULT_PERIOD} for a power pod")  # fmt: skip
CAR = Prop(ACTOR, "car", "string",
           "a car target's: the flying car (or engine) it rides",
           fallback="the scene's only flying car")  # fmt: skip
ROUSES = Prop(ACTOR, "rouses", "string",
              "a horn lookout's: the hooded guard it rouses with its horn; a guard lookout's: "
              "the idle two-path runner it calls back to its post",
              fallback="a horn lookout: the scene's only hooded guard; a guard lookout: "
              "none")  # fmt: skip
SWEEP = Prop(ACTOR, "sweep", "int",
             "a sweep gunner's: how fast it sweeps its fire (-0x14 starts the other way)",
             0x14)  # fmt: skip
GUARDED = Prop(ACTOR, "guarded", "int",
               "a bolt sentry's: 1 has its guards out from the start; 0 summons them once "
               "the player comes within its `range`", 1, values=(0, 1))  # fmt: skip
WATCH = Prop(ACTOR, "watch", "int",
             "a sorcerer's: how near its watch point (its `path`'s first point; world units) "
             "the player sets it casting", actor_kinds.SORCERER_DEFAULT_RANGE)  # fmt: skip
IDLE = Prop(ACTOR, "idle", "int",
            "a whirlwind's: 1 keeps it off until the player comes near, and it idles again "
            "a while after each lift", 0, values=(0, 1))  # fmt: skip
OWNER = Prop(ACTOR, "owner", "string",
             "a whirlwind's: the key, wisp statue or gem worth 1 it stays off until taken or "
             "freed; a tethered guard's: the actor (any) it stands frozen until gone",
             fallback="none: always on (a tethered guard: free)")  # fmt: skip
TURN = Prop(ACTOR, "turn", "int",
            "a path guard's: which way a ring pair circles its point (-32 the other way)",
            actor_kinds.PATHGUARD_TURN, values=(32, -32))  # fmt: skip
DELAY = Prop(ACTOR, "delay", "int",
             "a path guard's: frames it holds its first throw once the player is near; a "
             "power pod's: seconds before it first opens; a vault timer's: how many ticks into the "
             "lift the ending starts, the last 16 fading out",
             fallback=f"0; 1 for a power pod; {actor_kinds.VAULT_TICKS} for a vault "
             "timer")  # fmt: skip
GEM = Prop(ACTOR, "gem", "string",
           "a catapult's: the gem it flings to where the gem was placed",
           fallback="none")  # fmt: skip
TARGET = Prop(ACTOR, "target", "string",
              "a cannon's: the actor (any) its shot strikes as a supercharge at its path's "
              "end. A bolt caster's: the actor (any) it casts at while the player is "
              "away. A humming bell's or chunk operator's: the actor (any) its sparks stream to. A "
              "runner spawner's: the actor (any) its runners pop on, nudging it")  # fmt: skip
CAPTIVE = Prop(ACTOR, "captive", "string",
               "a sorcerer's: the villager it holds, casting at it from its `path`; the villager "
               "names it back (`captor`)")  # fmt: skip
CAPTOR = Prop(ACTOR, "captor", "string",
              "a villager's: the sorcerer holding it, which names it back (`captive`)")  # fmt: skip
STEADY = Prop(ACTOR, "steady", "int",
              "a lantern's: 1 keeps it dark until struck (else it lights and goes out by turns)",
              0, values=(0, 1))  # fmt: skip
WAKE = Prop(ACTOR, "wake", "int",
            "a snowball thrower's: how near (in 1024 units) the player wakes it; a fence "
            "guard's: 1 awake from the start, 0 asleep; a boulder thrower's or gatekeeper's: "
            "1 roused from the start, 0 idle until its group is",
            0, fallback=f"0: {actor_kinds.SNOWTHROW_WAKE_RANGE:#x} units (a fence guard: "
            "1)")  # fmt: skip
LINK = Prop(ACTOR, "link", "string",
            "a patrol ward's: the actor (any) whose going ends its ring round its `path`'s "
            "first point. A soldier's: its post (a breakable prop), which it runs to and "
            "hides in (`role` 5, 6), or its fireball cannon (`role` 2, 3, 6, 8). A fireball "
            "cannon's: its crew (a soldier naming it back). A post grabber's or alarm sentry's: "
            "the lantern it keeps by. A comet cannon's: the actor whose fall frees it to the "
            "player. A hatch carrier's: its hatch. A mount's or carried thrower's: the "
            "floating barrel or mine it holds, and the barrel's or mine's: its holder, each "
            "naming the other. A superflame giver's: the rock thrower that must be gone before "
            "it grants")  # fmt: skip
CIRCLING = Prop(ACTOR, "circling", "int",
                "a superflame giver's: 1 circles its `path`'s first point until its `link` is gone "
                "or lets it go", 0, values=(0, 1))  # fmt: skip
RIDES = Prop(ACTOR, "rides", "int",
             "a chunk operator's: 1 rides the moving floor under it (which it `drives`), keeping "
             "it going", 0, values=(0, 1))  # fmt: skip
ESCORTS = Prop(ACTOR, "escorts", "int",
               "a carrier's: 1 (left) or 2 (right) escorts its `leader`; 0 leads",
               0, values=(0, 1, 2))  # fmt: skip
AWAITS = Prop(ACTOR, "awaits", "string",
              "an exit-gated prop's: the actor (any: a gem, an enemy) that must be gone before "
              "it starts. The warlord's: the vault key whose taking sends him "
              "running")  # fmt: skip
HELD_BY = Prop(ACTOR, "held_by", "string",
               "a vault key's: the lane runner, loot critter or loot thief to beat for it",
               fallback="the scene's only one")  # fmt: skip
OPENS = Prop(ACTOR, "opens", "int",
             "a hub path gate's: the path its animation is: 0 (to level 62), 1 (to 63) or 2 (to "
             "64)", 0)  # fmt: skip
EMERGES = Prop(ACTOR, "emerges", "string",
               "a loot thief's: an animated mesh object; the thief comes out once its animation "
               "has started")  # fmt: skip
FREEZES = Prop(ACTOR, "freezes", "int", "The jester's: 1 holds the player while he hops", 0)
CATCHER = Prop(ACTOR, "catcher", "string",
               "a boulder thrower's or gatekeeper's: the automaton flinging it")  # fmt: skip
CIRCLES = Prop(ACTOR, "circles", "string",
               "a boulder thrower's: the gatekeeper it circles (two at most do), which sends it "
               "at the player")  # fmt: skip
SHOT_BY = Prop(ACTOR, "shot_by", "string",
               "a roaming ram's: the bolt guard that shoots it (its rams in scene order), as the "
               "player comes within the guard's `range`")  # fmt: skip
HOPS = Prop(ACTOR, "hops", "names",
            "a boulder thrower's or gatekeeper's: two mesh objects; it stands at the first or the "
            "second point of its `path`, whichever's bounds the player is in (across)")  # fmt: skip
READY = Prop(
    ACTOR, "ready", "int",
    "a boulder thrower's or gatekeeper's with a `catcher`: 1 walks up to him at once, 0 once the "
    "one naming it its `partner` was flung",
    0,
)  # fmt: skip
GIVES = Prop(ACTOR, "gives", "string",
             "The warlord's: the follower whose prize drops as he is first flamed")  # fmt: skip
DOORWAY = Prop(ACTOR, "doorway", "string",
               "The warlord's: a mesh object; he waits at his escape's door until the player is "
               "in its bounds (across)")  # fmt: skip
LOCK = Prop(ACTOR, "lock", "string", "a vault key's: the lock (type 185) it opens",
            fallback="the scene's only vault lock")  # fmt: skip
SOUND = Prop(ACTOR, "sound", "int",
             "an ambient sound's: 0 a brook, 1 birds, 2 a bird flying along its `path`, 3 frogs, "
             "4 chimes, 7 a waterfall, 8 a portal's hum, 9 a whirlwind",
             0, values=actor_kinds.AMBIENT_SOUNDS)  # fmt: skip
NAMES = Prop(ACTOR, "names", "int",
             "a portal name's: the level id whose name it spells", 10)  # fmt: skip
CAPTAIN = Prop(ACTOR, "captain", "string",
               "a fence guard's: the fence captain that wakes it (once the player enters its "
               "`trigger` mesh's bounds), after the guards before it in the scene",
               fallback="none")  # fmt: skip
FRIEND = Prop(ACTOR, "friend", "string",
              "a villager's: the actor (any) it sparkles at, and turns to (`role` 1). A "
              "covering shepherd's (`post` 10): the second it covers",
              fallback="none")  # fmt: skip
TALK = Prop(ACTOR, "talk", "int",
            "a chatting villager's (`role` 0): how near (in 1024 units) it talks",
            8)  # fmt: skip
FLEE = Prop(ACTOR, "flee", "int",
            "a villager's (`role` 1, 2): how near (in 1024 units) the player sends it running",
            3)  # fmt: skip
VIEW = Prop(ACTOR, "view", "int",
            "a villager's: how near (in 1024 units) a player facing it while it talks pulls "
            "the camera in", 0)  # fmt: skip
RIVAL = Prop(ACTOR, "rival", "string",
             "a dueling soldier's (`role` 3): the soldier it duels; a gunner's (`role` 8): the "
             "gunner taking turns with it. A fireball cannon's: the cannon it duels (which names "
             "it back)", fallback="none")  # fmt: skip
CUE = Prop(ACTOR, "cue", "int",
           "a bolt sentry's: 1 leaps down its `path`, 2 patrols it, once the player comes",
           0, values=actor_kinds.BSENTRY_CUES)  # fmt: skip
RIDER = Prop(ACTOR, "rider", "string",
             "a bobbing platform's: the platform rider on it (which names it back as its "
             "`platform`)", fallback="the scene's only platform rider")  # fmt: skip
PLATFORM = Prop(ACTOR, "platform", "string",
                "a platform rider's: the bobbing platform it rides",
                fallback="the scene's only bobbing platform")  # fmt: skip
BIG = Prop(ACTOR, "big", "int",
           "a bobbing platform's: 1 bobs 4 m, 0 a quarter of a metre. A lunging guard's: 1 the "
           "big kind (lunging from far), 0 the small", values=(0, 1),
           fallback="1")  # fmt: skip
KEEPS = Prop(ACTOR, "keeps", "string",
             "a tether keeper's: the tethered guard (bound to an `owner`) it commands",
             fallback="none")  # fmt: skip
COMMAND = Prop(ACTOR, "command", "int",
               "a tether keeper's: what it bids the guard it `keeps` once freed: 4 swat it, "
               "5 watch it, 6 rise", 0, values=actor_kinds.KEEPER_CMDS)  # fmt: skip
BURST = Prop(ACTOR, "burst", "int",
             "a reward burst's: 0: struck, it just goes, driving no animation", 1)  # fmt: skip
SENDS_TOWARD = Prop(ACTOR, "sends_toward", "int",
                    "a gatekeeper's that throwers circle: it sends them only at a player this "
                    "way from it, in degrees counterclockwise from the scene's +X",
                    fallback="any way")  # fmt: skip
REACH = Prop(ACTOR, "reach", "int",
             "a rock thrower's or boulder thrower's: how near (world units) a player in its "
             "sight sets it throwing. A lunging guard's: how near (world units) the player "
             "cues its `partner`, a comet cannon (0: never). A gatekeeper's that throwers circle: "
             "how near it sends them",
             fallback=f"0x1388 for a rock thrower, {actor_kinds.BTHROW_DEFAULT_SIGHT:#x} for a "
             "boulder thrower, 0 for a lunging guard, 0x6000 for a gatekeeper")  # fmt: skip
ALERT = Prop(ACTOR, "alert", "int",
             "a boulder thrower's or gatekeeper's: 1 rouses its whole `group` once roused "
             "itself", 0, values=(0, 1))  # fmt: skip
ADVANCE = Prop(ACTOR, "advance", "int",
               "a boulder thrower's or lunging guard's: 1 walks its `path` once the player "
               "comes within `range` (world units)", 0, values=(0, 1))  # fmt: skip
ROLE_GUN = Prop(ACTOR, "role", "int",
                "a bog gunner's: 0 guards, 1 patrols its `path` with its `partner` (a charging "
                "guard), 2 is a lookout by its `partner` (a toppling prop). "
                "A soldier's: 0 patrols its `path`, 1 stands guard, 2 runs to "
                "its cannon (`link`), 3 duels its `rival`, 4 patrols within its `trigger`'s "
                "bounds, 5 wanders and runs to its post (`link`), 6 wanders and runs to its "
                "cannon (a type 216: its post), 8 mans its cannon, 9 keeps near home, 10 guards "
                "within its `trigger`'s bounds, 11 shoves. A villager's: 0 chats with the "
                "player, 1 faces its `friend`, 2 talks in turn with its `partner`. A singing "
                "path walker's: 0 sings alone, 2 with its `partner`, 4 opens the first of its "
                "two gates still shut",
                0)  # fmt: skip
TRIGGER = Prop(ACTOR, "trigger", "string",
               "a burst, sweep or lob gunner's, bolt guard's or rock thrower's: a mesh object; "
               "once "
               "the player "
               "enters its bounds (across) it walks (runs) its `path`. A bounded soldier's "
               "(`role` 4, 10): a chase ends once it enters the bounds. A fence guard's with a "
               "`captain`: once the player enters its bounds the captain wakes it (in turn). A "
               "fence captain's: once the player enters its bounds its guards go back to "
               "sleep. A boulder thrower's: once the player enters its bounds it walks its "
               "`path`. A vault key's: where the player uses it, facing its `lock`",
               fallback="none: a gunner stays put; a bolt guard runs at its `range`")  # fmt: skip
CALLS = Prop(
    ACTOR,
    "calls",
    "bool",
    "a villager's (level 31 only): true has its `friend` sound as the animation it "
    "`drives` starts from a halt; one animation of a level, whoever drives it",
    False,
)
RESTART = Prop(ACTOR, "restart", "string",
               "an armed gunner's (one with a `trigger`): one mesh object or two (`,` between "
               "them); the level starting (or starting again after a lost life) with the player "
               "within one's bounds, it walks its `path` at once")  # fmt: skip
TRAMPLES = Prop(ACTOR, "tramples", "int",
                "a charging guard's: the actor type (besides lurkers) its charge tramples",
                0, fallback="0: none, lurkers included")  # fmt: skip
SPEED = Prop(ACTOR, "speed", "int",
             "a charging guard's: its charge's speed", 0,
             fallback=f"0: {actor_kinds.CHARGER_CHARGE_SPEED:#x}")  # fmt: skip
LURK = Prop(ACTOR, "lurk", "int",
            "a charging guard's: 1 is gone at once with the player near as it starts",
            0, values=(0, 1))  # fmt: skip
PHASE = Prop(ACTOR, "phase", "int",
             "a bobbing flight target's: ticks into its bob it starts at (0..0x1DF); a "
             "bobbing platform's: its bob's start (0xFF the top, 0x80 the bottom); a fleeing "
             "walker's: the furthest of its paths A, B, C (1..3) the player has reached as it "
             "starts (0: none)",
             0, fallback="0: at the top")  # fmt: skip
HOLDERS = Prop(ACTOR, "holders", "string",
               "a flock leader's: the first gem holder of the chain it sheds one a hit",
               fallback="none")  # fmt: skip
HOARD = Prop(ACTOR, "hoard", "string",
             "a flock leader's: the first gem holder of the chain its last hit sheds at once",
             fallback="none")  # fmt: skip
NEXT = Prop(ACTOR, "next", "string",
            "a gem holder's: the next holder in its chain",
            fallback="none: the chain ends")  # fmt: skip
CARRIES = Prop(ACTOR, "carries", "string",
               "a loot critter's: the actor (any; not the scene's first) it carries on its back",
               fallback="none")  # fmt: skip
WARD = Prop(ACTOR, "ward", "string",
           "a squire's: the patrol ward it follows round its ring",
           fallback="the scene's only patrol ward")  # fmt: skip
PARENT = Prop(ACTOR, "parent", "string",
              "a follower's: the actor (any type) holding its prize until it goes")  # fmt: skip
BALLOON = Prop(ACTOR, "balloon", "string",
               "a balloonist's: the balloon he flies the player off in",
               fallback="the scene's only balloon")  # fmt: skip
BONUS = Prop(ACTOR, "bonus", "int",
             "a flight target's time bonus: the seconds it adds to the clock when taken",
             fallback="the type's: 1 for a ring, 2 for a flame target, else 3",
             values=(1, 2, 3))  # fmt: skip
SUPERFLAME = Prop(ACTOR, "superflame", "int",
                  "a superflame giver's: how long its superflame lasts: 0 0x384 frames, 1 for "
                  "good, 2 0x30C frames, 3 for good and granted from farther",
                  0, values=(0, 1, 2, 3))  # fmt: skip
ACTOR_FIELDS = (*archive.ACTOR_BYTE_FIELDS, "flags", "ground_code")
FIELDS = {
    name: Prop(ACTOR, name, "int", "an actor record field", ACTOR_DEFAULTS.get(name, 0))
    for name in ACTOR_FIELDS
}
FIELDS["rot_z"] = Prop(ACTOR, "rot_z", "int", "an actor record field", fallback="its facing")

GROUND = Prop(MATERIAL, "indigo_ground", "string or int",
              'its triangles\' ground: `"hazard"` (below) or a trigger region type',
              values=tuple(GROUNDS),
              fallback="a material named "
              f"{' / '.join(f'`{k.title()}...`' for k, g in GROUNDS.items() if g.by_name)}: "
              "that ground")  # fmt: skip
TRIGGER_DATA = Prop(MATERIAL, "indigo_trigger_data", "int[]", "the trigger region's data",
                    fallback="the ground's (below); none for a type number")  # fmt: skip
COLLIDE = Prop(MATERIAL, "indigo_collide", "bool", "false: drawn, not solid", True)
RENDER = Prop(MATERIAL, "indigo_render", "bool", "false: solid, not drawn", True)
SHEEN = Prop(MATERIAL, "indigo_sheen", "bool",
             "a model's material: true shines (`textures/engine/sheen.png` by facing, times its "
             "colour) and glows red in flame, on an actor of the secondary draw list "
             "(`render_list` 128 on, a `tint_mode`)", False)  # fmt: skip
TINT = Prop(MATERIAL, "indigo_tint", "bool",
            "a model's material: true draws it in the actor's tint, not its own colour, lit by its "
            "facing, on an actor of the secondary draw list with no `tint_mode` (a seed pod, "
            "tinted by what it drops; a chest, rock or boulder, scorched red by flame)",
            False)  # fmt: skip

PROPS = (
    LEVEL, SKY, SKY_DOME, SCALE_PROP, ORIGIN_PROP, FLIGHT_TIME, *TEXTURES.values(),
    ROLE, GEM_VALUE, ZONE, SEES, GLOW, GLOW_WITH, PORTAL_LEVEL, PORTAL_SKY, SCENE_NAME, PACE, LEAP,
    TYPE, MODEL, ANIMS, ANIM_COUNT, PATH, STATE, KEY, CUTSCENE, WISP, CAMERA, BANNER,
    HEIGHT, RADIUS, ARMORED, LOOP, DRIVES, SEQUENCE, SLOT, TRAP, WAIT, RELOAD, POST,
    SUPERFLAME, RANGE, DIVE, STANCE, SING, PARTNER, FREES, LEADER, AWAKE, GUARD, HITS, BALLOON,
    BONUS, PARENT, CHECKPOINT, ARMER, ANCHOR, RESPAWNS, PERIOD, LINK, RIVAL, FRIEND, TALK, FLEE,
    VIEW, CAPTAIN, NAMES, SOUND, LOCK, HELD_BY, EMERGES, OPENS, AWAITS, RIDES, ESCORTS, FREEZES,
    CATCHER, CALLS, CIRCLES, RESTART, CAPTIVE, CAPTOR, CIRCLING, SHOT_BY, HOPS, READY, GIVES,
    DOORWAY,
    ALERT,
    ADVANCE, WAKE,
    STEADY, TARGET,
    GEM,
    TURN, DELAY, OWNER, IDLE, WATCH, GUARDED, SWEEP, ROUSES, CAR, WARD, CARRIES, HOLDERS, HOARD,
    NEXT, PHASE, TRAMPLES, SPEED, LURK, TRIGGER, CUE, RIDER, PLATFORM, BIG, ROLE_GUN, REACH,
    SENDS_TOWARD, BURST,
    COMMAND, KEEPS,
    GROUND, TRIGGER_DATA, COLLIDE, RENDER, SHEEN, TINT,
)  # fmt: skip


def by_scope(scope: str) -> list[Prop]:
    """The properties of ``scope``; an actor's record fields are ``FIELDS``."""
    return [p for p in PROPS if p.scope == scope]


# ---- the player ------------------------------------------------------------------


def player_anims() -> list[str]:
    """The player's action name per animation id (``spyro_state.h``; an id
    without a name is ``anim_<id>``)."""
    return [game.PLAYER_ANIM_IDS.get(k, f"anim_{k}") for k in range(geom_player.ANIM_COUNT)]


# ---- the README tables -----------------------------------------------------------


def _num(v: Any) -> str:
    """A number as the README writes it: big ones (world positions, flag
    words) in hex."""
    if isinstance(v, int) and abs(v) >= 0x1000:
        return f"-{-v:#x}" if v < 0 else f"{v:#x}"
    return str(v)


def _value(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return f"`{str(v).lower()}`"
    if isinstance(v, str):
        return f'`"{v}"`'
    if isinstance(v, tuple | list):
        return f"`[{', '.join(_num(x) for x in v)}]`"
    return f"`{_num(v)}`"


def _rows(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in lines)


def _prop_table(props: list[Prop]) -> str:
    rows = []
    for p in props:
        meaning = p.doc
        if p.values and p.type != "string or int":
            meaning += f"; one of {', '.join(_value(v) for v in p.values)}"
        default = _value(p.default) if p.default not in (None, "") else p.fallback
        rows.append([f"`{p.key}`", p.type, default, meaning])
    return _rows(["Property", "Type", "Default", "Meaning"], rows)


def _roles() -> str:
    rows = []
    for r in ROLES:
        if r.other:
            name = f"any other {'mesh' if r.mesh else 'empty'}"
        else:
            name = ", ".join([f"`{p}...`" for p in r.prefixes] + [f"`...{s}`" for s in r.suffixes])
        role = f"`{r.value}`" if r.value else "(none)"
        rows.append([role, name, "mesh" if r.mesh else "empty", r.becomes])
    return _rows(["`indigo`", "Name", "Object", "Becomes"], rows)


def _fields() -> str:
    def one(p: Prop) -> str:
        return (
            f"`{p.key}` {_value(p.default)}"
            if p.default is not None
            else f"`{p.key}` ({p.fallback})"
        )

    return ", ".join(one(FIELDS[n]) for n in ACTOR_FIELDS) + "."


def _hosts(hosts: frozenset[int] | None) -> str:
    """Host level ids as runs (``10..14, 20``)."""
    if hosts is None:
        return "any"
    runs: list[list[int]] = []
    for h in sorted(hosts):
        if runs and h == runs[-1][-1] + 1:
            runs[-1].append(h)
        else:
            runs.append([h])
    return ", ".join(f"{r[0]}..{r[-1]}" if len(r) > 2 else ", ".join(map(str, r)) for r in runs)


def _kinds() -> str:
    rows = []
    for type_, k in sorted(actor_kinds.KINDS.items()):
        fields = ", ".join(f"`{n}` {_value(v)}" for n, v in k.fields.items())
        model = f"`{k.model}`" if k.model else ("resident" if k.anims == 0 else "")
        model = model if k.drawn else "none"
        rows.append([str(type_), k.name, k.doc, str(k.anims), model, _hosts(k.hosts), fields])
    head = ["`type`", "Kind", "What", "Animations", "`model`", "Host levels", "Field defaults"]
    return _rows(head, rows)


def _grounds() -> str:
    rows = [
        [_value(g.name), str(g.type), _value(g.data), g.doc]
        for g in GROUNDS.values()
    ]  # fmt: skip
    return _rows(["`indigo_ground`", "Trigger type", "Default data", "Data"], rows)


def _player_anims() -> str:
    return ", ".join(f"`{n}`" for n in player_anims()) + "."


TABLES: dict[str, Callable[[], str]] = {
    "scene": lambda: _prop_table(by_scope(SCENE)),
    "roles": _roles,
    "object": lambda: _prop_table(by_scope(OBJECT)),
    "actor": lambda: _prop_table(by_scope(ACTOR)),
    "actor-fields": _fields,
    "actor-types": _kinds,
    "material": lambda: _prop_table(by_scope(MATERIAL)),
    "grounds": _grounds,
    "player-anims": _player_anims,
}
_SECTION = re.compile(
    r"(<!-- BEGIN conventions:(?P<name>[\w-]+) -->\n)(?P<body>.*?)"
    r"(<!-- END conventions:(?P=name) -->)",
    re.S,
)


def update_readme(text: str) -> str:
    """``text`` with every marked table regenerated."""
    seen = set()

    def fill(m: re.Match) -> str:
        name = m["name"]
        if name not in TABLES:
            raise ValueError(f"unknown conventions table {name!r}")
        seen.add(name)
        return f"{m[1]}{TABLES[name]()}\n{m[4]}"

    out = _SECTION.sub(fill, text)
    missing = sorted(set(TABLES) - seen)
    if missing:
        raise ValueError(f"no markers for conventions tables {missing}")
    return out


# ---- the Blender add-on ----------------------------------------------------------


def schema() -> dict:
    """What ``blender/edit.py`` checks a scene against, as JSON-ready data."""

    def prop(p: Prop) -> dict:
        default = list(p.default) if isinstance(p.default, tuple) else p.default
        return {"key": p.key, "type": p.type, "doc": p.doc, "default": default,
                "values": list(p.values)}  # fmt: skip

    return {
        "scopes": {s: [prop(p) for p in by_scope(s)] for s in SCOPES},
        "fields": [prop(p) for p in FIELDS.values()],
        "roles": [
            {
                "value": r.value,
                "mesh": r.mesh,
                "becomes": r.becomes,
                "prefixes": list(r.prefixes),
                "suffixes": list(r.suffixes),
                "other": r.other,
            }
            for r in ROLES
        ],  # fmt: skip
        "grounds": {g.name: {"type": g.type, "data": list(g.data)} for g in GROUNDS.values()},
        "ground_prefixes": [k for k, g in GROUNDS.items() if g.by_name],
        "hazard_kinds": HAZARD_KINDS,
        "actor_types": sorted(actor_kinds.KINDS),
    }
