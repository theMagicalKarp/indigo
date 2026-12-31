"""What level data needs per actor type, so a scene can place one by type alone.

``KINDS[type]`` gives the record fields the type wants unless the scene says
otherwise, its model's animation count (the scene's model is padded to it
with rest poses), its state block, the model asset it draws with unless the
scene names one, the models of the actors its code spawns (shards, prizes),
the host levels whose overlay runs it and, for path actors, how a path
becomes its state block. Types not listed take only what the scene gives
(``state`` as hex bytes). ``ENGINE_MODELS`` are the models of what the engine
spawns in any level (the companion, and what a death drop may roll), which every
level carries.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Callable
from dataclasses import dataclass, field

from indigo import game
from indigo.binio import expect

Vec3 = tuple[int, int, int]
# path nodes (world units) -> state block, its pointer words (offset -> target)
PathState = Callable[[list[Vec3]], tuple[bytes, dict[int, int]]]
# a path per route (world units) -> state block, its pointer words (offset -> target)
RoutesState = Callable[[list[list[Vec3]]], tuple[bytes, dict[int, int]]]
# the actor's position and facing (8-bit angle) -> its state block
PlacedState = Callable[[Vec3, int], bytes]

PATH_ENEMY = 114  # ACTOR_TYPE_PATH_ENEMY (level 10's overlay)
PATH_WALKER = 36  # ACTOR_TYPE_PATH_WALKER: waits for the player, then paces its path away
PATH_PATROLLER = 10  # ACTOR_TYPE_PATH_PATROLLER: flees round its path, its group with it
PATH_GUARD = 283  # ACTOR_TYPE_PATH_GUARD: rings a point with its partner, throws split shots
SPLIT_SHOT = 38  # ACTOR_TYPE_SPLIT_SHOT: a path guard's shot, splitting in four on the player
BOMB_LOBBER = 52  # ACTOR_TYPE_BOMB_LOBBER: lobs bombs at the player; flame it
# ACTOR_TYPE_POST_GRABBER / _GRABBER_LOOKOUT: one actor, swapping type with its lantern
POST_GRABBER, GRABBER_LOOKOUT = 50, 51
# ACTOR_TYPE_ALARM_SENTRY / _ROUSED_SENTRY: likewise; both fire flying embers (type 155)
ALARM_SENTRY, ROUSED_SENTRY, FLYING_EMBER = 53, 54, 155
# ACTOR_TYPE_BOULDER_THROWER / _B and ACTOR_TYPE_GATEKEEPER / _B: levels 43 and 44's
BOULDER_THROWER, BOULDER_THROWER_B, GATEKEEPER, GATEKEEPER_B = 100, 102, 101, 170
ROLLING_BOULDER = 57  # ACTOR_TYPE_ROLLING_BOULDER: a boulder thrower's boulder
# ACTOR_TYPE_LUNGING_GUARD and ACTOR_TYPE_BIG_LUNGING_GUARD: guards lunging at the player,
# big or small (their animation sets 0..3 and 4..7)
LUNGING_GUARD, BIG_LUNGING_GUARD = 92, 130
# ACTOR_TYPE_COMET_CANNON: lobs comets (104, dropping sparks: 77) at its guards or targets
COMET_CANNON, COMET, COMET_SPARK = 91, 104, 77
LOBBED_BOMB = 55  # ACTOR_TYPE_LOBBED_BOMB: a bomb lobber's bomb
SHEPHERD = 271  # ACTOR_TYPE_SHEPHERD: guards its post, swinging its crook; charge it
SWOOPER = 230  # ACTOR_TYPE_SWOOPER: hovers at home, dives at a player facing it
BOUNCE_DEBRIS = 288  # ACTOR_TYPE_BOUNCE_DEBRIS (and 289): a knocked swooper's feathers
SINGING_PATH_WALKER = 126  # ACTOR_TYPE_SINGING_PATH_WALKER: walks its path; hit, sings
# ACTOR_TYPE_CHASING_PATH_GUARD: patrols its path, chases a player it sees, lunges
CHASING_PATH_GUARD = 62
SHOOTER = 186  # ACTOR_TYPE_SHOOTER: wakes, shields itself and fires shots at the player
SHOOTER_SHOT = 197  # ACTOR_TYPE_SHOOTER_SHOT: a shooter's shot, knocking the player back
REBOUND_DEBRIS = 458  # ACTOR_TYPE_REBOUND_DEBRIS (and + 1): what a burst shot throws
LUNGER = 335  # ACTOR_TYPE_LUNGER: leaps at a near player, pinning them; flame it twice
# ACTOR_TYPE_CHARGING_RAM: grazes and butts a near player; awake, charges one facing it
CHARGING_RAM = 46
# ACTOR_TYPE_CHARGING_YAK: grazes; roused by a near player, butts and pins one closer
CHARGING_YAK = 198
TOUGH_RAM = 231  # ACTOR_TYPE_TOUGH_RAM: a yak that takes four charges, staggering at each
BIG_CHARGING_RAM = 45  # ACTOR_TYPE_BIG_CHARGING_RAM: a bigger one; only a charge hurts it
CHARGING_GUARD = 137  # ACTOR_TYPE_CHARGING_GUARD: charges a player in sight; only flame hurts it
ROAMING_RAM = 466  # ACTOR_TYPE_ROAMING_RAM: grazes, wanders its waypoints away from the player
LEVEL_EXIT = 9  # ACTOR_TYPE_LEVEL_EXIT: the whirlwind back to the hub
WHIRLWIND = 300  # ACTOR_TYPE_WHIRLWIND: an updraft up to a ledge
EXTRA_LIFE = 14  # ACTOR_TYPE_EXTRA_LIFE: the 1-up pickup
COMPANION_FOOD = 15  # ACTOR_TYPE_SPARX_FOOD: a pickup; every 20 make a 1-up
BUTTERFLY = 16  # ACTOR_TYPE_BUTTERFLY: the companion eats it, health + 1
EGG_THIEF = 33  # ACTOR_TYPE_EGG_THIEF
DRAGON_EGG = 34  # ACTOR_TYPE_DRAGON_EGG: what a thief carries (its model is resident)
REARING_CRITTER = 113  # ACTOR_TYPE_REARING_CRITTER
# the wanderers: UpdateActorWander critters, knocked away when hit
WANDERING_CRITTER, WANDERING_CRITTER_B, ROAMING_CRITTER = 160, 193, 238
WANDERING_CRITTER_C, HOPPING_CRITTER, GRAZING_CRITTER = 236, 412, 413
REBOUND_PUFF = 234  # ACTOR_TYPE_REBOUND_FX: a rebound ground's impact
SWAYING_DEBRIS = 502  # ACTOR_TYPE_SWAYING_DEBRIS: a grazing critter's fluff
COMPANION = 0x78  # ACTOR_TYPE_SPARX: the player's companion (health), spawned in every level
KEY = 173  # ACTOR_TYPE_KEY (its model is resident)
SEED_POD = 329  # ACTOR_TYPE_SEED_POD: struck, it opens, holding its prize up to be taken
SEED_POD_SHARD = 67  # ACTOR_TYPE_SEED_POD_SHARD (and the next two): a burst pod's
SPIN_CHEST = 390  # ACTOR_TYPE_SPIN_CHEST: flames spin its lid up; fast enough, it bursts
SPIN_CHEST_LID = 392  # ACTOR_TYPE_SPIN_CHEST_LID: what it spins, flying off at an enemy
SAVE_HOST = 110  # ACTOR_TYPE_SAVE_HOST: once its wisp is freed, offers the save menu
RESPAWNER = 323  # ACTOR_TYPE_RESPAWNER: brings knocked-away actors of a type back home
CIRCLING_BIRD = 213  # ACTOR_TYPE_CIRCLING_BIRD: takes off and circles over a near player
BOLT_GUARD = 35  # ACTOR_TYPE_BOLT_GUARD: fires bolt pairs at a near player; charge it
AIMED_BOLT = 494  # ACTOR_TYPE_AIMED_BOLT: a bolt guard's bolt
GROUND_BOUNCE_SHARD = 93  # ACTOR_TYPE_GROUND_BOUNCE_SHARD: what a charged bolt guard throws
SPINNER = 349  # ACTOR_TYPE_SPINNER: level 14's rearing critter, spinning away when knocked
SENTRY = 121  # ACTOR_TYPE_SENTRY: circles in on a near player and lunges; one at a time
SQUIRE = 395  # ACTOR_TYPE_LINKED_FOLLOWER: runs its patrol ward's ring after it
PATROL_WARD = 23  # ACTOR_TYPE_PATROL_WARD: a shield-bearer guarding, patrolling or ringing
ROAMING_RAM_QUIET = 453  # ACTOR_TYPE_ROAMING_RAM_QUIET: level 43's roaming ram, no trap
PATH_CHARGER = 166  # ACTOR_TYPE_PATH_CHARGER: paces its path, charging a player ahead on it
# ACTOR_TYPE_PATH_SNOWBALL_THROWER (and + 1): circles its post, throwing snowballs
SNOWBALL_THROWER = 211
THROWN_SNOWBALL = 209  # ACTOR_TYPE_THROWN_SNOWBALL: a snowball thrower's snowball
BELLS = (206, 239, 242)  # ACTOR_TYPE_BELL_A, _B, _C: a flame rings it, any other hit wobbles it
BELL_RIPPLE = 493  # ACTOR_TYPE_BELL_RIPPLE: a rung bell's ripple
BELL_COOLDOWN = 0x50  # a flame rings it once per this many frames (its subMode)
GUARD_CAPTAIN = 253  # ACTOR_TYPE_GUARD_CAPTAIN: a swordsman keeping its post, then fighting
VILLAGER = 270  # ACTOR_TYPE_VILLAGER: a non-hostile NPC that chats, or flees the player
FLEEING_WALKER = 305  # ACTOR_TYPE_FLEEING_WALKER: paces its route, fleeing a player close by
PORTAL_NAME = 1  # ACTOR_TYPE_PORTAL_NAME: a portal's name, spelled out as the camera faces it
ALARM_POST_GUARD = 314  # ACTOR_TYPE_ALARM_POST_GUARD: falls back post by post, then hands off
PATH_RUNNER = (
    293  # ACTOR_TYPE_PATH_RUNNER (and 294): runs its path ahead of the player, then dodges
)
# ACTOR_TYPE_CHUNK_OPERATOR: works a world animation while the player is near its end;
# ACTOR_TYPE_RUNNER_SPAWNER: sends waypoint runners (ACTOR_TYPE_WAYPOINT_RUNNER) down its path
CHUNK_OPERATOR, RUNNER_SPAWNER, WAYPOINT_RUNNER = 302, 303, 304
CARRIER = 109  # ACTOR_TYPE_CARRIER: lifts a player fallen low and carries them along its paths
EXIT_GATED_PROP = 49  # ACTOR_TYPE_EXIT_GATED_PROP: a sequenced prop waiting on level exits
AMBIENT_SOUND = 286  # ACTOR_TYPE_AMBIENT_SOUND: an unseen source of background sound
# the originals' static props, which no overlay updates (a looping animation, and maybe a
# sphere in the way): the model asset each draws with -> its types
STATIC_PROPS: dict[str, tuple[int, ...]] = {
    "actors/tree": (354, 355, 356),
    "actors/pine": (499, 503, 504),
    "actors/bush": (5, 501),
    "actors/crystals": (127, 138, 141),
    "actors/pennant": (243, 348),
    "actors/torch": (64, 74),
    "actors/lamp_post": (486,),
    "actors/statue": (128, 149, 240),
    "actors/column": (80,),
    "actors/reeds": (6, 500),
    "actors/flower": (105, 172),
    "actors/toadstool": (42, 484, 485),
}
VAULT_KEY = 181  # ACTOR_TYPE_LOOT_VORTEX: a key held by a runner, opening its lock's gate
VAULT_LOCK = 185  # ACTOR_TYPE_VORTEX_TARGET: the lock a vault key flies into
HUB_PATH_GATE = 208  # ACTOR_TYPE_HUB_PATH_GATES: opens the last hub's paths by progress
LOOT_THIEF = 177  # ACTOR_TYPE_LOOT_THIEF: a flier a vault's opening lets out
MASKED_HEALER = 371  # ACTOR_TYPE_DOCTOR_SHEMP: a boss in three rounds, hurt from behind
STORM_WIZARD = 495  # ACTOR_TYPE_BLOWHARD: a boss in three rounds, dropping storm patches
STORM_PATCH, STORM_BOLT = 37, 39  # ACTOR_TYPE_RIM_RIDER, _RIM_RIDER_HELPER: his attack
JESTER = 150  # ACTOR_TYPE_JACQUES: a boss hopping from place to place, throwing rocks
HURLED_ROCK = 47  # ACTOR_TYPE_THROWN_ROCK
AUTOMATON = 48  # ACTOR_TYPE_METALHEAD: a boss fed by his power pods
POWER_POD, POWER_RING = 65, 210  # ACTOR_TYPE_PLATFORM_POD, _BOBBING_PLATFORM
POWER_SHOT, METAL_BOLT = 82, 70  # ACTOR_TYPE_POD_SHOT, _LOBBED_BOLT
VAULT_TIMER = 217  # ACTOR_TYPE_VAULT_TIMER: the vault emptied, its lift ends the game
WARLORD = 161  # ACTOR_TYPE_GNASTY_GNORC: the last boss
# what runs its whole level (its camera, clock or end): a level places one at most
LEVEL_WIDE = frozenset({MASKED_HEALER, STORM_WIZARD, JESTER, AUTOMATON, VAULT_TIMER, WARLORD})
TRAIL_BOMB, TRAIL_PUFF, SHOCK_RING = 169, 168, 143  # ACTOR_TYPE_TRAIL_BOMB, _PUFF, _SHOCKWAVE
FOLLOW_FACER = 414  # ACTOR_TYPE_FOLLOW_FACER: the player's stand-in as he falls
HUMMING_BELL = 497  # ACTOR_TYPE_HUMMING_BELL: hums its world animation to and fro until struck
BELL_POST = 475  # ACTOR_TYPE_BELL_POST: rung by a charge, knocked askew by a flame
# ACTOR_TYPE_ANIMATED_SCENERY / _B: sways at a random speed; flamed, plays its hit
ANIMATED_SCENERY, ANIMATED_SCENERY_B = 336, 342
GROUND_PROP = 222  # ACTOR_TYPE_CAMERA_FACING_PROP (and the next two): tilts to the ground once
# ACTOR_TYPE_SOLDIER / _B: Peace Keeper soldiers, patrolling, guarding or manning posts
SOLDIER, SOLDIER_B = 214, 216
FIREBALL_CANNON = 225  # ACTOR_TYPE_FIREBALL_CANNON: crewed by a soldier; flamed, lobs at a target
FIREBALL = 237  # ACTOR_TYPE_FIREBALL: what a fireball cannon lobs
REWARD_BURST = 417  # ACTOR_TYPE_REWARD_BURST: a fireball's mark; struck, it bursts
FALLING_SPARK = 454  # ACTOR_TYPE_FALLING_SPARK (and the next two): a reward burst's sparks
LANE_RUNNER = 159  # ACTOR_TYPE_LANE_PATROLLER: bolts along its path from the player, carrying
FENCE_CAPTAIN = 204  # ACTOR_TYPE_FENCE_CAPTAIN: wakes its fence guards one at a time
FENCE_GUARD = 203  # ACTOR_TYPE_FENCE_GUARD: a plank-armoured guard clubbing a player near it
RUBBLE_SHARD_B = 215  # ACTOR_TYPE_RUBBLE_SHARD_B: a fence guard's pieces, burst apart
SENTINEL = 285  # ACTOR_TYPE_SENTINEL: casts homing wisps at the player above it, maybe patrolling
TETHER_KEEPER = 284  # ACTOR_TYPE_TETHER_KEEPER: commands its tethered guard once it is freed
TETHERED_GUARD = 66  # ACTOR_TYPE_TETHERED_GUARD: rises and slams at the player near it
ROCK_THROWER = 134  # ACTOR_TYPE_ROCK_THROWER: throws rocks that skim the ground at the player
THROWN_ROCK = 135  # ACTOR_TYPE_FALLING_CHUNK: a rock thrower's rock
BOG_GUNNER = 28  # ACTOR_TYPE_GUNNER: guards, advancing on the player and blasting up close
# ACTOR_TYPE_PARTNER_PLATFORM / _BOUNCER: a bobbing platform and the bouncer riding it
BOB_PLATFORM, PLATFORM_RIDER = 296, 298
GEM_TOSSER = 205  # ACTOR_TYPE_OVERHEAD_THROWER: spins a gem overhead, flings it charged
POST_GUARD = 165  # ACTOR_TYPE_POST_GUARD: takes a post near the player and hops at them
FLOCK_LEADER = 339  # ACTOR_TYPE_FLOCK_LEADER: runs its loop from the player, shedding gems
GEM_HOLDER = 351  # ACTOR_TYPE_GEM_HOLDER: an unseen gem drop in a flock leader's chain
LOOT_CRITTER = 179  # ACTOR_TYPE_LOOT_CRITTER: runs from the player round its home or its path
PATCH_RIDER = 391  # ACTOR_TYPE_PATCH_RIDER: rides the world triangle ahead of it, sparking
FLOOR_MARKER = 328  # ACTOR_TYPE_FLOOR_MARKER: settles on the floor triangle below it
TIMED_EMITTER = 11  # ACTOR_TYPE_TIMED_EMITTER: gives off drifting motes now and then
LANTERN = 122  # ACTOR_TYPE_LANTERN: lights and goes out by turns; struck, it stays lit a while
LANTERN_FLAME = 124  # ACTOR_TYPE_LANTERN_FLAME: a struck lantern's flame
LANTERN_CHUNK = 0x18  # LanternState.chunkAnim
LANTERN_FAR_STEP = 0xB  # lit, it resumes its animation until that is at this step (its far end)
LANTERN_TOGGLE, LANTERN_HOLD = 0x78, 0x1C2  # its toggle period; struck, it stays lit this long
ONE_SHOT_PROP = 487  # ACTOR_TYPE_ONE_SHOT_PROP: any hit plays its fall through, once
CANNON = 402  # ACTOR_TYPE_CANNON: flamed, it smokes, fires and flies its path to its target
CATAPULT = 218  # ACTOR_TYPE_CATAPULT: flamed, it swings, flinging its gem to where the gem lies
GEMS = (83, 84, 85, 86, 87)  # ACTOR_TYPE_GEM_1 .. _25
TWO_PATH_RUNNER = 226  # ACTOR_TYPE_TWO_PATH_RUNNER: guards, swiping; runs a route when cued
SORCERER = 326  # ACTOR_TYPE_SORCERER: conjures homing wisps at a player near its watch point
HOMING_WISP = 295  # ACTOR_TYPE_HOMING_WISP: a sorcerer's wisp
FALLING_DEBRIS = 318  # ACTOR_TYPE_FALLING_DEBRIS: what a wisp bursts into
BOLT_CASTER = 301  # ACTOR_TYPE_BOLT_CASTER: casts homing wisps at a near player (or its target)
GUARD_PAIR = 115  # ACTOR_TYPE_GUARD_PAIR: a hammer brute slamming a near, level player
BRAWLER = 184  # ACTOR_TYPE_BRAWLER: punches a near player; knocked, its swooper flies off
LURKER = 403  # ACTOR_TYPE_LURKER: lashes its tongue at a player close ahead; hops its points
LURKER_TETHER = 31  # ACTOR_TYPE_LURKER_TETHER: a lurker's tongue
BOLT_SENTRY = 467  # ACTOR_TYPE_BOLT_SENTRY: zaps a near player with a held bolt; flame it close
ATTACH_BEAD = 343  # ACTOR_TYPE_ATTACH_BEAD: a bolt sentry's guard, streaming along its rod
CARRIED_EGG = 32  # ACTOR_TYPE_CARRIED_EGG: the glow a bolt sentry holds as it throws
GRABBER = 476  # ACTOR_TYPE_GRABBER: rushes from its lair, seizes the player and throws them
BURST_GUNNER = 145  # ACTOR_TYPE_BURST_GUNNER: fires bursts of shots at a player in its sights
BURST_GUNNER_SHOT = 156  # ACTOR_TYPE_BURST_GUNNER_SHOT: a burst gunner's shot
SWEEP_GUNNER = 147  # ACTOR_TYPE_SWEEP_GUNNER: sweeps a stream of shots across a near player
LOB_GUNNER = 148  # ACTOR_TYPE_LOB_GUNNER: swipes up close, lobs bombs at the player farther off
LOB_GUNNER_LOB = 176  # ACTOR_TYPE_LOB_GUNNER_LOB: a lob gunner's bomb
HOODED_GUARD = 370  # ACTOR_TYPE_SHEMP_GUARD: chases, rushes and butts a near player, then guards
HORN_LOOKOUT = 372  # ACTOR_TYPE_SHEMP_LOOKOUT: rouses the hooded guard it watches over
GUARD_LOOKOUT = 229  # ACTOR_TYPE_GUARD_LOOKOUT: level 22's lookout, swiping away a player below
FOLLOWER = 13  # ACTOR_TYPE_FOLLOWER: a prize a parent actor holds, dropped once it goes
LOCKED_CHEST = 174  # ACTOR_TYPE_LOCKED_CHEST
WOOD_CHEST = 194  # ACTOR_TYPE_WOOD_CHEST: any hit breaks it
WOBBLE_CHEST = 195  # ACTOR_TYPE_WOBBLE_CHEST: only a charge breaks it
LIFE_CHEST = 421  # ACTOR_TYPE_LIFE_CHEST
WISP_STATUE = 0xFA  # ACTOR_TYPE_DRAGON_STATUE: a trapped wisp (``rescue``)
STATUE_SHARD = 0xFB  # ACTOR_TYPE_STATUE_SHARD: what a statue bursts into
GROUND_VALID = -0x80000000  # ACTOR_GROUND_VALID: settles onto the ground below at load
KILL_NEVER_RESPAWN = 0x7D  # ACTOR_KILL_GROUP_NEVER_RESPAWN: chests, keys
GEM_5, GEM_10, GEM_25 = 85, 86, 87  # ACTOR_TYPE_GEM_5 / _10 / _25, as drop_kind
BREAKABLE_ROCK = 401  # ACTOR_TYPE_BREAKABLE_ROCK: only a supercharge shatters it
CRACKING_BOULDER = 312  # ACTOR_TYPE_CRACKING_BOULDER: flamed, it cracks, then bursts
BOULDER_DEBRIS = 151  # ACTOR_TYPE_BOULDER_DEBRIS (+ 1, + 2): what a boulder or barrel bursts into
# ACTOR_TYPE_FLOATING_BARREL: floats where it stands; charged or flamed, it bursts
FLOATING_BARREL = 202
# level 61's barrel set: hatches releasing barrels and mines, carriers lifting and throwing
# them, mounts carrying one, throwers swinging one
HATCH, HATCH_CARRIER, MOUNT, CARRIED_THROWER, FLOATING_MINE = 154, 200, 199, 201, 207
WOOD_SHARD = 310  # ACTOR_TYPE_WOOD_SHARD: what a bursting mine throws
# ACTOR_TYPE_SINKING_BLOCK: struck, it frees the escort it cages and sinks
SINKING_BLOCK = 61
# ACTOR_TYPE_FORMATION_ESCORT: freed, flies to its whirlwind and rings it; the ring
# opens the whirlwind
FORMATION_ESCORT = 88
BALLOON = 416  # ACTOR_TYPE_BALLOON: bobs where it stands; a balloonist flies the player in it
# ACTOR_TYPE_HOME_TALKER + n: hub (n + 1) * 10's balloonist (levels 10..60, one type each)
BALLOONIST = 187
BREAKABLE_PROP = 146  # ACTOR_TYPE_BREAKABLE_PROP: a flame breaks it
BREAKABLE_WALL = 136  # ACTOR_TYPE_BREAKABLE_WALL: four parts take its hits
WALL_PART, RUBBLE_SHARD = 132, 133  # ACTOR_TYPE_BREAKABLE_WALL_PART / _RUBBLE_SHARD
PRESSURE_SWITCH = 18  # ACTOR_TYPE_PRESSURE_SWITCH: stepped on, cues its sequenced prop
SEQUENCED_PROP = 350  # ACTOR_TYPE_SEQUENCED_PROP: starts a world animation once cued
CHARGE_REACT_PROP = 129  # ACTOR_TYPE_CHARGE_REACT_PROP: a charge plays its reaction
FLAME_CHUNK_TRIGGER = 157  # ACTOR_TYPE_FLAME_CHUNK_TRIGGER: flamed once, starts a world animation
FLAME_CHUNK_SWITCH = 171  # ACTOR_TYPE_FLAME_CHUNK_SWITCH: each flame moves its world animation on
WAR_DRUM = 461  # ACTOR_TYPE_WAR_DRUM: each beat arms its trigger slot (damage ground)
# ACTOR_TYPE_SUPERFLAME_GIVER (level 32's overlay) and _B / _ALT (level 53's):
# walked up to, it grants the superflame
SUPERFLAME_GIVER, SUPERFLAME_GIVER_B, SUPERFLAME_GIVER_ALT = 227, 142, 241
# ACTOR_TYPE_CHECKPOINT and the next two: each world's overlays run one of them
# (SetSpawnAnchorFromActor), worlds 1, 4, 5 and 6 the first, world 2 + 1, world 3 + 2
CHECKPOINT, CHECKPOINT_B, CHECKPOINT_C = 331, 332, 333
CHECKPOINTS = (CHECKPOINT, CHECKPOINT_B, CHECKPOINT_C)
# the flight levels' targets, each tallied in its class on the flight HUD
FLIGHT_RING = 340  # ACTOR_TYPE_FLIGHT_RING: flown through
FLIGHT_TARGET = 353  # ACTOR_TYPE_FLIGHT_TARGET: flown through, it bursts
FLIGHT_CHEST = 299  # ACTOR_TYPE_FLIGHT_CHEST: flame or charge breaks it
FLAME_FLIGHT_TARGET = 397  # ACTOR_TYPE_FLAME_FLIGHT_TARGET: flamed, it lights
FLAME_FLIGHT_TARGET_SPENT = 399  # what a flamed one becomes
# ACTOR_TYPE_CYCLING_FLIGHT_TARGET: flies its four paths in turn; flamed, it falls
CYCLING_FLIGHT_TARGET = 162
TUMBLE_SHARD = 359  # ACTOR_TYPE_TUMBLE_SHARD (and the next two): a struck cycling target's
SPLASH = 400  # ACTOR_TYPE_SPLASH: where a struck cycling, bobbing or banking target lands
# ACTOR_TYPE_BOBBING_FLIGHT_TARGET: bobs where it stands; flamed, it throws off a part and falls
BOBBING_FLIGHT_TARGET = 163
BOBBER_SPINOFF = 232  # ACTOR_TYPE_BOBBER_SPINOFF: the part a struck bobbing target throws off
# ACTOR_TYPE_BANKING_FLIGHT_TARGET: flies its path banking into turns; flamed, it falls
BANKING_FLIGHT_TARGET = 308
SPARK_DEBRIS = 481  # ACTOR_TYPE_SPARK_DEBRIS (and the next two): a struck banking target's
# ACTOR_TYPE_BLASTABLE_PATH_SMOKER / _PROP: a flying train's engine (smoking) and
# its cars, each flying the path; a car carries an ACTOR_TYPE_RIDING_FLIGHT_TARGET
PATH_ENGINE, PATH_CAR, CAR_TARGET = 407, 408, 78
WRECK_EMBER = 362  # ACTOR_TYPE_WRECK_EMBER: the burning piece a blasted engine or car throws
FLIGHT_HUD = 358  # ACTOR_TYPE_FLIGHT_HUD: the clock and the tally (the builder adds it)
TIME_BONUS = 345  # ACTOR_TYPE_TIME_BONUS + n - 1: n seconds onto the clock (n = 1..3)
GLYPH_CARET = 321  # ACTOR_TYPE_GLYPH_CARET: the flight results' text draws '^'
FLIGHT_TARGET_SHARD = 374  # ACTOR_TYPE_FLIGHT_TARGET_SHARD: 13 types, 374..386
FLIGHT_CHEST_SHARD = 478  # ACTOR_TYPE_FLIGHT_CHEST_SHARD: 478..480

# the shards a breaking chest throws (ACTOR_TYPE_WOOD_CHEST_SHARD 255..257,
# ACTOR_TYPE_SPARKLE_SHARD 309 and ACTOR_TYPE_WOOD_SHARD 310..311,
# ACTOR_TYPE_LIFE_CHEST_SHARD 423..425), each drawn with a model the level carries
PLANK, CHIP = "actors/plank", "actors/chip"
WOOD_SHARDS = {255: PLANK, 256: PLANK, 257: CHIP}
SPARKLE_SHARDS = {309: CHIP, 310: PLANK, 311: PLANK}
LIFE_SHARDS = {423: PLANK, 424: PLANK, 425: CHIP}

# host level ids whose overlay has an UpdateActors arm for the type
_ALL = {w * 10 + k for w in range(1, 7) for k in range(6)} - {65}
_FLIGHT = set(game.FLIGHT_LEVELS)


def _indices(*indices: int) -> frozenset[int]:
    """Host level ids from level indices (open-spyro's src/overlays/level_<index>_*)."""
    return frozenset((k // 6 + 1) * 10 + k % 6 for k in indices)


_STATUE_HOSTS = _indices(0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22,
                         24, 25, 26, 27, 28, 30, 31, 32)  # fmt: skip
_EXIT_HOSTS = _indices(1, 2, 3, 4, 7, 8, 9, 10, 13, 14, 15, 16, 19, 20, 21, 22, 25, 26, 27, 28,
                       31, 32, 34)  # fmt: skip
_THIEF_HOSTS = _indices(1, 3, 6, 7, 8, 12, 13, 14, 15)
_WHIRL_HOSTS = _indices(0, 1, 8, 10, 15, 16, 18, 19, 21, 22, 24, 25, 26, 27, 28, 31, 32)
_ROCK_HOSTS = _indices(6, 8, 12, 15, 19, 21, 25, 27, 31, 32, 34)
_FOLLOWER_HOSTS = _indices(1, 2, 4, 6, 7, 8, 9, 10, 12, 13, 14, 16, 18, 19, 21, 22, 24, 25, 26,
                           27, 28, 30, 31, 32, 33, 34)  # fmt: skip
_POD_HOSTS = _indices(3, 6, 7, 9, 10, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 24, 25, 26, 27, 28,
                      31, 32, 33, 34)  # fmt: skip
_SPIN_HOSTS = _indices(3, 7, 12, 13, 14, 15, 18, 19, 20, 21, 26, 27, 34)
_SAVE_HOSTS = _indices(0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 24,
                       25, 26, 27, 28, 30, 31, 32)  # fmt: skip
_RESPAWN_HOSTS = _indices(0, 1, 2, 3, 6, 7, 8, 9, 14, 15, 21, 22, 24, 25, 26, 27, 30, 31, 32)
_BOULDER_HOSTS = _indices(7, 13, 14, 16, 18, 22, 24, 25, 26, 27, 31, 33, 34)

EXIT_SINK = 0x200  # an exit sits this far below its empty: the player standing there is in its lift
THIEF_FLEE, THIEF_STAND = 3, 6  # ThiefState.mode (enum ThiefKind)
THIEF_STATE = 0x5C  # sizeof(ThiefState)
THIEF_RANGE = 8  # a fleeing thief wakes with the player this near (0x400 units)
# WhirlwindState: height, radius, flags (none: always on, the front camera), timer,
# owner (none)
WHIRL_HEIGHT, WHIRL_RADIUS = 0x2000, 0x400
# the player is only lifted while more than WHIRL_TOP_MARGIN below the top, and
# stands PLAYER_RADIUS above the floor the whirlwind stands on
WHIRL_LOWEST = 0xC00 + 0x164 + 1
# a breakable wall's parts stand across it on spheres round its position: it
# stands this far above its empty, so they reach down to the floor
WALL_RISE = 0x19A
# a sequenced prop starts once all its pressure switches are down (its
# subMode 0x1F: one bit each); stepping on one already down lifts them all
PRESSURE_SWITCHES = 5
SWITCH_CHUNK = 0  # FCSWITCH_CHUNK: the world animation every flame chunk switch resumes
# a war drum's WarDrumState.chunkAnim is both its world animation's id and the
# g_anLevelTriggerStateSlots slot it sets (a damage ground's [slot]): 0..9
DRUM_SLOTS = 10
DRUM_STATE = 0x28  # sizeof(WarDrumState)
DRUM_WAIT, DRUM_RELOAD = 0x04, 0x20  # WarDrumState.wait (the first beat's), .reload
DRUM_FIRST_WAIT = 2  # the originals' usual first wait: it beats at once
DRUM_RELOAD_TICKS = 114  # the originals' wait between beats (after BEAT_TICKS)
# WARDRUM_BEAT_TICKS: a beat sets the slot (and runs its animation) this long,
# then branches the animation back over WARDRUM_FADE_TICKS
DRUM_BEAT_TICKS, DRUM_FADE_TICKS = 0x64, 0x14
GIVER_STATE = 0x3C  # sizeof(SuperflameGiverState)
GIVER_KIND = 0x20  # SuperflameGiverState.kind (enum SuperflameGiverKind)
GIVER_PATH, GIVER_ALERT, GIVER_LINK = 0x28, 0x30, 0x34  # .path, .alert (circles), .link
# how long the superflame it grants lasts, by kind (g_nSpyroSuperflameTimer
# frames; SFGIVER_*_FRAMES): timed, endless, short, endless granted from farther
SUPERFLAME_FRAMES = (0x384, 0x9450C00, 0x30C, 0x9450C00)
# it grants once the player, facing it, comes this near (SFGIVER_GRANT_RANGE, _FAR)
GIVER_RANGE, GIVER_RANGE_FAR = 0xA8C, 0xD48
# a checkpoint is touched with the player this near across and up or down
# (CHECKPT_TOUCH_RANGE, _DZ); once touched it waits for them this far away
# (CHECKPT_REARM_RANGE), flashing CHECKPT_FLASH_FRAMES meanwhile
CHECKPOINT_RANGE, CHECKPOINT_DZ, CHECKPOINT_REARM, CHECKPOINT_FLASH = 0x380, 0x200, 0xA00, 0x30
# the flight HUD: a class holds FLIGHT_CLASS_TARGETS targets of one type, and
# the level at most FLIGHT_CLASSES classes; all of them taken ends the run
FLIGHT_CLASSES, FLIGHT_CLASS_TARGETS = 4, 8
FLIGHT_TIME = 30  # the clock's start (seconds) unless the scene says otherwise
TICKS_PER_SECOND = 60  # the flight clock's ticks
# per class, its tally icons' tint word (HudState.tint: the 0x0A tag and BGR,
# copied to tint presets 3..6): red, green, blue, yellow
FLIGHT_TINTS = (0x0A000080, 0x0A008000, 0x0A800000, 0x0A006060)
# the flight HUD's simple models (``resident_assets.load_asset``): each target
# kind's tally icon (``Kind.icon``), the time bonuses its targets pay out and
# the results' caret glyph
FLIGHT_SIMPLE: dict[int, str] = {
    387: "flight/tally_ring",  # ACTOR_TYPE_TALLY_ICON_RING
    388: "flight/tally_target",  # ACTOR_TYPE_TALLY_ICON_TARGET
    389: "flight/tally_chest",  # ACTOR_TYPE_TALLY_ICON_CHEST
    491: "flight/tally_flame",  # ACTOR_TYPE_TALLY_ICON_FLAME
    396: "flight/tally_cycler",  # ACTOR_TYPE_TALLY_ICON_CYCLER
    394: "flight/tally_bobber",  # ACTOR_TYPE_TALLY_ICON_BOBBER
    393: "flight/tally_banker",  # ACTOR_TYPE_TALLY_ICON_BANKER
    490: "flight/tally_rider",  # ACTOR_TYPE_TALLY_ICON_RIDER
    TIME_BONUS: "flight/time_bonus_1",
    TIME_BONUS + 1: "flight/time_bonus_2",
    TIME_BONUS + 2: "flight/time_bonus_3",
    GLYPH_CARET: "flight/caret",
}
PLANE_UNIT = 0x400  # a flight target's plane normal is this long
RING_RANGE = 2500  # a ring is flown through within this of its centre (and 0x200 of its plane)
TARGET_RANGE = 0x578  # likewise a flight target (FLIGHT_TARGET_HIT_RANGE)
PLANE_RANGE = 0x200  # FLIGHT_TARGET_PLANE_DIST


def plane_state(bonus: int) -> PlacedState:
    """TargetState of a ring or flight target: the plane it stands in (normal
    its facing, PLANE_UNIT long; the distance term), no helper yet, its time
    bonus ``bonus`` seconds and class 0 (``Level.build`` sets the class)."""

    def state(pos: Vec3, facing: int) -> bytes:
        a = facing * math.pi / 128
        n = (round(math.cos(a) * PLANE_UNIT), round(math.sin(a) * PLANE_UNIT), 0)
        w = -((n[0] * pos[0] + n[1] * pos[1] + n[2] * pos[2]) >> 10)
        return struct.pack("<7i", *n, w, 0, bonus, 0)

    return state


CYCLER_STATE = 0x44  # sizeof(CyclerState)
CYCLER_PATH, CYCLER_PATHS = 0x00, 0x04  # CyclerState.path (the one it flies), .paths[4]
CYCLER_INDEX = 0x14  # .pathIdx, which of them that is
PATH_CUR = 0x01  # PathData.cur, the node it is at
CYCLER_REWARD, CYCLER_TALLY, CYCLER_STEP = 0x18, 0x1C, 0x40  # .reward, .tally, .legStep
CYCLER_ROUTES = 4  # it flies paths[0..3] in turn (CyclerState.pathIdx & 3)
CYCLER_LEG_FRAMES = 10  # TweenActorAlongPath's legFrames: updates from one point to the next
# CyclerState.legStep at the start, as the originals': past a leg, so its first
# update snaps it onto its first path's first point
CYCLER_FIRST_STEP = 0x10


BOBBER_STATE = 0x24  # sizeof(BobberState)
BOBBER_REWARD, BOBBER_TALLY, BOBBER_HOME = 0x00, 0x04, 0x0C  # .reward, .tally, its home point
BOBBER_PHASE = 0x08  # BobberState.phase: ticks into its bob
# it bobs BOBBER_LIFT above its home's height, by half the cosine table's 0x1000 either way,
# once every BOBBER_PERIOD ticks (BobberState.phase), starting at the top
BOBBER_LIFT, BOBBER_SWING, BOBBER_PERIOD = 0x800, 0x800, 0x1E0
# a struck one's spin-off part: thrown from 0x400 above it, spinning, until it lands
# or SPINOFF_TICKS pass
SPINOFF_TICKS = 0x78

# FloatingBarrelState (0x18 bytes): timer, blast, rider, heading, sink, link
# (-1: no holder; the originals' all name their mount or carried thrower), scorch band
BARREL_STATE = struct.pack("<2h3iih2x", 0, 0, 0, 0, -0xC, -1, 0)
BARREL_LINK = 0x10
BARREL_FUSE_TICKS = 0x3C  # flamed, it bursts this many ticks on
BARREL_BLAST_TICKS = 8  # its blast grows this many updates, then it is gone
BARREL_PUSH_RANGE = 0x1000  # the blast pushes the player within this, harder the nearer

# SinkingBlockState: the escort it cages (``Kind.ref``), its sink depth
SINKBLK_STATE = bytes(8)
ESCORT_STATE = 0x24  # sizeof(FormationEscortState)
# FormationEscortState.leader (its whirlwind), .partner (the lead escort; -1: it
# leads), .path, .timer, .slot (its place in the ring: the lead 0, its wings 1, 2)
ESCORT_LEADER, ESCORT_PARTNER, ESCORT_PATH, ESCORT_TIMER, ESCORT_SLOT = 0, 4, 8, 0x18, 0x1C
ESCORT_WINGS = 2  # a lead breaks away once both its wings hold (ESCORT_WINGS_HELD)
# TweenActorAlongPath's step counter at the start, as the originals': past a leg,
# so once freed its first update snaps it onto its path's first point
ESCORT_FIRST_STEP = 0xFF
ESCORT_LEG_FRAMES = 0x20  # ESCORT_TWEEN_SPEED: updates from one point to the next
ESCORT_RING = 0x600  # ESCORT_RING_RADIUS: it rings its whirlwind this far out
ESCORT_HOVER = 0x200  # it hovers this far above its whirlwind's empty
ESCORT_BREAK_RANGE = 0x1800  # the lead breaks away with the player this near its whirlwind
ESCORT_BREAK_TICKS = 0x78  # breaking away, it spirals up this long, then bursts
# WhirlwindState.flags, .idx: a gated whirlwind (WHIRL_F_GATED) waits on its owner;
# a lead escort's is the escort itself, which no gate check knows, so it stays off
# until the lead breaks away and sets its flags to WHIRL_F_MARK alone
WHIRL_FLAGS, WHIRL_OWNER = 8, 0x10
WHIRL_GATED = 0x08
WHIRL_IDLE = 0x02  # WHIRL_F_IDLE: off until the player comes near, then on after a while
# an idle whirlwind wakes WHIRL_WAKE_DELAY after the player comes within WHIRL_WAKE_RANGE (and
# 0x400 up or down), and idles again WHIRL_IDLE_DELAY after its last lift
WHIRL_WAKE_RANGE, WHIRL_WAKE_DELAY, WHIRL_IDLE_DELAY = 0x1000, 0xB4, 0x78
WHIRL_KEY_RANGE = 0x1C00  # a whirlwind gated on a taken key starts with the player this near


def escort_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A formation escort's FormationEscortState (leading, slot 0; its leader,
    partner and slot the importer's) followed by its PathData (count, cur, pad,
    dir -1, 0x10-byte nodes), as the original levels lay it out."""
    st = bytearray(ESCORT_STATE)
    struct.pack_into("<i", st, ESCORT_PARTNER, -1)
    struct.pack_into("<i", st, ESCORT_TIMER, ESCORT_FIRST_STEP)
    return bytes(st) + _path_data(nodes), {ESCORT_PATH: ESCORT_STATE}


# a hub's balloon: BALLOON_INIT keeps its rest height in its state's first word, then it
# bobs 0x100 units about it (g_anSineLut >> 4); 0x10 bytes, as the originals'
BALLOON_STATE = bytes(0x10)
BALLOON_BANK = 0x4000  # the bank the balloonist cutscene copies its balloon's model into
BALLOON_HOSTS = _indices(0, 1, 6, 7, 8, 12, 18, 24, 30)
# a balloonist's state: its balloon's index in the actor list (the cutscene's record)
BALLOONIST_STATE = bytes(4)
# the hubs, each with its own balloonist type (BALLOONIST + hub / 10 - 1)
HUBS = (10, 20, 30, 40, 50, 60)
HINT_HUB, HINT_LEVELS = 30, (11, 21, 22)  # whose balloonist may fly to an egg thief's level
# TALKER_TALK_RANGE: the player, on foot and facing a balloonist that faces them, talks to it
TALK_RANGE = 0x780
TALK_REARM = 0x1000  # TALKER_REARM_RANGE: it talks again only once the player is this far


BANKER_STATE = 0x34  # sizeof(RollerState)
BANKER_PATH, BANKER_REWARD, BANKER_TALLY = 0x00, 0x04, 0x08  # RollerState.path, .reward, .tally
BANKER_STEP = 0x2C  # RollerState.legStep
# TweenActorAlongPath's legFrames: updates from one point to the next, flying
# (TWEEN_FLY) on levels 15 and 45; on level 35 slower and level (the legs'
# height dropped: it keeps the height it starts at)
BANKER_LEG_FRAMES, BANKER_FLAT_LEG_FRAMES = 0xC, 0x16
# RollerState.legStep at the start, as the originals': its first update finds
# the path's point nearest it (across, if any within 30000 units) and, past a
# leg, snaps onto it
BANKER_FIRST_STEP = 0x10
BANKER_SPARKS = 9  # a struck one throws three each of types 481..483

SMOKER_STATE = 0x18  # sizeof(SmokerState): path, legStep, legVec, timer
SMOKER_PATH, SMOKER_STEP = 0x00, 0x04
SMOKER_LEG_FRAMES = 0x10  # TweenActorAlongPath's legFrames (TWEEN_FLY)
# SmokerState.timer once blasted: updates till an engine, a car bursts
ENGINE_BURST, CAR_BURST = 0x14, 0xF
# RiderState: reward, tally (class), host (its car's index), timer; struck by a
# flame it bursts at once (by a supercharge after RIDER_SUPER_TICKS updates),
# blasting all within RIDER_BLAST
RIDER_REWARD, RIDER_TALLY, RIDER_HOST = 0x00, 0x04, 0x08
RIDER_SUPER_TICKS, RIDER_BLAST = 0xA, 0x1000


def smoker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """An engine's or a car's SmokerState (its path; legStep a whole leg, so
    its first update snaps it onto the path's first point, then flies on)
    followed by its PathData, as the originals lay it out (theirs start part
    way round: their cursor at the point each stands on)."""
    st = bytearray(SMOKER_STATE)
    struct.pack_into("<i", st, SMOKER_STEP, SMOKER_LEG_FRAMES)
    return bytes(st) + _path_data(nodes), {SMOKER_PATH: SMOKER_STATE}


JUMPS = ("low", "mid", "high")  # PATH_JUMP_LOW, _MID, _HIGH: a path node's low two bits, from 1
NODE_SPEED = 0xFFC  # PATH_NODE_SPEED: the bits of a path node's speed


class Waypoint(tuple[int, int, int]):
    """A path point and its node's flags word: the jump and speed its walker
    makes for it with (PATH_NODE_JUMP, PATH_NODE_SPEED), for the types whose
    code reads them (``Kind.gaits``)."""

    flags: int

    def __new__(cls, at: Vec3, flags: int = 0) -> Waypoint:
        self = super().__new__(cls, at)
        self.flags = flags
        return self


def _path_data(nodes: list[Vec3]) -> bytes:
    """PathData: count, cur 0, pad, dir -1, then 0x10-byte nodes (a point, its
    flags: a ``Waypoint``'s)."""
    head = struct.pack("<BB4xh", len(nodes), 0, -1)
    flags = [n.flags if isinstance(n, Waypoint) else 0 for n in nodes]
    return head + b"".join(struct.pack("<4i", *n, f) for n, f in zip(nodes, flags, strict=True))


def cycler_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A cycling flight target's CyclerState (flying its first path, a 3 s
    time bonus, class 0: ``Level.build`` sets it) followed by a PathData per
    route; ``paths[k]`` is route ``k`` (fewer than CYCLER_ROUTES repeat in
    turn). The originals lay out a fifth copy of the path it starts on; this
    one starts on ``paths[0]`` itself (``cycler_begins``: another)."""
    st = bytearray(CYCLER_STATE)
    struct.pack_into("<i", st, CYCLER_REWARD, 3)
    struct.pack_into("<i", st, CYCLER_STEP, CYCLER_FIRST_STEP)
    blocks, at = b"", []
    for nodes in routes:
        at.append(len(st) + len(blocks))
        blocks += _path_data(nodes)
    pointers = {CYCLER_PATH: at[0]}
    pointers |= {CYCLER_PATHS + 4 * k: at[k % len(at)] for k in range(CYCLER_ROUTES)}
    return bytes(st) + blocks, pointers


def cycler_begins(
    state: bytes, pointers: dict[int, int], route: int, point: int
) -> tuple[bytes, dict[int, int]]:
    """A cycling flight target's state starting at ``point`` of ``route``: its
    first update snaps it onto its path's current node, and the next route in
    turn starts from its own first."""
    st = bytearray(state)
    struct.pack_into("<i", st, CYCLER_INDEX, route)
    path = pointers[CYCLER_PATHS + 4 * route]
    st[path + PATH_CUR] = point
    return bytes(st), {**pointers, CYCLER_PATH: path}


def banker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A banking flight target's RollerState (its path, a 3 s time bonus,
    class 0: ``Level.build`` sets it; legStep past a leg, not yet placed on
    its path) followed by its PathData, as the originals lay it out."""
    st = bytearray(BANKER_STATE)
    struct.pack_into("<i", st, BANKER_REWARD, 3)
    struct.pack_into("<i", st, BANKER_STEP, BANKER_FIRST_STEP)
    return bytes(st) + _path_data(nodes), {BANKER_PATH: BANKER_STATE}


def walker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """WalkerState (path, timer, tgtIdx = -1: no partner, heading, speeds)
    followed by its PathData (count, cur, pad, dir -1, 0x10-byte nodes)."""
    head = struct.pack("<6i", 0, 0, -1, 0, 0, 0)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0: len(head)}


def path_walker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A path walker's PathState head (home its first node, the path, turning
    back at the ends) followed by its PathData (count, cur, pad, dir -1,
    0x10-byte nodes), as the original levels lay it out."""
    head = struct.pack("<3i2i", *nodes[0], 0, 0)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0x0C: len(head)}


LOBBER_RELOAD = (
    0x50  # BombLobberState.reload: frames between lobs (the original levels' 0x50 / 0x3C)
)
SHEPHERD_STATE = 0x4C  # sizeof(ShepherdState)
SHEPHERD_POST = 0x14  # ShepherdState.post (enum ShepherdPost)
SHEPHERD_PATH, SHEPHERD_PARTNER, SHEPHERD_PARTNER2 = 0x00, 0x24, 0x28  # .path, .partner, .partner2
SHEPHERD_DONE, SHEPHERD_RANGE = 0x3C, 0x48  # .doneFlag (its group's), .range (in 1024s)
SHEPHERD_POSTS = (0, 1, 2, 3, 4, 5, 6, 7, 9, 10)  # enum ShepherdPost
SHEPHERD_LEAPER, SHEPHERD_COVER = 5, 10  # SHEPHERD_POST_LEAPER, _COVER
# the posts with a path (run path, leaper, pair patrol, patrol), the ones with a partner
# (thrower, leaper, pair patrol, cover)
SHEPHERD_PATHED, SHEPHERD_PARTNERED = (1, 5, 6, 7), (4, 5, 6, 10)
SHEPHERD_THROW = 315  # ACTOR_TYPE_SHEPHERD_THROW: the crook it throws
SHEPHERD_SWING_END = 0x1C  # SHEPHERD_SWING_END_FRAME: its swing lasts until this frame


def shepherd_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """ShepherdState: home the importer's (``Kind.home``), heading -1 (its
    own), the guard post, no partners (-1), nothing else yet; followed, with a
    path, by its PathData."""
    st = bytearray(SHEPHERD_STATE)
    struct.pack_into("<i", st, 0x10, -1)
    struct.pack_into("<2i", st, SHEPHERD_PARTNER, -1, -1)
    struct.pack_into("<i", st, SHEPHERD_RANGE, 0xB)  # as the originals'
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {SHEPHERD_PATH: SHEPHERD_STATE}


def shepherd_check(state: bytes) -> str | None:
    """Why a shepherd's state cannot work: its post needs a path or partners."""
    post, partner = (
        struct.unpack_from("<i", state, at)[0] for at in (SHEPHERD_POST, SHEPHERD_PARTNER)
    )
    if post in SHEPHERD_PATHED and len(state) == SHEPHERD_STATE:
        return f"a shepherd at post {post} needs a `path`"
    if post in SHEPHERD_PARTNERED and partner == -1:
        return f"a shepherd at post {post} needs its `partner`"
    if post == SHEPHERD_COVER and struct.unpack_from("<i", state, SHEPHERD_PARTNER2)[0] == -1:
        return "a covering shepherd (post 10) needs a second partner: its `friend`"
    return None


SWOOP_STATE = 0x38  # sizeof(SwoopState)
SWOOP_RANGE, SWOOP_KIND, SWOOP_ALERT = 0x14, 0x2C, 0x30  # SwoopState.range, .kind, .alert
SWOOP_DEFAULT_RANGE = 0x10  # SwoopState.range (in 1024s): the originals' 0xE..0x18
# SwoopState.kind: weaving to a random side each dive (SWOOP_KIND_RANDOM, level
# 22's), always to one side (0 or 1), or straight at the player's height
# (SWOOP_KIND_STRAIGHT, level 21's)
SWOOP_KINDS = (-1, 0, 1, 2)
SWOOP_LAUNCH_HOLD = 0xB  # the launch holds it still until this frame


def swooper_state(pos: Vec3, facing: int) -> bytes:
    """SwoopState: heading -1 (its own), home where it hovers, its range, a
    random weave; its alert pointer (``Kind.shared``) the builder's to set."""
    st = bytearray(SWOOP_STATE)
    struct.pack_into("<i3ii", st, 0x04, -1, *pos, SWOOP_DEFAULT_RANGE)
    struct.pack_into("<i", st, SWOOP_KIND, -1)
    return bytes(st)


SINGER_STATE = 0x68  # sizeof(PathWalkerState)
SINGER_CHUNK, SINGER_PERIOD = 0x30, 0x34  # PathWalkerState.chunkAnim, .period
SINGER_PARTNER = 0x44  # PathWalkerState.partner (-1: none)
SINGER_ROLE = 0x04  # PathWalkerState.mode (enum SingerRole)
SINGER_PAIRED, SINGER_TWO_GATE = 2, 4  # SINGER_ROLE_PAIRED, _TWO_GATE
SINGER_GATES = (1, 2)  # SINGER_CHUNK_GATE_A, _B
SINGER_LONG_SING = 0x1C2  # SINGER_PAIRED_SING_TICKS: both roles' song (not ``period``)
SINGER_DEFAULT_SING = 0x78  # PathWalkerState.period: the originals' 0x78..0x1C2
SINGER_SING_END = 0x50  # SINGER_SING_END_TICKS: its last verse, after its period


def singer_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A singing path walker's PathWalkerState (role SINGER_ROLE_PLAIN, no
    partner, no rider, singing SINGER_DEFAULT_SING frames; its world
    animation's id the builder's to set) followed by its PathData (count,
    cur, pad, dir -1, 0x10-byte nodes), as the original levels lay it out."""
    st = bytearray(SINGER_STATE)
    struct.pack_into("<i", st, SINGER_PERIOD, SINGER_DEFAULT_SING)
    struct.pack_into("<i", st, SINGER_PARTNER, -1)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return bytes(st) + path, {0x08: len(st)}


def singer_check(state: bytes) -> str | None:
    """Why a singing path walker's state cannot work: a paired one needs its partner."""
    role, partner = (struct.unpack_from("<i", state, at)[0] for at in (SINGER_ROLE, SINGER_PARTNER))
    if role == SINGER_PAIRED and partner == -1:
        return "a paired singer (role 2) needs its `partner`"
    return None


CHARGER_STATE = 0x60  # sizeof(ChargingGuardState)
CHARGER_STANCE, CHARGER_HOME, CHARGER_RANGE = 0x00, 0x04, 0x14  # .mode, .vec, .range
CHARGER_PATH, CHARGER_LOCK, CHARGER_TARGET = 0x18, 0x40, 0x48  # .path, .chargeLock, .target
CHARGER_FILTER, CHARGER_LURK, CHARGER_SPEED = 0x4C, 0x58, 0x5C  # .filter, .lurk, .speedOverride
CHARGER_CHARGE_SPEED = 0x15E  # its charge's speed unless .speedOverride
# charging, it tramples (a supercharge's hit) lurkers and its filter type ahead within
# CHARGER_TRAMPLE (0x19 of 0x100 off its heading); a lurking one is gone at once with the
# player within CHARGER_LURK_RANGE at its first update
CHARGER_TRAMPLE, CHARGER_LURK_RANGE = 0x7D0, 0x2000
# ChargingGuardState.mode (enum ChargerRole): what it does until it charges: stands
# facing the player (CHARGER_ROLE_STAND), walks to random points of its path
# (_PATROL), or holds still and charges once the player nears its path's second or
# third point (_POST); not following a target (_FOLLOW, level 42's, its gunner's)
CHARGER_STAND, CHARGER_PATROL, CHARGER_POST = 0, 1, 2
CHARGER_FOLLOW = 3  # CHARGER_ROLE_FOLLOW: walks after its target; once it charges, patrols
CHARGER_STANCES = (CHARGER_STAND, CHARGER_PATROL, CHARGER_POST)
# the least each reads
CHARGER_PATH_POINTS = {CHARGER_PATROL: 2, CHARGER_POST: 3, CHARGER_FOLLOW: 2}
CHARGER_DEFAULT_RANGE = 0xC  # ChargingGuardState.range (in 1024s): the originals' 7..0x14
CHARGER_RAM_DRAG_FRAME = 4  # its ram starts slowing at this frame
CHARGER_KNOCK_SPIN_FRAMES = 5  # knocked, it spins for its first frames


def charging_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A charging guard's ChargingGuardState (standing, its sight range, no
    target; its home point the importer's, ``Kind.home``, its charge lock
    ``Kind.shared``) followed by its PathData (count, cur, pad, dir -1,
    0x10-byte nodes), as the original levels lay it out."""
    st = bytearray(CHARGER_STATE)
    struct.pack_into("<i", st, CHARGER_RANGE, CHARGER_DEFAULT_RANGE)
    struct.pack_into("<i", st, CHARGER_TARGET, -1)
    if not nodes:
        return bytes(st), {}
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return bytes(st) + path, {CHARGER_PATH: len(st)}


def charging_guard_check(state: bytes) -> str | None:
    """Why a charging guard's state cannot run (its stance reads more path
    points than it has), or None."""
    stance = struct.unpack_from("<i", state, CHARGER_STANCE)[0]
    points = state[CHARGER_STATE] if len(state) > CHARGER_STATE else 0
    least = CHARGER_PATH_POINTS.get(stance, 0)
    if points < least:
        what = "with a `leader` it" if stance == CHARGER_FOLLOW else f"stance {stance}"
        return f"{what} needs a path of {least} or more points; it has {points}"
    return None


CPGUARD_STATE = 0x30  # sizeof(ChasingPathGuardState)
# ChasingPathGuardState.home (where it stands), .timer, .path, .node (-1: from its
# path's current point), .onPath (0: it stands at home)
CPGUARD_HOME, CPGUARD_TIMER, CPGUARD_PATH, CPGUARD_NODE, CPGUARD_ON_PATH = 0, 0xC, 0x1C, 0x20, 0x24
CPGUARD_SIGHT = 0x800  # CPGUARD_SIGHT_RANGE (and _DZ): it sees a player this near
CPGUARD_CHASE_FRAMES = 0x78  # it gives up a chase after this long


def chasing_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A chasing path guard's ChasingPathGuardState (its home the importer's,
    ``Kind.home``; timer 0xFF and node -1 as the originals'; on its path when
    it has one) followed by its PathData (count, cur, pad, dir -1, 0x10-byte
    nodes), as the original levels lay it out."""
    st = bytearray(CPGUARD_STATE)
    struct.pack_into("<i", st, CPGUARD_TIMER, 0xFF)
    struct.pack_into("<i", st, CPGUARD_NODE, -1)
    if not nodes:
        return bytes(st), {}
    struct.pack_into("<i", st, CPGUARD_ON_PATH, 1)
    return bytes(st) + _path_data(nodes), {CPGUARD_PATH: CPGUARD_STATE}


CRAM_STATE = 0x4C  # sizeof(ChargingRamState)
# ChargingRamState.mode (nonzero: starts awake), .home (the importer's), .heavy (it
# always drops its death drop, as most originals')
CRAM_AWAKE, CRAM_HOME, CRAM_HEAVY = 0x04, 0x24, 0x44
CRAM_BUTT_RANGE, CRAM_BIG_BUTT_RANGE = 0x708, 0x5DC  # it butts a player this near
CRAM_REAR_RANGE = 0x2000  # an awake one rears at a player this near facing it
CRAM_LEASH = 0x2800  # a charge gives up this far from home


def _charging_ram_state() -> bytes:
    """ChargingRamState: asleep (grazing), heavy; its home the importer's."""
    st = bytearray(CRAM_STATE)
    struct.pack_into("<i", st, CRAM_HEAVY, 1)
    return bytes(st)


YAK_STATE = 0x14  # sizeof(ChargingYakState)
TRAM_STATE = 0x24  # sizeof(ToughRamState)
TRAM_DROP = 0x14  # ToughRamState.dropPos: where its drop falls if staggered off a ledge
TRAM_HITS = 4  # the charges that knock a tough ram away
YAK_ROUSE_RANGE = 0x1C00  # a player this near (and 0x5DC up or down) rouses it
YAK_BUTT_RANGE, TRAM_BUTT_RANGE = 0xCE4, 0xFA0  # roused, it butts a player this near
YAK_CALM_RANGE = 0x2000  # it settles once the player is this far


SHOOTER_STATE = 0x38  # sizeof(ShooterState)
# ShooterState.home (a point), .path, .mode (its ShooterRole), .range (in 1024s)
SHOOTER_HOME, SHOOTER_PATH, SHOOTER_ROLE, SHOOTER_RANGE = 0x00, 0x0C, 0x14, 0x30
SHOOTER_ROLES = (0, 1)  # SHOOTER_ROLE_DOZER, _GUARD
SHOOTER_WAKE_RANGE = 0x2800  # a dozer wakes with the player this near (and 0x3E8 up or down)
SHOOTER_GUARD_FIRE = 0x2000  # a guard fires inside this, and ducks from here to + 0x1C00
SHOOTER_ADVANCE_STOP = 0x800  # an advancing shooter stops with the player this near


def shooter_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A shooter's ShooterState (dozing, no range; its home the importer's,
    ``Kind.home``) followed by its PathData (count, cur, pad, dir -1,
    0x10-byte nodes), as the original levels lay it out."""
    st = bytes(SHOOTER_STATE)
    if not nodes:
        return st, {}
    return st + _path_data(nodes), {SHOOTER_PATH: len(st)}


def shooter_check(state: bytes) -> str | None:
    """Why a shooter's state cannot run (a range, which advances it along
    its path, with no path of 2 or more points), or None."""
    range_ = struct.unpack_from("<i", state, SHOOTER_RANGE)[0]
    points = state[SHOOTER_STATE] if len(state) > SHOOTER_STATE else 0
    if range_ and points < 2:
        return f"a range advances it along its path, which needs 2 or more points; it has {points}"
    return None


LUNGE_STATE = 0x60  # sizeof(LungeState)
# LungeState.home (a point), .hits (the flames it takes before the knocking one),
# .heading (-1: set to its facing at first), .flag (a word the scene's lungers share)
LUNGE_HOME, LUNGE_HITS, LUNGE_HEADING, LUNGE_FLAG = 0x08, 0x30, 0x34, 0x40
LUNGE_GUARD = 0x04  # LungeState.guard: 1..3 make where a flame finds it its new home
LUNGE_SET = 7  # each flame but the last moves its animations on by this (LungeState.anim)
LUNGER_AIM_RANGE = 0x898  # it leaps at a player this near
LUNGER_WAIT = 0x78  # home again, it waits this long before it leaps again


def _lunger_state() -> bytes:
    """A lunger's LungeState: as the originals', with one hit before the last,
    its heading -1 (its facing, once idle) and the originals' unread words."""
    st = bytearray(LUNGE_STATE)
    struct.pack_into("<3i", st, 0x20, 0xBB8, -1, -1)
    struct.pack_into("<i", st, LUNGE_HITS, 1)
    struct.pack_into("<i", st, LUNGE_HEADING, -1)
    struct.pack_into("<i", st, LUNGE_FLAG + 4, 0x8C)
    return bytes(st)


RAM_KIND, RAM_PARTNER, RAM_TARGET = 0x1C, 0x20, 0x24  # RoamingRamState.mode, .partner, .target
RAM_PATH_KIND = 1  # RAMKIND_PATH: runs its path once, then wakes its partner
RAM_STATE = 0x48  # sizeof(RoamingRamState)
RAM_SLOT, RAM_BOX = 0x28, 0x2C  # RoamingRamState.triggerSlot, .box (a TriggerBox)
TRIGGER_BOX = 0x18  # sizeof(TriggerBox): x, y, z, halfWidth, halfDepth, yaw


def ram_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A roaming ram's RoamingRamState (its first waypoint in the leading
    words, the wandering kind, no partner, no target, no trigger slot, an
    unused box) followed by its PathData (count, cur, pad, dir -1, 0x10-byte
    nodes), as the original levels lay it out."""
    st = bytearray(RAM_STATE)
    struct.pack_into("<3i", st, 0, *nodes[0])
    struct.pack_into("<3i", st, 0x20, -1, -1, -1)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return bytes(st) + path, {0x0C: RAM_STATE}


def trigger_box(lo: Vec3, hi: Vec3) -> bytes:
    """A TriggerBox (IsPointInRotatedBox) over the bounds ``lo``..``hi`` across:
    their centre, half their width (x) and depth (y), no turn."""
    centre = tuple((a + b) // 2 for a, b in zip(lo, hi, strict=True))
    return struct.pack("<6i", *centre, (hi[0] - lo[0]) // 2, (hi[1] - lo[1]) // 2, 0)


PATROLLER_STATE = 0x34  # sizeof(PathState) as a path patroller uses it (to startDelay)


def path_patroller_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A path patroller's PathState (home its first node, the path, the rest
    zero: speed, timers) followed by its own PathData (count, cur, pad, dir -1,
    0x10-byte nodes), as the original levels lay it out; it starts at node 0."""
    head = struct.pack("<3ii", *nodes[0], 0).ljust(PATROLLER_STATE, b"\0")
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0x0C: len(head)}


PATHGUARD_STATE = 0x28  # sizeof(PathGuardState)
PATHGUARD_FLAGS, PATHGUARD_PARTNER = 0x04, 0x18  # PathGuardState.flags, .partner
PATHGUARD_RING = 1  # PATHGUARD_F_RING: circles path node 0 opposite its partner
PATHGUARD_TURN = 0x20  # PathGuardState.angle: the ring's heading offset (the originals' ±0x20)
PATHGUARD_ANGLE, PATHGUARD_TIMER = (
    0x0C,
    0x10,
)  # PathGuardState.angle, .timer (its first throw's delay)


def path_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A path guard's PathGuardState (no partner, its hold node the path's
    last) followed by its own PathData (count, cur, pad, dir -1, 0x10-byte
    nodes), as the original levels lay it out."""
    words = (0, 0, 0, PATHGUARD_TURN, 0, len(nodes) - 1, -1, 0, 0, 0)
    head = struct.pack("<10i", *words)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0: len(head)}


def thief_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """ThiefState for a thief that flees round its path (a ring), followed
    by its PathData (count, cur, pad, dir +1, 0x10-byte nodes)."""
    head = _thief(THIEF_FLEE)
    path = struct.pack("<BB4xh", len(nodes), 0, 1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return head + path, {0: len(head)}


def _thief(mode: int) -> bytes:
    """ThiefState: no path yet, behaviour ``mode``, waking within THIEF_RANGE."""
    st = bytearray(THIEF_STATE)
    struct.pack_into("<i", st, 0x08, mode)
    struct.pack_into("<i", st, 0x2C, THIEF_RANGE)
    return bytes(st)


WANDER_SPEED = 20  # world units per tick
WANDER_LEASH = 3  # walks home once this far (0x400 units) from its spot


def wanderer(size: int) -> PlacedState:
    """A wandering critter's state of ``size`` bytes: a WanderBlock (home its
    spot, heading its facing) and zeros (UpdateActorWander)."""

    def state(pos: Vec3, facing: int) -> bytes:
        st = bytearray(size)
        struct.pack_into("<3i", st, 0, *pos)  # home: where a respawner brings it back
        # speed, turn rate, contact radius, re-pick 30..90 ticks, jitter
        # 16..64, leash; no weave
        st[0x0C:0x16] = bytes((WANDER_SPEED, 6, 100, 30, 90, 16, 64, WANDER_LEASH, 0, 0))
        st[0x18], st[0x19] = facing, 1  # heading, weave direction
        return bytes(st)

    return state


# an open seed pod holds its prize SEEDPOD_PRIZE_HOVER above it, bobbing by a third of
# the sine table's 0x1000 either way, taken by a player within SEEDPOD_PRIZE_RANGE
# across (and -0xDF..+0x1DF of its height); it closes after SEEDPOD_OPEN_TICKS
POD_HOVER, POD_RANGE, POD_OPEN_TICKS = 0x1A4, 0x1E0, 0x56
# SpinChestState.speed: each flame adds SPINCHEST_FLAME_SPIN (at most one every
# SPINCHEST_FLAME_COOLDOWN frames); it spins down 1 a frame to SPINCHEST_MIN_SPEED and
# bursts past SPINCHEST_BURST_SPEED
SPIN_FLAME, SPIN_COOLDOWN, SPIN_MIN, SPIN_BURST = 0x64, 0x10, 0x18, 0xE0
# its lid flies at the hittable actor best lined up with the player's line through it
# (within 0x180 of 0x1000), LID_TARGET_MIN_RANGE..MAX_RANGE away across and
# LID_TARGET_DZ up or down; else straight away from the player
LID_MIN_RANGE, LID_MAX_RANGE, LID_BLAST = 0x1000, 0x3000, 0x400
SAVE_STATE = 0x28  # sizeof(SaveHostState)
SAVE_ARMER, SAVE_ANCHOR = 0, 4  # SaveHostState.armer (a wisp statue), .anchor (a checkpoint)
# it waits for the player SAVEHOST_REARM_RANGE from its anchor, then for its statue's
# rescue; it pops in with the player within SAVEHOST_APPEAR_RANGE (and _DZ up or
# down) and opens the save menu once they idle within SAVEHOST_PROMPT_RANGE (and _DZ)
# of the anchor; it pops out past SAVEHOST_HOVER_LEASH
SAVE_REARM, SAVE_APPEAR, SAVE_PROMPT, SAVE_LEASH = 0xA00, 0x2000, 0x400, 0x2400
STATUE_PARTNER = 0x20  # DragonStatueState.partner: its checkpoint (-1: none)
# RespawnState: the type it brings back, its timer, its period (the originals' 0x12C);
# every period it brings back each gone actor of that type whose home (its state's
# first three words) is over RESPAWN_RANGE from the player
RESPAWN_TYPE, RESPAWN_PERIOD, RESPAWN_RANGE = 0, 8, 0x6000
RESPAWN_TICKS = 0x12C
BIRD_STATE = 0x20  # sizeof(CirclingBirdState): home (where it perches), the rest its own
# it takes off with the player within BIRD_RANGE, circles over them BIRD_TICKS (0x400..0x5FF
# out, level with their centre), flies home and lands, and rests BIRD_TICKS
BIRD_RANGE, BIRD_TICKS = 0x800, 0x78
BGUARD_STATE = 0x48  # sizeof(BoltGuardState)
BGUARD_CUE, BGUARD_PATH, BGUARD_RANGE, BGUARD_LINK = 0x00, 0x1C, 0x20, 0x28  # .mode, .path, ...
BGUARD_BOX = 0x30  # BoltGuardState.box: the player inside it cues a run too
BGUARD_WATCH_CUE, BGUARD_RUN_CUE = 0, 1  # BGUARD_CUE_NONE, _RUN: runs its path once cued
BGUARD_LINK_CUE = 2  # BGUARD_CUE_LINK: once cued, fires at its link, then on along the rams'
BGUARD_DEFAULT_RANGE = 0xC  # BoltGuardState.range (in 1024s): the originals' 7..0x11
# it winds up and fires with the player within BGUARD_FIRE_RANGE (and _DZ up or down):
# a pair of bolts every BGUARD_VOLLEY_GAP for BGUARD_FIRE_TICKS, then reloads
BGUARD_FIRE_RANGE, BGUARD_FIRE_DZ, BGUARD_RELOAD = 0xFA0, 0x320, 0xB4
BOLT_RANGE = 0x15E * 0x1E  # AIMBOLT_SPEED a tick for BGUARD_BOLT_LIFE
BGUARD_RUN_STOP = 0xC00  # BGUARD_RUN_STOP_RANGE: a running guard stops with the player this near


def bolt_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A bolt guard's BoltGuardState (watching, or with a path cued to run it
    once the player comes within its range; no link, an empty trigger box)
    followed by its PathData, as the original levels lay it out."""
    st = bytearray(BGUARD_STATE)
    struct.pack_into("<i", st, BGUARD_RANGE, BGUARD_DEFAULT_RANGE)
    struct.pack_into("<i", st, BGUARD_LINK, -1)
    if not nodes:
        return bytes(st), {}
    struct.pack_into("<i", st, BGUARD_CUE, BGUARD_RUN_CUE)
    return bytes(st) + _path_data(nodes), {BGUARD_PATH: BGUARD_STATE}


def bolt_guard_aims(state: bytes, rams: list[int]) -> bytes:
    """A bolt guard's ``state`` given the rams it shoots (``shot_by``), the
    first its link (each ram's partner is the next, ``Kind.chain``)."""
    expect(len(state) == BGUARD_STATE, "a bolt guard shoots rams or runs a path, not both")
    st = bytearray(state)
    struct.pack_into("<i", st, BGUARD_CUE, BGUARD_LINK_CUE)
    struct.pack_into("<i", st, BGUARD_LINK, rams[0])
    return bytes(st)


def bolt_guard_check(state: bytes) -> str | None:
    """Why a bolt guard's state cannot work: cued to run (a ``trigger``) it
    needs a path."""
    if (
        struct.unpack_from("<i", state, BGUARD_CUE)[0] == BGUARD_RUN_CUE
        and len(state) == BGUARD_STATE
    ):
        return "a bolt guard with a trigger runs its path: give it a path"
    return None


SENTRY_STATE = 0x34  # sizeof(SentryState): home 0x00, alert (a shared word's pointer) 0x30
SENTRY_ALERT = 0x30
# it engages a player within SENTRY_ENGAGE_RANGE (and _DZ), lunges within
# SENTRY_LUNGE_RANGE lined up, knocking back one within SENTRY_HIT_RANGE; it gives up
# when they turn away or it strays SENTRY_LEASH from home
SENTRY_ENGAGE, SENTRY_LUNGE, SENTRY_HIT, SENTRY_LEASH = 0x2800, 0xED8, 0x5DC, 0x2800
WARD_STATE = 0x48  # sizeof(WardState): home 0x00, role 0x34, path 0x38, ring radius 0x3C
WARD_ROLE, WARD_PATH, WARD_RADIUS, WARD_LINK = 0x34, 0x38, 0x3C, 0x40
WARD_SENTRY, WARD_PATROL, WARD_RING = 0, 1, 2  # enum WardRole
# a sentry ward walks at a player within WARD_ADVANCE_RANGE (and 0x320 up or down); any
# ward shoves one within WARD_SHOVE_RANGE ahead; it gives up WARD_LEASH from home
WARD_ADVANCE, WARD_SHOVE, WARD_LEASH = 0x2000, 0x800, 0x2800


def ward_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A patrol ward's WardState (a sentry; with a path, patrolling it, its ring
    radius the distance from its first point to its second; no link) followed
    by its PathData, as the original levels lay it out."""
    st = bytearray(WARD_STATE)
    struct.pack_into("<i", st, WARD_LINK, -1)
    if not nodes:
        return bytes(st), {}
    struct.pack_into("<i", st, WARD_ROLE, WARD_PATROL)
    if len(nodes) > 1:
        (x0, y0, _), (x1, y1, _) = nodes[:2]
        struct.pack_into("<i", st, WARD_RADIUS, round(math.hypot(x1 - x0, y1 - y0)))
    return bytes(st) + _path_data(nodes), {WARD_PATH: WARD_STATE}


SQUIRE_STATE = 0x24  # sizeof(Follower)
SQUIRE_PATH, SQUIRE_RADIUS, SQUIRE_LINK, SQUIRE_HOME = 0x00, 0x0C, 0x10, 0x14
# it sets off once its ward (not dazed) comes within SQUIRE_SET_OFF, taunts a
# player within SQUIRE_TAUNT (every 0x96 updates), and stops within
# SQUIRE_STOP of home once 0x3C updates into its run
SQUIRE_SET_OFF, SQUIRE_TAUNT, SQUIRE_STOP = 0x1000, 0x800, 0xDD


def squire_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A squire's Follower state (its path, its ring radius the distance from
    the path's first point to its second, pad 1 as the originals') followed
    by its PathData; its ward and home are the importer's."""
    st = bytearray(SQUIRE_STATE)
    struct.pack_into("<h", st, 0x08, 1)
    if len(nodes) > 1:
        (x0, y0, _), (x1, y1, _) = nodes[:2]
        struct.pack_into("<i", st, SQUIRE_RADIUS, round(math.hypot(x1 - x0, y1 - y0)))
    return bytes(st) + _path_data(nodes), {SQUIRE_PATH: SQUIRE_STATE}


CRITTER_STATE = 0x28  # sizeof(CritterState)
CRITTER_PATH, CRITTER_CARRIES, CRITTER_HOME = 0x00, 0x04, 0x08
# it flees a player within CRITTER_NOTICE: round its home, CRITTER_ORBIT out,
# or along its path (fast till CRITTER_CLEAR away)
CRITTER_NOTICE, CRITTER_ORBIT, CRITTER_CLEAR = 0x1800, 0x1800, 0x2800


def loot_critter_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A loot critter's CritterState followed by its PathData: one point, its
    home (it circles it, dir 1 as the originals'); more, a path it runs
    (dir -1). The words at 0x10 and 0x1C are the originals'."""
    home = len(nodes) == 1
    st = bytearray(CRITTER_STATE)
    struct.pack_into("<i", st, CRITTER_HOME, int(home))
    struct.pack_into("<i", st, 0x10, 0xA0 if home else 0xC0)
    struct.pack_into("<i", st, 0x1C, 0x1000)
    path = bytearray(_path_data(nodes))
    struct.pack_into("<h", path, 6, 1 if home else -1)
    return bytes(st) + bytes(path), {CRITTER_PATH: CRITTER_STATE}


# FlockState: knock heading and speed, path, (3 as the originals'), the two
# holder chains, then 16 drop points (the originals' state stops at 0x3C, its
# path laid over the points; the builder's keeps them clear of it)
FLOCK_STATE = 0xD8
FLOCK_PATH, FLOCK_CHAIN_A, FLOCK_CHAIN_B = 0x08, 0x10, 0x14
# it rouses with the player within FLOCK_ROUSE (0x400 up or down) and runs its
# loop away from them, settling once they are FLOCK_ROUSE off at a point
FLOCK_ROUSE = 0x1400


def flock_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A flock leader's FlockState (no chains) followed by its PathData."""
    st = bytearray(FLOCK_STATE)
    struct.pack_into("<3i", st, 0x0C, 3, -1, -1)
    return bytes(st) + _path_data(nodes), {FLOCK_PATH: FLOCK_STATE}


POSTG_STATE = 0x2C  # sizeof(PostState)
POSTG_PATH, POSTG_ROLE, POSTG_PARTNER = 0x00, 0x04, 0x28  # PostState.path, .mode, .partner
# PostGuardPost: picks the post nearer the player, patrols, watches, ambushes
POSTG_PICK, POSTG_PATROL, POSTG_WATCH, POSTG_AMBUSH = 0, 1, 2, 3
# a picker steps out with the player within POSTG_POST of a post; a watcher hops with
# them within POSTG_WATCH, an ambusher within POSTG_AMBUSH (below it, on the ground);
# hopping, it lunges at them within POSTG_LUNGE, and gives up at POSTG_LEAVE
POSTG_POST, POSTG_WATCH_RANGE, POSTG_AMBUSH_RANGE = 0x1C00, 0x1800, 0x2000
POSTG_LUNGE, POSTG_LEAVE = 0x578, 0x2000


def post_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A post guard's PostState (picking a post, no partner) followed by its
    PathData (its posts, or the path it patrols or runs), as the originals'."""
    st = bytearray(POSTG_STATE)
    struct.pack_into("<i", st, POSTG_PARTNER, -1)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {POSTG_PATH: POSTG_STATE}


def post_guard_check(state: bytes) -> str | None:
    """Why a post guard's state cannot work: picking or patrolling it needs a
    path of two or more points, ambushing a path and a partner."""
    role = struct.unpack_from("<i", state, POSTG_ROLE)[0]
    points = state[POSTG_STATE] if len(state) > POSTG_STATE else 0
    if role in (POSTG_PICK, POSTG_PATROL) and points < 2:
        return f"stance {role} needs a path of 2 or more points; it has {points}"
    if role == POSTG_AMBUSH and (
        points < 1 or struct.unpack_from("<i", state, POSTG_PARTNER)[0] < 0
    ):
        return "an ambushing post guard (stance 3) needs a path and a partner"
    return None


TGUARD_STATE = 0x1C  # sizeof(TetherState): timer, knock, link 0x0C, owner 0x10, mode 0x14
TGUARD_OWNER, TGUARD_CMD = 0x10, 0x14
# it rises with the player within TGUARD_RISE (0x5DC up or down), slams within TGUARD_SLAM
# and lowers once they are TGUARD_LOWER off
TGUARD_RISE, TGUARD_SLAM, TGUARD_LOWER = 0x1770, 0xFA0, 0x1B58
SOLDIER_STATE = 0x80  # sizeof(SoldierState)
# SoldierState.path, .kind (its SoldierKind), .home, .link (its post), .link2, .volley, .vol
SOLDIER_PATH, SOLDIER_KIND, SOLDIER_HOME, SOLDIER_LINK = 0x20, 0x24, 0x30, 0x44
SOLDIER_LINK2, SOLDIER_VOLLEY, SOLDIER_VOL = 0x48, 0x4C, 0x68
# its kinds (enum SoldierKind): patrol, sentry, cannon runner, duelist, bounded patrol,
# to post, wander to cannon (a 216: to post), gunner, short leash, bounded sentry, shover
SOLDIER_KINDS = (0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11)
SOLDIER_PATROLS, SOLDIER_LINKED = (0, 4), (2, 3, 5, 6, 8)
SOLDIER_NOTICE, SOLDIER_SENTRY = 0x2000, 0x2800  # SOLDIER_NOTICE_RANGE, _SENTRY_RANGE
SOLDIER_SHORT, SOLDIER_SHOVE = 0x1800, 0x44C  # SOLDIER_SHORT_LEASH_RANGE, _SHOVE_RANGE
# its WanderBlock's tuning (a to-post soldier wanders round its spot), as the originals':
# speed 0x50, turn 6, contact 0xFF, re-pick 0x14..0x28 ticks, jitter 0x20..0x60, leash 3
SOLDIER_WANDER = bytes((0x50, 6, 0xFF, 0x14, 0x28, 0x20, 0x60, 3))


def soldier_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A soldier's SoldierState (a patrol; its wander and chase homes the
    importer's, ``Kind.home``; no post, no partner, an empty box) followed,
    with a path, by its PathData."""
    st = bytearray(SOLDIER_STATE)
    st[0x0C : 0x0C + len(SOLDIER_WANDER)] = SOLDIER_WANDER
    struct.pack_into("<2i", st, SOLDIER_LINK, -1, -1)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {SOLDIER_PATH: SOLDIER_STATE}


def soldier_check(state: bytes) -> str | None:
    """Why a soldier's state cannot work: a patrol needs a path, a to-post
    soldier its post."""
    kind = struct.unpack_from("<i", state, SOLDIER_KIND)[0]
    if kind in SOLDIER_PATROLS and len(state) == SOLDIER_STATE:
        return f"a soldier of role {kind} patrols: give it a `path`"
    if kind in SOLDIER_LINKED and struct.unpack_from("<i", state, SOLDIER_LINK)[0] == -1:
        return f"a soldier of role {kind} needs its post or cannon: name it (`link`)"
    if kind == 3 and struct.unpack_from("<i", state, SOLDIER_LINK2)[0] == -1:
        return "a duelist (role 3) needs the soldier it duels: name it (`rival`)"
    return None


FBCANNON_STATE = 0x28  # sizeof(FireballCannonState)
FBCANNON_LINK, FBCANNON_RIVAL = 0x00, 0x04  # .link (its crew), .rival (the cannon it duels)
# FireballCannonState: no crew yet, no rival, the originals' pad08 -1 and voice 0x80
FBCANNON = struct.pack("<10i", -1, -1, -1, 0, 0, 0, 0, 0, 0, 0x80)
FBCANNON_SEEK = 0x6800  # FBCANNON_SEEK_RANGE: it lobs at the best target within this
FBCANNON_FUSE = 0x3C  # FBCANNON_FUSE_FRAMES


GCAPTAIN_STATE = 0x40  # sizeof(CaptainState)
# CaptainState.path, .mode (its CaptainPost), .heading, .partner, .step, .range
GCAPTAIN_PATH, GCAPTAIN_POST, GCAPTAIN_HEADING, GCAPTAIN_PARTNER = 0x0C, 0x10, 0x14, 0x20
GCAPTAIN_STEP, GCAPTAIN_RANGE = 0x28, 0x38
# its posts: sentry (by its shepherd), lookout, fighter, patrol (the ledge guards, 2 and
# 5, stalk only once cued)
GCAPTAIN_POSTS = (0, 1, 2, 3, 4, 5)
GCAPTAIN_PARTNERED, GCAPTAIN_PATHED = (0, 4, 5), (1, 2, 4, 5)
GCAPTAIN_PATROL_POINTS = 4  # a patrol walks between random points of its path's first 4
GCAPTAIN_DEFAULT_RANGE = 12  # CaptainState.range: the originals' lookouts'
GCAPTAIN_NOTICE, GCAPTAIN_STRIKE = 0x1800, 0x1000  # CAPTAIN_NOTICE_RANGE, _STRIKE_RANGE


def guard_captain_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A guard captain's CaptainState (a fighter: home the importer's,
    ``Kind.home``; its own heading, no partner) followed, with a path, by its
    PathData."""
    st = bytearray(GCAPTAIN_STATE)
    struct.pack_into("<i", st, GCAPTAIN_POST, 3)
    struct.pack_into("<i", st, GCAPTAIN_HEADING, -1)
    struct.pack_into("<i", st, GCAPTAIN_PARTNER, -1)
    struct.pack_into("<i", st, GCAPTAIN_RANGE, GCAPTAIN_DEFAULT_RANGE)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {GCAPTAIN_PATH: GCAPTAIN_STATE}


def guard_captain_check(state: bytes) -> str | None:
    """Why a guard captain's state cannot work."""
    post = struct.unpack_from("<i", state, GCAPTAIN_POST)[0]
    nodes = state[GCAPTAIN_STATE] if len(state) > GCAPTAIN_STATE else 0
    if post in GCAPTAIN_PATHED and nodes == 0:
        return f"a guard captain at post {post} needs a `path`"
    if post == 4 and nodes < GCAPTAIN_PATROL_POINTS:
        return f"a patrolling guard captain walks between {GCAPTAIN_PATROL_POINTS} `path` points"
    if post in GCAPTAIN_PARTNERED and struct.unpack_from("<i", state, GCAPTAIN_PARTNER)[0] == -1:
        return f"a guard captain at post {post} needs its shepherd or villager: name it (`partner`)"
    return None


VILLAGER_STATE = 0x58  # sizeof(VillagerState)
# VillagerState.path, .chunkAnim (the animation it drives), .friend, .link, .mode (its
# VillagerRole), .timerLong, .timerShort, .noBoost, .talkDist, .camDist, .fleeDist
VIL_PATH, VIL_ANIM, VIL_FRIEND, VIL_LINK, VIL_ROLE = 0x00, 0x04, 0x08, 0x0C, 0x10
VIL_LONG, VIL_SHORT, VIL_TALK, VIL_CAM, VIL_FLEE = 0x18, 0x1C, 0x28, 0x2C, 0x34
VIL_ROLES = (0, 1, 2)  # VROLE_CHAT, _FACE, _PAIR (a `captor` makes it VROLE_LEADER)
VIL_CAPTIVE = 3  # VROLE_LEADER: held by its link, a caster sorcerer
VIL_RUNNERS = (1, 2)  # the roles that run between their path's points
# VillagerState as the originals' face role (1): its talk 0x1E / 0x28 frames apart,
# no talk boost against a charge, talking within 8 (in 1024s), fleeing within 3
VILLAGER_BASE = struct.pack("<22i", 0, 0, -1, -1, 1, 0, 0x1E, 0x28, 1, 0, 8, 0, 0, 3,
                       0, 0, 0, 0, 0, 0, 0, 0)  # fmt: skip


def villager_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A villager's VillagerState followed, with a path, by its PathData."""
    if not nodes:
        return VILLAGER_BASE, {}
    return VILLAGER_BASE + _path_data(nodes), {VIL_PATH: VILLAGER_STATE}


def villager_check(state: bytes) -> str | None:
    """Why a villager's state cannot work: a running role needs a path of two
    points or more (it picks another point at random), a pair its partner."""
    role = struct.unpack_from("<i", state, VIL_ROLE)[0]
    if role in VIL_RUNNERS and (len(state) == VILLAGER_STATE or state[VILLAGER_STATE] < 2):
        return f"a villager of role {role} runs off between its `path`'s points: give it 2 or more"
    if role == 2 and struct.unpack_from("<i", state, VIL_LINK)[0] == -1:
        return "a villager of role 2 talks in turn with its `partner`: name it"
    if (
        struct.unpack_from("<i", state, VIL_ANIM)[0] == 0
        and struct.unpack_from("<i", state, VIL_FRIEND)[0] == -1
    ):
        return "a villager that `calls` does so at its `friend`: name it"
    if role == VIL_CAPTIVE and struct.unpack_from("<i", state, VIL_FRIEND)[0] == -1:
        return "a villager with a `captor` needs a floor marker (type 328) as its `friend`"
    return None


PGRAB_STATE = 0x34  # sizeof(PostGrabberState)
PGRAB_SLOT, PGRAB_LINK = 0x10, 0x24  # PostGrabberState.slot (shared by its group), .link
PGRAB_NOTICE, PGRAB_GRAB = 0x1800, 0x5DC  # PGRAB_NOTICE_RANGE, _GRAB_RANGE
LOOKOUT_NOTICE = 0xC00  # LOOKOUT_NOTICE_RANGE
# PostGrabberState: home the importer's (``Kind.home``), no lantern (a lookout)
PGRAB = struct.pack("<13i", 0, 0, 0, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0)
ASENTRY_STATE = 0x14  # sizeof(AlarmSentryState)
ASENTRY_LINK = 0x0C  # AlarmSentryState.link: its lantern
ASENTRY_RANGE = 0x1400  # a player this near in front draws its fire


BTHROW_STATE = 0x98  # sizeof(BoulderThrowerState)
# BoulderThrowerState.partner, .catcher, .groupAlert, .idlePose2, home (pad18), .path,
# .flags, .sightRange, .throwRange, .box0, .releaseFlag
BTHROW_PARTNER, BTHROW_ALERT, BTHROW_WAKE, BTHROW_HOME = 0x00, 0x08, 0x10, 0x18
BTHROW_PATH, BTHROW_FLAGS, BTHROW_SIGHT, BTHROW_ADVANCE = 0x24, 0x28, 0x44, 0x48
BTHROW_BOX, BTHROW_RELEASE = 0x4C, 0x8C
# .catcher, .partnerSignal, .command (2: it walks up to be caught)
BTHROW_CATCHER, BTHROW_READY, BTHROW_COMMAND = 0x04, 0x14, 0x7C
BTHROW_F_ADVANCE = 1  # THROWER_F_ADVANCE: walks its path once the player is near
BTHROW_DEFAULT_SIGHT = 0x1770  # BoulderThrowerState.sightRange: most originals'
BTHROW_DEFAULT_ADVANCE = 0x2EE0  # .throwRange: the advancing originals'
GKEEP_STATE = 0x94  # sizeof(GatekeeperState)
GKEEP_ALERT, GKEEP_WAKE, GKEEP_PATH, GKEEP_KEYS = 0x08, 0x10, 0x38, 0x7C  # as the thrower's
GKEEP_RELEASE, GKEEP_FACING = 0x88, 0x90  # .releaseFlag, .testFacing
GKEEP_COMMAND, GKEEP_RANGE, GKEEP_COUNT = 0x6C, 0x74, 0x84  # .command, .range, .count
GKEEP_MODE, GKEEP_BOX = 0x18, 0x3C  # .mode (GKEEPER_POST_*), .box0
THROWER_ANIM = 0xC  # both states' chunkAnim: resumed as an `alert` one rouses its group
PAIRED, RIDES = 1, 2  # their command: circles or is circled; rides its catcher
HOPS = 2  # BTHROW_F_HOP, GKEEPER_POST_TWO_BOX: stands at the path point of the box the player is in
CALL_RANGE = 24  # in 0x400 units: how near a gatekeeper calls its throwers in (an original's)
GKEEP_STALK, GKEEP_SWIPE = 0x1C00, 0xD48  # GATEKEEPER_STALK_RANGE, _SWIPE_RANGE


def boulder_thrower_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A boulder thrower's BoulderThrowerState (no partner or catcher, idle
    until roused, the originals' sight range, not advancing (its advance
    range theirs), no box; its release flag the importer's shared word)
    followed, with a path, by its PathData."""
    st = bytearray(BTHROW_STATE)
    struct.pack_into("<2i", st, BTHROW_PARTNER, -1, -1)
    struct.pack_into("<i", st, THROWER_ANIM, -1)
    struct.pack_into("<2i", st, BTHROW_SIGHT, BTHROW_DEFAULT_SIGHT, BTHROW_DEFAULT_ADVANCE)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {BTHROW_PATH: BTHROW_STATE}


def boulder_thrower_check(state: bytes) -> str | None:
    """Why a boulder thrower's state cannot work: advancing (or a trigger box)
    walks its path."""
    walks = struct.unpack_from("<i", state, BTHROW_FLAGS)[0] & BTHROW_F_ADVANCE
    walks = walks or struct.unpack_from("<i", state, BTHROW_BOX + 0xC)[0]
    if walks and len(state) == BTHROW_STATE:
        return "a boulder thrower with `advance` or a `trigger` walks its `path`: give it one"
    flags = struct.unpack_from("<i", state, BTHROW_FLAGS)[0]
    return _post_check(state, BTHROW_COMMAND, BTHROW_STATE, flags)


def _post_check(state: bytes, command: int, size: int, post: int) -> str | None:
    """Why a thrower's or gatekeeper's ride, pair or hop cannot work."""
    order = struct.unpack_from("<i", state, command)[0]
    points = state[size] if len(state) > size else 0
    if order == RIDES and points == 0:
        return "with a `catcher` it walks its `path` to him: give it one"
    if order == PAIRED and struct.unpack_from("<i", state, BTHROW_CATCHER)[0] != -1:
        return "one with a `catcher` pairs with nobody (`circles`)"
    if post & HOPS and (points != 2 or order or post != HOPS):
        return (
            "with `hops` it stands at one of its `path`'s two points, and neither advances, "
            "circles nor rides a `catcher`"
        )
    return None


def gatekeeper_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A gatekeeper's GatekeeperState: no partner, catcher or keys, idle until
    roused, fixed at its post, any facing; its release flag the importer's
    shared word; followed, with a path, by its PathData."""
    st = bytearray(GKEEP_STATE)
    struct.pack_into("<2i", st, 0, -1, -1)
    struct.pack_into("<i", st, THROWER_ANIM, -1)
    struct.pack_into("<2i", st, GKEEP_RANGE, CALL_RANGE, CALL_RANGE)
    struct.pack_into("<2i", st, GKEEP_KEYS, -1, -1)
    struct.pack_into("<i", st, GKEEP_FACING, -1)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {GKEEP_PATH: GKEEP_STATE}


def gatekeeper_check(state: bytes) -> str | None:
    post = struct.unpack_from("<i", state, GKEEP_MODE)[0]
    return _post_check(state, GKEEP_COMMAND, GKEEP_STATE, post)


def gatekeeper_calls(state: bytes, throwers: list[int]) -> bytes:
    """A gatekeeper's ``state`` given the actors circling it (``circles``),
    which it sends at the player in turn, each once they are within the first
    one's range."""
    expect(len(throwers) <= 2, f"{len(throwers)} throwers circle one gatekeeper; 2 at most")
    st = bytearray(state)
    struct.pack_into("<i", st, GKEEP_COMMAND, PAIRED)
    struct.pack_into(f"<{len(throwers)}i", st, GKEEP_KEYS, *throwers)
    struct.pack_into("<i", st, GKEEP_COUNT, len(throwers))
    st[GKEEP_RANGE + 4 : GKEEP_RANGE + 8] = st[GKEEP_RANGE : GKEEP_RANGE + 4]
    return bytes(st)


LGUARD_STATE, BLGUARD_STATE = 0x58, 0x6C  # sizeof(LungingGuardState), (BigLungingGuardState)
# LungingGuardState.kind (LungingGuardKind: 0 small, 1 big), .path, .flags, .range2
LGUARD_KIND, LGUARD_PATH, LGUARD_FLAGS, LGUARD_PACE_RANGE = 0x10, 0x30, 0x34, 0x48
LGUARD_CUE, LGUARD_PARTNER = 0x3C, 0x40  # .range (its cue's), .partner: its comet cannon
BLGUARD_FOLLOW = 0x54  # BigLungingGuardState.follow1, .follow2
LGUARD_F_PACE = 2  # paces its path once the player is within range2
LGUARD_DEFAULT_PACE = 0x2000  # LungingGuardState.range2: how near sets it pacing


def lunging_guard_state(big: bool) -> PathState:
    """A lunging guard's (``big``: a big lunging guard's) state: the big kind,
    no comet cannon, its pace range the builder's, followed with a path by its
    PathData."""

    def state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
        st = bytearray(BLGUARD_STATE if big else LGUARD_STATE)
        struct.pack_into("<i", st, LGUARD_KIND, 1)
        struct.pack_into("<i", st, LGUARD_PARTNER, -1)
        struct.pack_into("<i", st, LGUARD_PACE_RANGE, LGUARD_DEFAULT_PACE)
        if big:
            struct.pack_into("<2i", st, BLGUARD_FOLLOW, -1, -1)
        if not nodes:
            return bytes(st), {}
        return bytes(st) + _path_data(nodes), {LGUARD_PATH: len(st)}

    return state


def lunging_guard_check(state: bytes) -> str | None:
    """Why a lunging guard's state cannot work: a pacer walks its path, and
    one cueing a comet cannon names it."""
    paces = struct.unpack_from("<i", state, LGUARD_FLAGS)[0] & LGUARD_F_PACE
    if paces and len(state) in (LGUARD_STATE, BLGUARD_STATE):  # no PathData after
        return "a pacing lunging guard (`advance` 1) walks its `path`: give it one"
    cue, partner = struct.unpack_from("<2i", state, LGUARD_CUE)
    if cue and partner == -1:
        return "a lunging guard with a `reach` cues its comet cannon: name it (`partner`)"
    return None


CCANNON_STATE = 0x28 + 3 * 0xFDC  # sizeof(CometCannonState): its comets' three trails
CCANNON_LINK = 0x04  # CometCannonState.link: the guard whose fall frees it
CCANNON_SEEK = 0xAFFF  # CCANNON_SEEK_RANGE: it fires at the best target within this
# CometCannonState: no comet steps, no guard yet, no target
CCANNON = struct.pack("<3i", 0, -1, -1).ljust(CCANNON_STATE, b"\0")


HATCH_KIND = 0x04  # HatchState.kind (HatchKind: 0 barrel, 1 sealed: a mine)
HOLDER_LINK = 0x00  # MountState.rider, CarriedThrowerState.held, HatchCarrierState.hatch
MOUNT_STATE, HCARRIER_STATE, CTHROW_STATE = 0x14, 0x18, 0x18
CTHROW_NOTICE, CTHROW_SWING = 0x1400, 0xE00  # CTHROW_NOTICE_RANGE, _HELD_SWING_RANGE


FWALK_STATE = 0x38  # sizeof(FleeingWalkerState) and the originals' word after it
FWALK_MODE, FWALK_RANGE = 0x10, 0x30  # FleeingWalkerState.mode (FWALK_F_*), .range
FWALK_DEFAULT_RANGE = 0x1C00  # .range: how near a player sends it fleeing (most originals')
FWALK_ROUTES = 4  # the path it paces, then paths A, B and C


def fleeing_walker_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A fleeing walker's FleeingWalkerState (pacing its first route, at its
    first stage; the originals' speeds and range) followed by a PathData per
    route: the one it paces, then paths A, B and C (fewer repeat the last)."""
    routes = (routes + [routes[-1]] * FWALK_ROUTES)[:FWALK_ROUTES]
    st = bytearray(FWALK_STATE)
    struct.pack_into("<3i", st, 0x28, 0xC0, 0xA0, FWALK_DEFAULT_RANGE)
    struct.pack_into("<i", st, 0x34, -1)
    pointers, data = {}, b""
    for k, nodes in enumerate(routes):
        pointers[4 * k] = FWALK_STATE + len(data)
        data += _path_data(nodes)
    return bytes(st) + data, pointers


APGUARD_STATE = 0x2C  # sizeof(GuardState)
APGUARD_PARTNER, APGUARD_DROP = 0x20, 0x28  # GuardState.partner, .drop (a gem holder)
APGUARD_POSTS = 3  # its posts, one per stage


def alarm_post_guard_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """An alarm post guard's GuardState: its walk path (the first route), its
    three posts (the second), the walk path's nodes nearest posts 1 and 2 as
    the ones it walks to, stage 0, no partner or drop; followed by the two
    PathData."""
    walk, posts = (routes + [routes[-1]])[:2]
    posts = (posts + [posts[-1]] * APGUARD_POSTS)[:APGUARD_POSTS]

    def nearest(p: Vec3) -> int:
        return min(range(len(walk)), key=lambda k: math.dist(walk[k][:2], p[:2]))

    st = bytearray(APGUARD_STATE)
    struct.pack_into("<2i", st, 0x08, nearest(posts[1]), nearest(posts[2]))
    struct.pack_into("<i", st, APGUARD_PARTNER, -1)
    struct.pack_into("<i", st, APGUARD_DROP, -1)
    walk_data = _path_data(walk)
    pointers = {0x00: APGUARD_STATE, 0x04: APGUARD_STATE + len(walk_data)}
    return bytes(st) + walk_data + _path_data(posts), pointers


PRUNNER_STATE = 0x68  # sizeof(PathRunnerState)
# PathRunnerState.target (a boulder thrower), .mode (PathRunnerRun: 1 waits for .volA), .range
PRUNNER_TARGET, PRUNNER_MODE, PRUNNER_RANGE, PRUNNER_BOX = 0x18, 0x24, 0x28, 0x34


def path_runner_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A path runner's PathRunnerState (the originals' dodge radius and range,
    no boulder thrower, no opening cutscene, off at once) followed by the
    PathData of its run (the first route) and its way home (the second)."""
    run, home = (routes + [routes[-1]])[:2]
    st = bytearray(PRUNNER_STATE)
    struct.pack_into("<i", st, 0x00, 0xC80)
    struct.pack_into("<i", st, PRUNNER_TARGET, -1)
    struct.pack_into("<i", st, PRUNNER_RANGE, 0x2000)
    data = _path_data(run)
    pointers = {0x04: PRUNNER_STATE, 0x08: PRUNNER_STATE + len(data)}
    return bytes(st) + data + _path_data(home), pointers


CHUNKOP_STATE = 0x38  # sizeof(ChunkOperatorState)
# ChunkOperatorState.chunkAnim, .riding, .anchor, .spark, .node
CHUNKOP_ANIM, CHUNKOP_RIDES, CHUNKOP_ANCHOR, CHUNKOP_SPARK, CHUNKOP_NODE = 0, 4, 8, 0xC, 0x10
CHUNKOP_FAR_STEP = 0xE  # the animation step it looks for its far end's halt at


def chunk_operator_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A chunk operator's ChunkOperatorState (standing, over no floor
    triangle yet) followed by the PathData its anchor points at, whose second
    node its distances are from: the path's last."""
    st = bytearray(CHUNKOP_STATE)
    struct.pack_into("<i", st, CHUNKOP_NODE, -1)
    return bytes(st) + _path_data([nodes[-1]] * 2), {CHUNKOP_ANCHOR: CHUNKOP_STATE}


RSPAWNER_STATE = 0x14  # sizeof(RunnerSpawnerState)
RSPAWNER_TARGET = 0x10  # RunnerSpawnerState.value: its runners' target


def runner_spawner_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A runner spawner's RunnerSpawnerState (none out, due at once, no
    target) followed by its runners' PathData."""
    st = struct.pack("<5i", 0, 0, 0, 0, -1)
    return st + _path_data(nodes), {0: RSPAWNER_STATE}


CARRIER_STATE = 0x30  # sizeof(CarrierState)
# CarrierState.mode (its escort side), .path0, .dest (home), .rider (an escort's lead)
CARRIER_MODE, CARRIER_PATH0, CARRIER_HOME, CARRIER_LEAD = 0x00, 0x10, 0x18, 0x24
CARRIER_PICKUP_Z = 0x9358  # CARRIER_PICKUP_BELOW_Z: a player lower than this is picked up
CARRIER_PATHS = 3  # pathA, pathB, pathC (0x04..): the ways home


def carrier_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A carrier's CarrierState (leading, no lead of its own) followed by the
    PathData of the way it carries the player from home (the first route) and
    of the ways home from elsewhere (the next three; an unused one is empty)."""
    st = bytearray(CARRIER_STATE)
    struct.pack_into("<i", st, CARRIER_LEAD, -1)
    if not routes:
        return bytes(st), {}
    ways = (routes[1:] + [[]] * CARRIER_PATHS)[:CARRIER_PATHS]
    pointers, data = {CARRIER_PATH0: CARRIER_STATE}, _path_data(routes[0])
    for k, nodes in enumerate(ways):
        pointers[4 + 4 * k] = CARRIER_STATE + len(data)
        data += _path_data(nodes)
    return bytes(st) + data, pointers


def carrier_check(state: bytes) -> str | None:
    """Why a carrier's state cannot work: a lead flies its paths, an escort
    follows its lead."""
    side = struct.unpack_from("<i", state, CARRIER_MODE)[0]
    lead = struct.unpack_from("<i", state, CARRIER_LEAD)[0]
    if side == 0 and len(state) == CARRIER_STATE:
        return "a leading carrier (`escorts` 0) needs a `path`"
    if (side != 0) != (lead >= 0):
        return (
            "a carrier with `escorts` 1 or 2 needs the `leader` it escorts; one without takes none"
        )
    return None


SEQPROP_FAR_STEP = 0x78  # with the hub's flight visited, the code sets its animation to 0x77
EXITPROP_FAR_STEP = 0x3C  # the animation step an exit-gated prop looks for its far end's halt at


AMBIENT_STATE = 0x28  # sizeof(AmbientSoundBytesState)
# AmbientSoundBytesState.mode, .soundRange, .path, .timer, .speed
AMBIENT_MODE, AMBIENT_RANGE, AMBIENT_PATH, AMBIENT_TIMER, AMBIENT_SPEED = 0, 4, 8, 0xC, 0x14
AMBIENT_MODE_PATH = 2  # travels its path, a leg after each call
# not 5 and 6: they play a slot every frame that no level gives a looping sample
AMBIENT_SOUNDS = (0, 1, 2, 3, 4, 7, 8, 9)


def ambient_sound_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """An ambient sound's AmbientSoundBytesState (a brook, carrying 8 m, the
    originals' first wait and speed) followed, with a path, by its PathData."""
    st = bytearray(AMBIENT_STATE)
    struct.pack_into("<2i", st, AMBIENT_MODE, 0, 8)
    struct.pack_into("<i", st, AMBIENT_TIMER, 0x100)
    struct.pack_into("<i", st, AMBIENT_SPEED, 0x100)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {AMBIENT_PATH: AMBIENT_STATE}


def ambient_sound_check(state: bytes) -> str | None:
    """Why an ambient sound's state cannot work: one on the move needs a path."""
    mode = struct.unpack_from("<i", state, AMBIENT_MODE)[0]
    if mode == AMBIENT_MODE_PATH and len(state) == AMBIENT_STATE:
        return "an ambient sound with `sound` 2 travels its `path`: give it one"
    return None


VAULTKEY_STATE = 0x30  # sizeof(LootVortexState)
# LootVortexState.chunkAnim, .box, .key, .target
VAULTKEY_ANIM, VAULTKEY_BOX, VAULTKEY_HOLDER, VAULTKEY_LOCK = 0x04, 0x08, 0x24, 0x28


def vault_key_state() -> bytes:
    """A vault key's LootVortexState: no glint attached (0xFF), nothing taken."""
    st = bytearray(VAULTKEY_STATE)
    st[3] = 0xFF
    return bytes(st)


def vault_key_check(state: bytes) -> str | None:
    """Why a vault key's state cannot work: the player uses it inside its box."""
    if not struct.unpack_from("<i", state, VAULTKEY_BOX + 0xC)[0]:
        return "a vault key flies to its lock from inside its `trigger`: give it one"
    return None


PATHGATE_PATH = 4  # past PathGateState: the path (world animation id) an actor of the builder's is
PATHGATE_FAR_STEP = 0x3C  # returning to the hub, the code sets an open path's animation to 0x3B

LOOT_THIEF_STATE = 0x48  # sizeof(LootThiefState)
# LootThiefState.path, .onRing, .chunkAnim, .curPath, .ring, .pathA, .pathB
THIEF_PATH, THIEF_ON_RING, THIEF_ANIM = 0x00, 0x04, 0x30
THIEF_CUR, THIEF_RING, THIEF_SPUR_A, THIEF_SPUR_B = 0x34, 0x38, 0x3C, 0x40
THIEF_DODGE_Z = 0x61A8  # LTHIEF_DODGE_Z
THIEF_LEG = 0x320  # its loop's points: it flies between two in two frames, however far


def _loop_points(nodes: list[Vec3], step: int) -> list[Vec3]:
    """Points about ``step`` apart along the closed curve (Catmull-Rom) through ``nodes``."""
    out: list[Vec3] = []
    n = len(nodes)
    for k in range(n):
        a, b, c, d = (nodes[(k + j) % n] for j in (-1, 0, 1, 2))
        parts = max(1, round(math.dist(b, c) / step))
        for j in range(parts):
            t = j / parts
            x, y, z = (
                round(
                    q
                    + t * (r - p + t * (2 * p - 5 * q + 4 * r - s + t * (3 * (q - r) + s - p))) / 2
                )
                for p, q, r, s in zip(a, b, c, d, strict=True)
            )
            out.append((x, y, z))
    return out


def loot_thief_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A loot thief's LootThiefState followed by a PathData per route: two (its
    way in, then its loop, evened out so it keeps its speed), or four (its
    ring; the cross path from the ring's start to its end; a spur from the
    ring's start, and one from its end, to where it hovers)."""
    expect(len(routes) in (2, 4),
           "a loot thief's `path` takes two routes (its way in; its loop) or four (its ring; "
           f"its cross path; two spurs), not {len(routes)}")  # fmt: skip
    ring = len(routes) == 4
    if not ring:
        expect(len(routes[1]) >= 3, "a loot thief's loop takes three points or more")
        routes = [routes[0], _loop_points(routes[1], THIEF_LEG)]
    expect(all(2 <= len(r) <= 0xFF for r in routes), "a loot thief's routes take 2..255 points")
    st = bytearray(LOOT_THIEF_STATE)
    struct.pack_into("<i", st, THIEF_ON_RING, int(ring))
    blocks, at = b"", []
    for k, nodes in enumerate(routes):
        data = bytearray(_path_data(nodes))
        if k >= 2:  # a spur: flown from its far end in
            struct.pack_into("<BB4xh", data, 0, len(nodes), len(nodes) - 1, 1)
        at.append(len(st) + len(blocks))
        blocks += data
    if ring:
        pointers = {THIEF_RING: at[0], THIEF_PATH: at[1], THIEF_CUR: at[2],
                    THIEF_SPUR_A: at[2], THIEF_SPUR_B: at[3]}  # fmt: skip
    else:
        pointers = {THIEF_PATH: at[0], THIEF_CUR: at[1], THIEF_RING: at[0],
                    THIEF_SPUR_A: at[0], THIEF_SPUR_B: at[0]}  # fmt: skip
    return bytes(st) + blocks, pointers


HEALER_STATE = 0x48  # sizeof(ShempState)
# ShempState.pad14 (the originals' -1), .path, .cam, .node, .chain
HEALER_WORD14, HEALER_PATH, HEALER_CAM, HEALER_NODE, HEALER_CHAIN = 0x14, 0x20, 0x24, 0x28, 0x3C


def masked_healer_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """The masked healer's ShempState followed by his path and his cameras' PathData:
    ``routes`` are his first place, his ways to the second and third (each
    ending there), and where the camera watches each of those two from. His
    code never sees him arrive at a path's last point, so the third place is
    laid out twice."""
    expect(len(routes) == 4 and len(routes[3]) == 2,
           "The masked healer's `path` takes four routes: his first place; the way to his second; "
           "the way to his third; two camera points, one for each way")  # fmt: skip
    nodes = [*routes[0], *routes[1], *routes[2], routes[2][-1]]
    first = len(routes[0]) - 1
    second = first + len(routes[1])
    expect(first == 0, "The masked healer's first route is one point, his first place")
    st = bytearray(HEALER_STATE)
    struct.pack_into("<i", st, HEALER_WORD14, -1)
    struct.pack_into("<3i", st, HEALER_NODE, first, second, second + len(routes[2]))
    struct.pack_into("<i", st, HEALER_CHAIN, -1)
    path = _path_data(nodes)
    return bytes(st) + path + _path_data(routes[3]), {
        HEALER_PATH: HEALER_STATE,
        HEALER_CAM: HEALER_STATE + len(path),
    }


STORM_WIZARD_STATE = 0x8C  # sizeof(BlowhardState)
# BlowhardState.chunkAnim, .path, .paths, .floorZ, .delay, .prev, .soundBox
STORM_WIZARD_ANIM, STORM_WIZARD_PATH, STORM_WIZARD_PATHS = 0x10, 0x14, 0x30
STORM_WIZARD_DELAY, STORM_WIZARD_CHAIN, STORM_WIZARD_BOX = 0x50, 0x64, 0x74


def storm_wizard_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """The storm wizard's BlowhardState followed by a PathData per route: his ways to
    his second and third places, then his rounds there (paths[1], [2], [3],
    [4]; paths[0], his first place, no code follows, so it is the first way)."""
    expect(len(routes) == 4,
           "The storm wizard's `path` takes four routes: the way to his second place; the way to "
           "his third; his round at the second; his round at the third")  # fmt: skip
    st = bytearray(STORM_WIZARD_STATE)
    struct.pack_into("<i", st, STORM_WIZARD_ANIM, -1)
    struct.pack_into("<i", st, STORM_WIZARD_DELAY, 0x78)
    struct.pack_into("<i", st, STORM_WIZARD_CHAIN, -1)
    blocks, at = b"", []
    for nodes in routes:
        at.append(STORM_WIZARD_STATE + len(blocks))
        blocks += _path_data(nodes)
    pointers = {STORM_WIZARD_PATH: at[0], STORM_WIZARD_PATHS: at[0]}
    pointers |= {STORM_WIZARD_PATHS + 4 * (1 + k): a for k, a in enumerate(at)}
    return bytes(st) + blocks, pointers


JESTER_STATE = 0x58  # sizeof(JacquesState)
JESTER_FREEZES = 0x4C  # JacquesState.freezesSpyro
# how many path nodes each of his seven hops takes: his code rests him on reaching
# nodes 2, 5, 6, 9, 10, 12 and the path's last (its stops[], a node on)
JESTER_LEGS = (3, 3, 1, 3, 1, 2, 1)


def jester_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """The jester's JacquesState followed by his PathData: a route per hop, each
    ending where he rests; one with fewer points than his code takes hops there
    from the last place in even steps (the first: waits on its first point).
    The last may take any number."""
    expect(len(routes) == len(JESTER_LEGS),
           f"The jester's `path` takes {len(JESTER_LEGS)} routes, one a hop, "
           f"not {len(routes)}")  # fmt: skip
    nodes: list[Vec3] = []
    for k, (route, count) in enumerate(zip(routes, JESTER_LEGS, strict=True)):
        last = k == len(JESTER_LEGS) - 1
        expect(last or len(route) <= count,
               f"The jester's route {k + 1} takes {count} points at most, "
               f"not {len(route)}")  # fmt: skip
        fill = max(0, count - len(route))
        a, b = nodes[-1] if nodes else route[0], route[0]
        for j in range(1, fill + 1):
            x, y, z = (p + (q - p) * j // (fill + 1) for p, q in zip(a, b, strict=True))
            nodes.append((x, y, z))
        nodes += route
    return bytes(JESTER_STATE) + _path_data(nodes), {0: JESTER_STATE}


AUTOMATON_STATE = 0x54  # sizeof(MetalheadState)
# MetalheadState.path, .pathEnd[2], .range[2] (units of 0x400: the originals')
AUTOMATON_PATH, AUTOMATON_ENDS, AUTOMATON_RANGES = 0x04, 0x10, 0x18
AUTOMATON_STAGGER = 0x46 * 0x78  # how far he staggers along his path before he runs it
POD_DELAY, POD_PERIOD, POD_COUNTER, POD_COUNT, POD_PARTNER = 0x00, 0x04, 0x10, 0x14, 0x1C
# PlatformPodState: .timer, .period, .pad08 (the originals'), .counter, .initCount, .partner
POD_DEFAULT_PERIOD = 0xA0  # the originals'
POD = struct.pack("<13i", 1, POD_DEFAULT_PERIOD, 0x64, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def automaton_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """The automaton's MetalheadState followed by the PathData of his run to his
    second stand, which he ends arriving at its last node (0x100 + the next
    node, the first)."""
    st = bytearray(AUTOMATON_STATE)
    struct.pack_into("<2i", st, AUTOMATON_RANGES, 0x19, 0x1D)
    return bytes(st) + _path_data(nodes), {AUTOMATON_PATH: AUTOMATON_STATE}


def automaton_check(state: bytes) -> str | None:
    """Why the automaton's path cannot work: he staggers along it a while, not
    looking for its end."""
    count = state[AUTOMATON_STATE]
    nodes = [struct.unpack_from("<2i", state, AUTOMATON_STATE + 8 + 16 * k) for k in range(count)]
    length = sum(math.dist(a, b) for a, b in zip(nodes, nodes[1:], strict=False))
    if length <= AUTOMATON_STAGGER:
        return (f"The automaton staggers {AUTOMATON_STAGGER:#x} units along his `path` before he "
                f"runs to its end; it is {int(length):#x} long past its first point")  # fmt: skip
    return None


# sizeof(GnastyState): its last 0x4E20 bytes the ribbons of his three bombs
VAULT_TICKS = 0x3C  # a vault timer's: the original's
WARLORD_STATE = 0x4F00
# GnastyState.timer, .box70, .box88, .padB8, .key2, .key, .home, .drop[3]
WARLORD_TIMER, WARLORD_BOX, WARLORD_DOOR_BOX, WARLORD_KEY, WARLORD_GIVES = (
    0x60,
    0x70,
    0x88,
    0xBC,
    0xC0,
)
WARLORD_HOME, WARLORD_DROPS = 0xC8, 0xD4
WARLORD_HOME_AT = WARLORD_STATE + 8  # his home's one node: the first PathData after his state
WARLORD_RUN_NODES, WARLORD_DOOR_NODES = 13, 7  # his code looks at nodes 12 and 6 of his paths


def _filled(nodes: list[Vec3], count: int, first: int = 0) -> list[Vec3]:
    """``nodes`` with the longest legs (from leg ``first`` on) halved until
    there are ``count``."""
    nodes = list(nodes)
    while len(nodes) < count:
        k = max(range(min(first, len(nodes) - 2), len(nodes) - 1),
                key=lambda k: math.dist(nodes[k], nodes[k + 1]))  # fmt: skip
        x, y, z = ((a + b) // 2 for a, b in zip(nodes[k], nodes[k + 1], strict=True))
        nodes.insert(k + 1, (x, y, z))
    return nodes


def warlord_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """The warlord's GnastyState (his keys the importer's, no more to drop)
    followed by the PathData of his home (its node the importer's), his run,
    his escape (the way to the door, whose last point is node 6, then on) and
    the point his run's end is filmed from (the run's last leg's start)."""
    expect(len(routes) == 3,
           "The warlord's `path` takes three routes: his run; his escape as far as the door; "
           "his way on from it")  # fmt: skip
    run, door, on = routes
    expect(len(run) >= 2, "The warlord's run takes two points or more")
    expect(2 <= len(door) <= WARLORD_DOOR_NODES,
           f"The warlord's way to the door takes 2..{WARLORD_DOOR_NODES} points")  # fmt: skip
    run = _filled(run, WARLORD_RUN_NODES, 1)
    st = bytearray(WARLORD_STATE)
    struct.pack_into("<i", st, WARLORD_TIMER, 0x8C)
    struct.pack_into("<i", st, WARLORD_KEY - 4, -1)
    struct.pack_into("<3i", st, WARLORD_DROPS, -1, -1, -1)
    blocks, at = b"", []
    for nodes in ([(0, 0, 0)], run, _filled(door, WARLORD_DOOR_NODES) + on, run[-2:-1]):
        at.append(WARLORD_STATE + len(blocks))
        blocks += _path_data(nodes)
    return bytes(st) + blocks, {WARLORD_HOME: at[0], 0: at[1], 4: at[2], 8: at[3]}


def warlord_prizes(state: bytes, held: list[int]) -> bytes:
    """The warlord's ``state`` given the followers he is ``parent`` to: all but
    the one he ``gives`` drop as he falls (he never goes, so they would not)."""
    gives = struct.unpack_from("<i", state, WARLORD_GIVES)[0]
    prizes = [k for k in held if k != gives]
    expect(len(prizes) <= 3,
           f"The warlord drops at most 3 followers' prizes, not {len(prizes)}")  # fmt: skip
    st = bytearray(state)
    struct.pack_into(f"<{len(prizes)}i", st, WARLORD_DROPS, *prizes)
    return bytes(st)


HBELL_STATE = 0x34  # sizeof(HummingBellState)
HBELL_ANIM, HBELL_PERIOD, HBELL_TARGET = 0x10, 0x18, 0x30  # .chunkAnim, .period, .target
# the world animations its struck code runs back to rest (HBELL_STRUCK's cases)
HBELL_ANIMS = (3, 4, 5, 7)
HBELL_DEFAULT_PERIOD = 0x5A  # the originals' (two hum without a wait: 0)
# HummingBellState: animation 3, its first hum at once, no target yet
HBELL = struct.pack("<4i3i5ii", 0, 0, 0, 0, 3, 0, HBELL_DEFAULT_PERIOD, 0, 0, 0, 0, 0, -1)


LANERUN_STATE = 0x64  # sizeof(LanePatrollerState)
LANERUN_LANE, LANERUN_ENDS, LANERUN_CARRIES = 0x04, 0x20, 0x60  # .lane, .endNodeBack/Fwd, .partner
LANERUN_NOTICE = 0x1964  # LANEPAT_NOTICE_RANGE: a player this near (0x578 up or down) sets it off


def lane_runner_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A lane runner's LanePatrollerState (lane 0, its run's ends its path's
    first and last points, carrying nothing) followed by its PathData."""
    st = bytearray(LANERUN_STATE)
    struct.pack_into("<2i", st, LANERUN_ENDS, 0, max(len(nodes) - 1, 0))
    struct.pack_into("<i", st, LANERUN_CARRIES, -1)
    return bytes(st) + _path_data(nodes), {0: LANERUN_STATE}


FGUARD_STATE = 0x24  # sizeof(FenceGuardState)
FGUARD_ON_PATH, FGUARD_WAKE, FGUARD_PATH, FGUARD_LINK = 0x04, 0x08, 0x0C, 0x18
# awake, it clubs a player in its sight within FGUARD_NOTICE (once its link is gone),
# swinging at one within FGUARD_STRIKE (FGUARD_SIDE_STRIKE from its flank)
FGUARD_NOTICE, FGUARD_STRIKE, FGUARD_SIDE_STRIKE = 0x1194, 0xAF0, 0x7D0
FGUARD_SWING, FGUARD_HIT_FRAMES = 0x1F, (0x2D, 0x33)  # its attack's swing and hit frames


def fence_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A fence guard's FenceGuardState (react delay 0x14 as the originals',
    awake, no link; with a path, kept to the segment between its first two
    points) followed by its PathData."""
    st = bytearray(FGUARD_STATE)
    struct.pack_into("<i", st, 0, 0x14)
    struct.pack_into("<i", st, FGUARD_WAKE, 1)
    struct.pack_into("<i", st, FGUARD_LINK, -1)
    if not nodes:
        return bytes(st), {}
    struct.pack_into("<i", st, FGUARD_ON_PATH, 1)
    return bytes(st) + _path_data(nodes), {FGUARD_PATH: FGUARD_STATE}


FCAPTAIN_STATE = 0x164  # sizeof(FenceCaptainState)
FCAPTAIN_WISPS, FCAPTAIN_LINKS, FCAPTAIN_BOXES = 0x004, 0x020, 0x040  # .wispPath, .link, .box
FCAPTAIN_RESET = 0x110  # .reset: the box sending every guard back to sleep
FCAPTAIN_CREW = 7  # its guards (FenceCaptainState.link[7])
FCAPTAIN_VOLLEY = 0xDAC  # a player this near (0x418 up or down) draws its volley
# its wisp flies from FCAPTAIN_WISP_RISE above it, over a point FCAPTAIN_WISP_ARC up
# midway, to FCAPTAIN_WISP_RISE above its guard
FCAPTAIN_WISP_RISE, FCAPTAIN_WISP_ARC = 0x400, 0xC00


def fence_captain_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A fence captain's FenceCaptainState (no guards: the importer's
    ``fence_captain_crew`` adds them) followed by its PathData (its relocation
    points)."""
    st = bytearray(FCAPTAIN_STATE)
    struct.pack_into(f"<{FCAPTAIN_CREW}i", st, FCAPTAIN_LINKS, *[-1] * FCAPTAIN_CREW)
    return bytes(st) + _path_data(nodes), {0: FCAPTAIN_STATE}


def fence_captain_check(state: bytes) -> str | None:
    """Why a fence captain's state cannot work: it relocates to a random point
    of its path other than the one it stands at."""
    if state[FCAPTAIN_STATE] < 2:
        return "a fence captain relocates between its `path`'s points: give it 2 or more"
    return None


def fence_captain_crew(
    state: bytes, pointers: dict[int, int], at: Vec3, crew: list[tuple[int, bytes, Vec3]]
) -> tuple[bytes, dict[int, int]]:
    """``state`` (a fence captain's at ``at``) given its crew, in waking order:
    each guard's index, the TriggerBox that wakes it and where it stands. Each
    guard's wisp path (a PathData of three points arcing from the captain to
    it) goes after the state."""
    st = bytearray(state)
    pointers = dict(pointers)
    for k, (index, box, guard) in enumerate(crew):
        struct.pack_into("<i", st, FCAPTAIN_LINKS + 4 * k, index)
        st[FCAPTAIN_BOXES + TRIGGER_BOX * k : FCAPTAIN_BOXES + TRIGGER_BOX * (k + 1)] = box
        mid = tuple((a + b) // 2 for a, b in zip(at, guard, strict=True))
        wisp = [
            (at[0], at[1], at[2] + FCAPTAIN_WISP_RISE),
            (mid[0], mid[1], mid[2] + FCAPTAIN_WISP_ARC),
            (guard[0], guard[1], guard[2] + FCAPTAIN_WISP_RISE),
        ]
        pointers[FCAPTAIN_WISPS + 4 * k] = len(st)
        st += _path_data(wisp)
    return bytes(st), pointers


def fence_guard_check(state: bytes) -> str | None:
    """Why a fence guard's state cannot work: its fence needs two points."""
    if len(state) > FGUARD_STATE and state[FGUARD_STATE] < 2:
        return "a fence guard's `path` is its fence: give it 2 points"
    return None


SENTINEL_STATE = 0x28  # sizeof(SentinelState)
SENTINEL_PATH, SENTINEL_FLAGS, SENTINEL_REACH = 0x0C, 0x10, 0x18
SENTINEL_PATROL = 2  # SENTINEL_F_PATROL: walks its path once it has seen the player
SENTINEL_DEFAULT_REACH = 0x3000  # SentinelState.range: most originals'


def sentinel_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A sentinel's SentinelState (no guard chain; with a path, patrolling it)
    followed by its PathData."""
    st = bytearray(SENTINEL_STATE)
    struct.pack_into("<i", st, 0x08, -1)
    struct.pack_into("<i", st, SENTINEL_REACH, SENTINEL_DEFAULT_REACH)
    if not nodes:
        return bytes(st), {}
    struct.pack_into("<i", st, SENTINEL_FLAGS, SENTINEL_PATROL)
    return bytes(st) + _path_data(nodes), {SENTINEL_PATH: SENTINEL_STATE}


KEEPER_STATE = 0x20  # KeeperState (and its post's height after, as the originals')
KEEPER_GUARD, KEEPER_CMD, KEEPER_POST = 0x0C, 0x10, 0x14  # .link, .mode, .baseX..
# TetherCommand: the guard swats it, watches it (signalling), or rises (it steps out)
KEEPER_CMDS = (0, 4, 5, 6)


def keeper_check(state: bytes) -> str | None:
    """Why a tether keeper's state cannot work: a command needs its guard."""
    cmd, guard = (
        struct.unpack_from("<i", state, KEEPER_CMD)[0],
        struct.unpack_from("<i", state, KEEPER_GUARD)[0],
    )
    if cmd and guard < 0:
        return f"a tether keeper's command {cmd} needs the guard it `keeps`"
    return None


ROCKTHROW_STATE = 0x48  # sizeof(RockThrowerState)
ROCKTHROW_FLAGS, ROCKTHROW_BOX, ROCKTHROW_REACH, ROCKTHROW_PATH = 0x0C, 0x10, 0x30, 0x34
ROCKTHROW_PARTNER, ROCKTHROW_LINK = 0x38, 0x40
ROCKTHROW_ESCORT = 2  # ROCKTHROW_F_ESCORT: walks after its partner until its trigger is crossed
ROCKTHROW_DEFAULT_REACH = 0x1388  # RockThrowerState.range2: the originals' all


def _rock_thrower_base() -> bytes:
    st = bytearray(ROCKTHROW_STATE)
    struct.pack_into("<i", st, ROCKTHROW_REACH, ROCKTHROW_DEFAULT_REACH)
    struct.pack_into("<2i", st, ROCKTHROW_PARTNER, -1, 0)
    struct.pack_into("<i", st, ROCKTHROW_LINK, -1)
    return bytes(st)


_ROCKTHROW = _rock_thrower_base()


def rock_thrower_check(state: bytes) -> str | None:
    """Why a rock thrower's state cannot work: armed (a ``trigger``) it walks
    its path, so needs one."""
    armed = struct.unpack_from("<i", state, ROCKTHROW_BOX + 0xC)[0]
    if armed and len(state) == ROCKTHROW_STATE:
        return "a rock thrower with a trigger walks its path: give it a path"
    return None


BOGGUN_STATE = 0x24  # sizeof(GunnerState)
BOGGUN_PARTNER, BOGGUN_ROLE, BOGGUN_RANGE = 0x04, 0x18, 0x20  # .partner, .mode, .range
BOGGUN_GUARD, BOGGUN_PATROL, BOGGUN_LOOKOUT = 0, 1, 2  # GUNNER_ROLE_GUARD, _PATROL, _LOOKOUT
BOGGUN_DEFAULT_RANGE = 3  # GunnerState.range (in 1024s below 0x20): the originals' 0..4
# it blasts a player within BOGGUN_FIRE; a lookout starts at one within BOGGUN_STARTLE
BOGGUN_FIRE, BOGGUN_STARTLE, BOGGUN_ADVANCE = 0x514, 0x640, 0x78


def bog_gunner_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A bog gunner's GunnerState (no partner, guarding, its range) followed,
    with a path, by its PathData."""
    st = struct.pack("<9i", 0, -1, 0, 0, 0, 0, 0, 0, BOGGUN_DEFAULT_RANGE)
    return (st + _path_data(nodes), {0: BOGGUN_STATE}) if nodes else (st, {})


def bog_gunner_check(state: bytes) -> str | None:
    """Why a bog gunner's state cannot work: a lookout needs its partner, and
    a patroller one and a path."""
    role = struct.unpack_from("<i", state, BOGGUN_ROLE)[0]
    if role == BOGGUN_LOOKOUT and struct.unpack_from("<i", state, BOGGUN_PARTNER)[0] < 0:
        return "a lookout bog gunner (role 2) needs its partner, a toppling prop"
    alone = struct.unpack_from("<i", state, BOGGUN_PARTNER)[0] < 0 or len(state) == BOGGUN_STATE
    if role == BOGGUN_PATROL and alone:
        return "a patrolling bog gunner (role 1) needs a path and its partner, a charging guard"
    return None


def ward_check(state: bytes) -> str | None:
    """Why a patrol ward's state cannot work: a ring ward needs a path."""
    if struct.unpack_from("<i", state, WARD_ROLE)[0] == WARD_RING and len(state) == WARD_STATE:
        return "a patrol ward naming a `link` rings its `path`'s first point: give it a path"
    return None


PCHARGER_STATE = 0x14  # sizeof(PatrolState): path, turn, afterCharge, near, timer
# it charges a player ahead on its path within PCHARGER_RANGE (0x2400 after a taunt),
# butting one within PCHARGER_BUTT off along the path; only a flame or supercharge from
# PCHARGER_GUARDED (of 0x100) or more off its heading hurts it
PCHARGER_RANGE, PCHARGER_BUTT, PCHARGER_GUARDED = 0x1800, 0x5DC, 0x47


def path_charger_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A path charger's PatrolState (its path, the rest zero) followed by its
    PathData, walked forward first (dir +1), as the original levels lay it out."""
    path = struct.pack("<BB4xh", len(nodes), 0, 1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return bytes(PCHARGER_STATE) + path, {0: PCHARGER_STATE}


def path_charger_check(state: bytes) -> str | None:
    """Why a path charger's state cannot work: it paces between two points or more."""
    if len(state) > PCHARGER_STATE and state[PCHARGER_STATE] < 2:
        return "a path charger's `path` needs two points or more"
    return None


SNOWTHROW_STATE = 0x30  # sizeof(SnowballThrowerState)
SNOWTHROW_WAKE = (
    0x10  # SnowballThrowerState.wake: its wake range in 1024s (0: SNOWTHROW_WAKE_RANGE)
)
SNOWTHROW_WAKE_RANGE = 0x3800
# the originals' steering speeds, advancing and retreating, per type (211, 212)
SNOWTHROW_SPEEDS = (0x50, 0xB4)
SNOWTHROW_SIGHT = 0x1E  # SNOWTHROW_SIGHT_FRAMES: it throws once the player is in sight this long


def snowball_thrower_state(speed: int) -> PathState:
    """A snowball thrower's SnowballThrowerState (its post the path's first
    point, steering at ``speed``, no blocked headings) followed by its PathData
    (dir +1), as the original levels lay it out."""

    def state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
        st = bytearray(SNOWTHROW_STATE)
        struct.pack_into("<2i", st, 0x14, speed, speed)
        struct.pack_into("<3i", st, 0x24, 0xFF, 0xFF, SNOWTHROW_SIGHT)
        path = struct.pack("<BB4xh", len(nodes), 0, 1)
        path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
        return bytes(st) + path, {0: SNOWTHROW_STATE}

    return state


CANNON_STATE = 0x1C  # sizeof(CannonState): link, vel, timer, path 0x14, init 0x18
CANNON_LINK, CANNON_PATH = 0, 0x14
CANNON_SMOKE, CANNON_FIRE, CANNON_LEG = 0x5A, 0xB4, 4  # smokes, then sparks until it fires


def cannon_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A cannon's CannonState (no target, its barrel aimed along the path's
    first leg) followed by its PathData, as the original levels lay it out."""
    st = struct.pack("<5iii", -1, 0, 0, 0, 0, 0, 1)
    path = struct.pack("<BB4xh", len(nodes), 0, -1)
    path += b"".join(struct.pack("<4i", x, y, z, 0) for x, y, z in nodes)
    return st + path, {CANNON_PATH: CANNON_STATE}


def cannon_check(state: bytes) -> str | None:
    """Why a cannon's state cannot work: its shot flies from point 0 on."""
    if len(state) > CANNON_STATE and state[CANNON_STATE] < 2:
        return "a cannon's `path` needs two points or more (it flies from the first on)"
    return None


RUNNER_STATE = 0x34  # sizeof(RunnerState)
RUNNER_PATHS, RUNNER_ARM, RUNNER_RANGE, RUNNER_NODE = 0x00, 0x1C, 0x28, 0x2C
RUNNER_IDLE, RUNNER_GUARD, RUNNER_RUN = 0, 1, 2  # TPARM_NONE, TPARM_GUARD, TPARM_RUN
RUNNER_DEFAULT_RANGE = 6  # RunnerState.range (in 1024s): the originals' 5 or 6
RUNNER_SWIPE = 0x44C  # TPRUNNER_SWIPE_RANGE: it swipes at a player this near (0x2BC up or down)


def runner_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A two-path runner's RunnerState: with two routes, armed to run (its
    trigger node the shorter route's last point), each route a PathData
    after it (dir -1, as the originals'); with one, idle (a guard lookout
    sends it walking back to the route's first point); else a guard only."""
    st = bytearray(RUNNER_STATE)
    struct.pack_into("<i", st, 0x20, 0x1F4)  # as the originals'
    struct.pack_into("<i", st, RUNNER_RANGE, RUNNER_DEFAULT_RANGE)
    if len(routes) == 1:
        struct.pack_into("<i", st, RUNNER_ARM, RUNNER_IDLE)
        return bytes(st) + _path_data(routes[0]), {RUNNER_PATHS: RUNNER_STATE}
    if len(routes) != 2:
        struct.pack_into("<i", st, RUNNER_ARM, RUNNER_GUARD if not routes else -1)
        return bytes(st), {}
    struct.pack_into("<2i", st, RUNNER_ARM, RUNNER_RUN, 0)
    struct.pack_into("<i", st, RUNNER_NODE, min(len(r) for r in routes) - 1)
    blocks, pointers = b"", {}
    for k, nodes in enumerate(routes):
        pointers[RUNNER_PATHS + 4 * k] = RUNNER_STATE + len(blocks)
        blocks += _path_data(nodes)
    return bytes(st) + blocks, pointers


def runner_check(state: bytes) -> str | None:
    """Why a two-path runner's state cannot work: it runs two routes or none."""
    if struct.unpack_from("<i", state, RUNNER_ARM)[0] == -1:
        return "a two-path runner's `path` is one route or two (`;` between them)"
    return None


SORCERER_STATE = 0x34  # sizeof(SorcererState): target 0x08, path 0x0C, role 0x10, range 0x18
SORCERER_PATH, SORCERER_RANGE = 0x0C, 0x18
SORCERER_DEFAULT_RANGE = 0x1D4C  # SorcererState.range (world units): the originals' sentries'
SORCERER_TARGET, SORCERER_ROLE = 0x08, 0x10
SORCERER_CUE = 9  # VILLAGER_CHUNK_LEADER_CUE: the world animation started as a caster rests
SORCERER_CASTER, SORCERER_CAST_POINT = 1, 9  # SORCERER_ROLE_CASTER; the path point it casts at
SORCERER_FREE = 0x2800  # SORCERER_BREAK_RANGE: a player this near (on the ground) frees its captive
SORCERER_NOTICE = 0x1000  # SORCERER_NOTICE_RANGE: it conjures at a player this near, too


def sorcerer_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A sorcerer's SorcererState (a sentry: its watch point the path's first
    point, no target) followed by its PathData (dir +1), as the originals'; one
    walking it (a caster) runs it over and over (dir -1)."""
    st = bytearray(SORCERER_STATE)
    struct.pack_into("<i", st, 0x08, -1)
    struct.pack_into("<i", st, SORCERER_RANGE, SORCERER_DEFAULT_RANGE)
    path = bytearray(_path_data(nodes))
    if len(nodes) < SORCERER_CAST_POINT:
        struct.pack_into("<h", path, 6, 1)
    return bytes(st) + bytes(path), {SORCERER_PATH: SORCERER_STATE}


def sorcerer_check(state: bytes) -> str | None:
    """Why a sorcerer's state cannot work: a caster casts at its path's ninth
    point, and never without it."""
    role = struct.unpack_from("<i", state, SORCERER_ROLE)[0]
    if role == SORCERER_CASTER and state[SORCERER_STATE] < SORCERER_CAST_POINT:
        return (
            f"a sorcerer with a `captive` casts at its `path`'s point {SORCERER_CAST_POINT}: "
            "give it that many"
        )
    return None


LURKER_STATE = 0x3C  # sizeof(LurkerState): post 0x00, path 0x04
LURKER_ROAM, LURKER_HOLD = 0, 1  # LURKER_POST_ROAM, _HOLD
LURKER_LASH = 0xC80  # LURKER_LASH_RANGE: it lashes a player this near (0x5DC up or down)


def lurker_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A lurker's LurkerState: holding where it stands, or with a path roaming
    its points (its PathData after, dir -1, as the originals')."""
    st = bytearray(LURKER_STATE)
    if not nodes:
        struct.pack_into("<i", st, 0, LURKER_HOLD)
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {4: LURKER_STATE}


BSENTRY_STATE = 0x3C  # sizeof(BoltSentryState): cue 0x00, path 0x04, range 0x08, guards 0x28
BSENTRY_CUE, BSENTRY_PATH, BSENTRY_RANGE, BSENTRY_GUARDS = 0x00, 0x04, 0x08, 0x28
BSENTRY_CUES = (0, 1, 2)  # BSENTRY_CUE_NONE, _LEAP (down its path), _PATROL (along it)
BSENTRY_PATROL_CUE = 0x3000  # BSENTRY_PATROL_CUE_RANGE: a player ahead this near cues a patrol
# it rouses with the player within BSENTRY_ROUSE (0x44C up or down) and throws at one
# within BSENTRY_THROW; only a flame or supercharge from within BSENTRY_HIT hurts it
BSENTRY_ROUSE, BSENTRY_THROW, BSENTRY_HIT = 0x1C00, 0xFA0, 0xE10
GRABBER_STATE = 0x3C  # sizeof(GrabberState): home 0x08, held (a shared word's pointer) 0x2C
GRABBER_HOME, GRABBER_HELD = 0x08, 0x2C
BURSTGUN_STATE = 0x78  # sizeof(BurstGunnerState): reload 0x18
BURSTGUN_RELOAD = 0x18
BURSTGUN_FIRE = (
    0x1388  # BURSTGUN_FIRE_RANGE: it fires at a player this near, in view, above its feet
)
SWEEPGUN_STATE = 0x80  # sizeof(SweepGunnerState): yaw limits 0x1C, 0x20; sweepRate 0x28
SWEEPGUN_RATE = 0x28
SWEEPGUN_RANGE = 0x3400  # SWEEPGUN_SWEEP_RANGE: it sweeps at a player this near (0x5DC up or down)
# an armed gunner (flags 1) walks its path once the player enters its first trigger box
BURSTGUN_PATH, BURSTGUN_BOX = 0x1C, 0x28
SWEEPGUN_PATH, SWEEPGUN_BOX = 0x04, 0x34
LOBGUN_STATE = 0x78  # sizeof(LobGunnerState): target path 0x28, aimRange 0x40
LOBGUN_BOX, LOBGUN_TARGETS, LOBGUN_PATH, LOBGUN_AIM = 0x10, 0x28, 0x2C, 0x40
# the two boxes that send an armed gunner walking as the level starts: .box1, .box2
BURSTGUN_RESTARTS, SWEEPGUN_RESTARTS, LOBGUN_RESTARTS = 0x40, 0x4C, 0x44
LOBGUN_SWIPE = 0x9C4  # LOBGUN_SWIPE_RANGE: it swipes at a player this near (0x258 up or down)


def _walking(state: bytes, at: int) -> PathState:
    """A state builder: ``state`` with its path word (``at``) pointing at the
    PathData that follows it."""

    def build(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
        return state + _path_data(nodes), {at: len(state)}

    return build


# BurstGunnerState: not armed (no trigger boxes, no path), reloading 0x50
_BURSTGUN = bytes(BURSTGUN_RELOAD) + struct.pack("<i", 0x50) + bytes(BURSTGUN_STATE - 0x1C)
# SweepGunnerState: not armed, no path, no yaw limits (0xFF), sweeping 0x14
_SWEEPGUN = (
    bytes(0x1C) + struct.pack("<3i", 0xFF, 0xFF, 0) + struct.pack("<i", 0x14)
    + bytes(SWEEPGUN_STATE - 0x2C)
)  # fmt: skip


# BoltSentryState: no cue, no path, its guards out (guards 1)
_BSENTRY = bytes(BSENTRY_GUARDS) + struct.pack("<i", 1) + bytes(BSENTRY_STATE - BSENTRY_GUARDS - 4)


def bolt_sentry_check(state: bytes) -> str | None:
    """Why a bolt sentry's state cannot work: a cue needs a path of two or
    more points (a leap ends at its second)."""
    cue = struct.unpack_from("<i", state, BSENTRY_CUE)[0]
    if cue and (len(state) == BSENTRY_STATE or state[BSENTRY_STATE] < 2):
        return f"cue {cue} needs a path of 2 or more points"
    return None


def gunner_check(state: bytes) -> str | None:
    """Why a gunner's state cannot work: armed (a ``trigger``) it needs a path."""
    if struct.unpack_from("<i", state, 0)[0] == 1 and len(state) in (
        BURSTGUN_STATE,
        SWEEPGUN_STATE,
    ):
        return "an armed gunner walks its path once the player enters its trigger: give it a path"
    return None


def lob_gunner_state(routes: list[list[Vec3]]) -> tuple[bytes, dict[int, int]]:
    """A lob gunner's LobGunnerState (not armed; lobbing at the player at any
    range, else at its target path's points) followed by its target path: a
    count, an index and 0x10-byte points, as the originals' (``PATH_PT``), and
    by the path it walks once armed, with a second route."""
    st = bytearray(LOBGUN_STATE)
    struct.pack_into("<i", st, LOBGUN_AIM, 0x7FFFFFFF)
    targets = bytearray(_path_data(routes[0]))
    struct.pack_into("<h", targets, 6, 1)
    out, words = bytes(st) + bytes(targets), {LOBGUN_TARGETS: LOBGUN_STATE}
    if len(routes) > 1:
        words[LOBGUN_PATH] = len(out)
        out += _path_data(routes[1])
    return out, words


def lob_gunner_check(state: bytes) -> str | None:
    """Why a lob gunner's state cannot work: armed, it needs a path to walk."""
    targets = 8 + 0x10 * state[LOBGUN_STATE]
    if struct.unpack_from("<i", state, 0)[0] == 1 and len(state) == LOBGUN_STATE + targets:
        return "an armed lob gunner walks its `path`'s second route (`;` between them): add one"
    return None


SGUARD_STATE = 0x70  # sizeof(ShempGuardState): range 0x18, target 0x34, path 0x3C
SGUARD_RANGE, SGUARD_TARGET, SGUARD_PATH = 0x18, 0x34, 0x3C
SGUARD_DEFAULT_RANGE = 8  # ShempGuardState.range (in 1024s)


def hooded_guard_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """A hooded guard's ShempGuardState (a patroller with no lookout or peer,
    empty boxes) followed by its PathData: the points it brakes toward after a
    rush (its `target` path too, which only a held post reads)."""
    st = bytearray(SGUARD_STATE)
    struct.pack_into("<i", st, SGUARD_RANGE, SGUARD_DEFAULT_RANGE)
    struct.pack_into("<2i", st, 0x28, -1, -1)
    return bytes(st) + _path_data(nodes), {SGUARD_TARGET: SGUARD_STATE, SGUARD_PATH: SGUARD_STATE}


LOOKOUT_STATE = 0x30  # sizeof(LookoutState): link 0x18, range 0x28
LOOKOUT_LINK, LOOKOUT_RANGE = 0x18, 0x28
LOOKOUT_DEFAULT_RANGE = 8  # LookoutState.range (in 1024s)
FOLLOW_STATE = 0x28  # sizeof(FollowState)
FOLLOW_PARENT, FOLLOW_POS, FOLLOW_ACTIVE = 0, 4, 0x14  # FollowState.parent, .pos, .active
FOLLOW_STAGGER = 9  # FOLLOWER_RELEASE_STAGGER: a parent's followers drop this many frames apart
FOLLOW_PROBE = 0x1000  # its drop lands on the ground within this below its empty, else scatters


def respawner_check(state: bytes) -> str | None:
    """Why a respawner's state cannot work: the type it brings back must be one
    whose state starts with its home."""
    if struct.unpack_from("<i", state, RESPAWN_TYPE)[0] in RESPAWNABLE:
        return None
    return "a respawner's `respawns` is one of " + ", ".join(map(str, sorted(RESPAWNABLE)))


def giver_state(nodes: list[Vec3]) -> tuple[bytes, dict[int, int]]:
    """SuperflameGiverState: its home the importer's (``Kind.home``), a timed
    superflame (kind 0), nobody guarding it (link -1), heading unset (its first
    update takes its facing); followed, with a path, by its PathData."""
    st = bytearray(GIVER_STATE)
    struct.pack_into("<2i", st, GIVER_LINK, -1, -1)
    if not nodes:
        return bytes(st), {}
    return bytes(st) + _path_data(nodes), {GIVER_PATH: GIVER_STATE}


def giver_check(state: bytes) -> str | None:
    """Why a superflame giver's state cannot work: circling reads its path and
    its link."""
    circling = struct.unpack_from("<i", state, GIVER_ALERT)[0]
    guarded = struct.unpack_from("<i", state, GIVER_LINK)[0] != -1
    if circling and not (guarded and len(state) > GIVER_STATE):
        return "a circling superflame giver needs its `link` and a `path` (its middle)"
    return None


@dataclass(frozen=True)
class Ref:
    """A state word holding another actor's index in the level's actor list:
    the actor the property ``prop`` names, or else the scene's only actor of
    type ``type`` (with ``optional``, else none: the state's word stays); a
    tuple of types takes an actor of any of them, and None an actor of any
    type, which the scene must name. With
    ``mutual`` the named actor must name this one back (with the property
    ``back``, if it is another); ``named`` is a state
    word (offset, value) set too when it names one."""

    prop: str
    offset: int
    type: int | tuple[int, ...] | None
    doc: str
    optional: bool = False
    mutual: bool = False
    back: str | None = None
    named: tuple[int, int] | None = None
    own: bool = False  # absent, the word is the actor's own index
    # a state word (offset, value) set if it stands before the one it names in the actor list
    first: tuple[int, int] | None = None

    def takes(self, type_: object) -> bool:
        """Whether an actor of type ``type_`` may be the one it names."""
        if self.type is None:
            return True
        return type_ in self.type if isinstance(self.type, tuple) else type_ == self.type


@dataclass(frozen=True)
class Param:
    """An int property of the actor's (world units), stored as the state word at
    ``offset``; the type's ``state`` holds its default."""

    prop: str
    offset: int
    low: int  # the least value that works
    doc: str
    high: int | None = None  # the greatest value that works (None: no limit)
    values: tuple[int, ...] = ()  # the only values that work (empty: any from low to high)
    flag: int = 0  # nonzero: a 0/1 property setting this bit in the word, keeping the rest
    encode: Callable[[int], int] | None = None  # the word from the value (None: as is)


@dataclass(frozen=True)
class Drive:
    """The world animation the actor starts: the one moving the object the
    property ``prop`` names (an animated mesh: every object that animation
    moves goes with it). It stands at its first pose until the actor resumes
    it, then plays through and halts at its last; with ``back``, resumed again
    it plays back and halts at its first. Its id (``ModifyWorldChunkAnimFlags``)
    is the state word at ``offset``, or ``tag`` when the type's code names one,
    or the actor's ``param`` (its value is the id). With ``hold`` it plays to
    its last key and holds there until the actor branches it on, then plays
    back and halts at its first. ``far_step``: the step its halt at its last key
    must be, for the code that looks for it there (its way there and back then
    take that many steps, however long)."""

    prop: str
    doc: str
    offset: int | None = None
    tag: int = 0
    back: bool = False
    param: str | None = None
    hold: bool = False
    far_step: int | None = None
    # the ids of the animations the property's objects (`;` between them) have, in
    # order: the ones the type's code names; it may leave any out from the end
    tags: tuple[int, ...] = ()
    optional: bool = False  # it may drive none (its state word stays the kind's)
    # a property and the value of it with which the actor drives nothing
    unless: tuple[str, int] | None = None
    # it halts half way there too (at its middle key), its steps as a pair of
    # singers' (``PAIR_STEPS``)
    midway: bool = False
    # a property giving its animation id 0, which the type's code treats apart, and
    # the levels whose code does
    zero: str | None = None
    zero_hosts: frozenset[int] = frozenset()
    watch: bool = False  # it only waits for the animation to start: nothing holds it for the actor


# the steps of an animation two paired singers share: halted (step 0), to its middle
# key, halted (below SINGER_GATE_REWIND_BELOW), to its last, halted (from there on),
# back to its middle (which it reaches at SINGER_GATE_REWIND_STEP) and to its first
PAIR_STEPS = 9
SINGER_REWIND_BELOW, SINGER_REWIND_STEP = 0x14, 0x1E


@dataclass(frozen=True)
class Kind:
    name: str
    anims: int  # model animations the type's code plays (0..anims-1)
    fields: dict[str, int] = field(default_factory=dict)
    path: PathState | None = None  # None: the type takes no path
    path_needed: bool = True  # without one, a type taking a path has its ``state``
    # its ``path`` holds one or more routes, each a path (``;`` between them):
    # how they become its state (in place of ``path``)
    routes: RoutesState | None = None
    most_routes: int = CYCLER_ROUTES  # how many routes its ``path`` may hold
    # starts it at the point of its routes that is itself (route, point), not the first
    begins: Callable[[bytes, dict[int, int], int, int], tuple[bytes, dict[int, int]]] | None = None
    gaits: bool = False  # its code reads the speed and jump of its path's points
    # an armed gunner's: the first of its two boxes that set it walking as the level
    # starts with the player within one (``restart``)
    restarts: int | None = None
    lower: int = 0  # how far below its empty the actor sits (world units)
    placed: PlacedState | None = None  # its state from where it stands (replaces ``state``)
    model_anims: tuple[str, ...] = ()  # ``model``'s actions per animation, if not its own list
    state: bytes = b""  # its state block (a path or the scene's ``state`` replace it)
    model: str | None = None  # the model asset it draws with unless the scene names one
    spawns: dict[int, str] = field(default_factory=dict)  # spawned type -> its model asset
    hosts: frozenset[int] | None = None  # host level ids that run it (None: unchecked)
    role_drives: dict[int, Drive] = field(default_factory=dict)  # by ``role``, in ``drive``'s place
    ref: Ref | None = None
    refs: tuple[Ref, ...] = ()  # more actors it names, after ``ref``
    params: tuple[Param, ...] = ()
    drive: Drive | None = None
    # the state offset of a TriggerBox the scene's ``trap`` mesh fills, and of the
    # trigger slot that arms it (``slot``: neither or both)
    trap: tuple[int, int] | None = None
    # the state offset of a TriggerBox the scene's ``trigger`` mesh fills and of the
    # flags word it then sets to 1 (armed: walking its path once the player is inside;
    # None: the box alone)
    armed: tuple[int, int | None] | None = None
    doorway: int | None = None  # the state offset of a TriggerBox its ``doorway`` mesh fills
    # the state offset of the two TriggerBoxes its two ``hops`` meshes fill, and of
    # the word that sets it to stand at its path's point for the one the player is in
    hops: tuple[int, int] | None = None
    # the property by which others name it, and its state from its own and their
    # indices, in scene order
    named_by: tuple[str, Callable[[bytes, list[int]], bytes]] | None = None
    # the property, and the state word it sets to the next actor (in scene order)
    # with the same value of it
    chain: tuple[str, int] | None = None
    stand_in: int | None = None  # the type it spawns to stand in for the player, drawn as them
    cue_bit: int | None = None  # the state word holding its bit in ``ref``'s cue (one each)
    # the state word pointing at a word every actor of its type in the scene shares
    # (the first one's, after its state), as the original levels lay it out
    shared: int | None = None
    # the shared word is its activation group's (one per group, whatever the types
    # in it; an actor of no group has its own) rather than its type's
    shared_by_group: bool = False
    crowd: int | None = None  # the state word holding how many of its type its group has
    # the state offset of three words (a point) set to where the actor stands (or of
    # each such point)
    home: int | tuple[int, ...] | None = None
    # a formation escort: the state word holding its slot in its whirlwind's ring
    # (the importer numbers each formation's: its lead 0, its wings 1, 2)
    slot: int | None = None
    # a whirlwind a formation rings: the state words of its flags and owner, gated
    # on the formation's lead escort
    gate: tuple[int, int] | None = None
    # why its built state (from its path and params) cannot run, or None
    check: Callable[[bytes], str | None] | None = None
    drawn: bool = True  # False: it has no model (the loader leaves it undrawn)
    # its model's animations hold one frame each, its whole model at most
    # BALLOON_BANK bytes: a balloon's, which the balloonist cutscene moves into a
    # 16 KB bank as the next level streams in, rebasing only the first frame
    still: bool = False
    rescue: bool = False  # a wisp statue: its state and cutscene come from ``rescue``
    # a leader: how many actors may name it (each a ``crew`` kind), whose indices,
    # trigger boxes and wisp paths ``fence_captain_crew`` adds to its state
    leads: int = 0
    # a crew member: the property naming its leader (its ``trigger`` mesh then
    # the box that wakes it, which the leader holds)
    crew: str | None = None
    # a flight target: the state word holding its class on the flight HUD
    # (``Level.build`` sets it) and the class's tally icon type
    tally: int | None = None
    icon: int | None = None
    doc: str = ""  # what it does, for the README


def _glowing(render_list: int) -> dict[str, int]:
    """Drawn on the secondary list, its sheen faces reddening in flame
    (``TickActorFlameGlow``), as the originals of its type."""
    return dict(render_list=render_list, tint_mode=1, cull_radius=32, update_dist=16,
                ground_code=GROUND_VALID)  # fmt: skip


def _chest(**fields: int) -> dict[str, int]:
    """A drawn (render_list 0x20, as InitActorRenderDefaults gives spawned
    actors), never-respawning object settled onto the ground."""
    return dict(kill_group=KILL_NEVER_RESPAWN, render_list=0x20, ground_code=GROUND_VALID, **fields)


def _tinted(**fields: int) -> dict[str, int]:
    """A ``_chest`` on the secondary list, its tinted faces (``indigo_tint``)
    neutral (ACTOR_TINT_NEUTRAL) until its code says otherwise."""
    return _chest(**fields) | dict(render_list=0x90, tint0=0x18, tint1=0x86, tint2=0xA1)


_SUPERFLAME = Param(
    "superflame",
    GIVER_KIND,
    0,
    "how long the superflame a superflame giver grants lasts: 0 0x384 frames, 1 for good, "
    "2 0x30C frames, 3 for good and granted from farther",
    high=len(SUPERFLAME_FRAMES) - 1,
)
_STONE = {BOULDER_DEBRIS + k: "actors/pebble" for k in range(3)}
_STAVES = {BOULDER_DEBRIS: "actors/stave", BOULDER_DEBRIS + 1: "actors/stave",
           BOULDER_DEBRIS + 2: "actors/splinter"}  # fmt: skip


def _bonus(offset: int, default: int) -> Param:
    return Param(
        "bonus",
        offset,
        1,
        f"a flight target's time bonus: 1, 2 or 3 seconds onto the clock (default {default}), "
        "paid out when it is taken",
        high=3,
    )


_TARGET_SHARDS = {FLIGHT_TARGET_SHARD + k: "actors/target_shard" for k in range(13)}
_CHEST_SHARDS = {FLIGHT_CHEST_SHARD: PLANK, FLIGHT_CHEST_SHARD + 1: PLANK,
                 FLIGHT_CHEST_SHARD + 2: CHIP}  # fmt: skip
_TALLIED = (
    "; taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), "
    "which flies to the clock"
)


def balloon_hubs(hub: int) -> tuple[int, ...]:
    """The hubs hub ``hub``'s balloonist offers a flight to on a fresh game: every
    hub below it (talking to it unlocks them; level 10's offers level 20 only
    once 10 wisps are rescued, the next only past each hub's own goal)."""
    return tuple(h for h in HUBS if h < hub)


def balloon_flights(hub: int) -> tuple[int, ...]:
    """Every level its balloonist may ever fly to: any other hub, once goals or
    level 60's balloonist unlock it, and from level 30 an egg thief's level."""
    return tuple(h for h in HUBS if h != hub) + (HINT_LEVELS if hub == HINT_HUB else ())


def _balloonist(hub: int) -> Kind:
    """Hub ``hub``'s balloonist: its type runs only in that hub's overlay."""
    lower = ", ".join(str(h) for h in balloon_hubs(hub))
    offers = (
        f"level{'s' if len(balloon_hubs(hub)) > 1 else ''} {lower}"
        if hub > HUBS[0]
        else "level 20, once 10 wisps are rescued"
    )
    hints = (
        "; talked to again short of 5 eggs, he gives a hint, at random: about an egg thief in "
        "level 11, "
        "21 or 22 not yet robbed, with a flight there, or about level 40's or 45's, without"
        if hub == HINT_HUB
        else ""
    )
    return Kind(
        "balloonist",
        anims=1,
        state=BALLOONIST_STATE,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),  # as the originals'
        model="actors/balloonist",
        hosts=frozenset({hub}),
        ref=Ref("balloon", 0, BALLOON, "a balloonist's balloon: the balloon actor's name"),
        doc=f"walked up to (within {TALK_RANGE} units, facing it while it faces the player, "
        f"once they have been {TALK_REARM} units away), it talks and offers a flight in its "
        f"`balloon` to another hub ({offers}; the player picks one{hints}): the player boards, the "
        "balloon lifts off and the chosen level streams in, where a balloon comes down and sets "
        "them on its spawn. A level it may fly to that the disc lacks is a way station: a green "
        "with, in a hub, a balloonist who flies them on",
    )


_SOLDIER = Kind(
    "soldier",
    # SOLDIER_IDLE, _CHASE, _SHOVE, _KNOCKED, _ALERT, (5), _ANIM_LOOK_AROUND, (7), _GUNNER,
    # _ANIM_SHOUT, (0xA), _IN_POST, _ANIM_HIDE, (0xD, 0xE), _ANIM_ALERT_SHORT, _ENTER_POST,
    # _ANIM_POP_OUT
    anims=0x12,
    fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
    path=soldier_state,
    path_needed=False,
    state=soldier_state([])[0],
    home=(0, SOLDIER_HOME),
    armed=(SOLDIER_VOL, None),
    check=soldier_check,
    model="actors/soldier",
    hosts=_indices(6),
    ref=Ref(
        "link",
        SOLDIER_LINK,
        (BREAKABLE_PROP, FIREBALL_CANNON),
        "a soldier's: the post (a breakable prop) it runs to and hides in (roles 5, 6), or "
        "its fireball cannon (roles 2, 3, 6, 8)",
        optional=True,
    ),
    refs=(
        Ref(
            "rival",
            SOLDIER_LINK2,
            (SOLDIER, SOLDIER_B),
            "a soldier's: the dueling soldier it fires at (role 3), or the gunner taking turns "
            "with it (role 8)",
            optional=True,
            first=(SOLDIER_VOLLEY, 0x1E),  # of two duelists one opens fire, as the originals'
        ),
    ),
    params=(
        Param(
            "role",
            SOLDIER_KIND,
            0,
            "a soldier's: 0 patrols its `path`, 1 stands guard, 2 runs to its cannon, 3 duels, "
            "4 patrols within bounds, 5 wanders and runs to its post, 6 wanders and runs to its "
            "cannon (a type 216: its post), 8 mans its cannon, 9 keeps near home, 10 guards "
            "within bounds, 11 shoves",
            values=SOLDIER_KINDS,
        ),
    ),
    doc="keeps its `role` until the player comes near: a patrol (0) walks its `path`, "
    "pausing to look about at each point, and a guard (1) stands; once the player comes "
    f"within {SOLDIER_NOTICE:#x} units ({SOLDIER_SENTRY:#x} for a guard, which rouses its "
    "whole `group`) it turns, shouts and chases them, shoving one within "
    f"{SOLDIER_SHOVE:#x} back (its model's `[hurt]` sphere), and walks home once 0x1800 from "
    f"home. A short-leash one (9) chases a player within {SOLDIER_SHORT:#x}, giving up 0x1000 "
    "from home; a shover (11) only turns to them and shoves. Bounded ones (4 patrols, 10 "
    "guards) chase until they enter their `trigger` mesh's bounds (across) or stray 0x3000; "
    "struck, their `group` runs for its posts. A to-post one (5) wanders round its spot and, "
    "the player near, its `group` shouts and runs for their posts (`link`, a breakable prop): "
    "each climbs in, the post wobbling, and hides; once a flame breaks the post it crouches "
    "there, popping up at the player whenever they look away. A gunner (8) mans its fireball "
    "cannon (`link`), circling it to keep it between itself and the player and, once on screen "
    f"0x50 frames, lobs a fireball (type {FIREBALL}) at a player in sight 0x1400..0x3C00 away "
    "every 0xB4 frames (its `rival` waiting half that); a cannon runner (2; 6 for a type 214) "
    "alerts its group with the player near and runs to man its cannon. A duelist (3) fires "
    "its cannon at its `rival`'s in turn, and both turn gunners once the player comes near. Any "
    "hit knocks it away and it bursts, dropping `drop_kind`, except in its post (even once the "
    "post is gone)",
)


_SPARKS = {FALLING_SPARK + k: "actors/pellet" for k in range(3)}


_THROWER_DRIVE = Drive(
    "drives",
    "a boulder thrower's or gatekeeper's world animation",
    offset=THROWER_ANIM,
    optional=True,
)
_THROWER_TYPES = (BOULDER_THROWER, BOULDER_THROWER_B, GATEKEEPER, GATEKEEPER_B)
# level 43's overlay runs the first of each, level 44's the other
_THROWER_HOST = {BOULDER_THROWER: 21, GATEKEEPER: 21, BOULDER_THROWER_B: 22, GATEKEEPER_B: 22}


def _rider(ready: int) -> Param:
    return Param(
        "ready",
        ready,
        0,
        "a boulder thrower's or gatekeeper's with a `catcher`: 1 walks up at once, 0 once the "
        "one naming it its `partner` was flung",
        values=(0, 1),
    )


def _catcher(command: int) -> Ref:
    return Ref(
        "catcher",
        BTHROW_CATCHER,
        AUTOMATON,
        "a boulder thrower's or gatekeeper's: the automaton who catches and flings it",
        optional=True,
        named=(command, RIDES),
    )


_NEXT_UP = Ref(
    "partner",
    BTHROW_PARTNER,
    _THROWER_TYPES,
    "a boulder thrower's or gatekeeper's: the next one up, once its `catcher` flings it",
    optional=True,
)
_THROWER_PARAMS = (
    Param(
        "wake",
        BTHROW_WAKE,
        0,
        "a boulder thrower's or gatekeeper's: 1 is roused from the start, 0 idles until its "
        "group is",
        values=(0, 1),
    ),
    Param(
        "alert",
        BTHROW_ALERT,
        0,
        "a boulder thrower's or gatekeeper's: 1 rouses its whole `group` once roused itself",
        values=(0, 1),
    ),
    Param("reach", BTHROW_SIGHT, 1, "a boulder thrower's: how near (world units) it throws"),
    Param(
        "advance",
        BTHROW_FLAGS,
        0,
        "a boulder thrower's: 1 walks its `path` once the player comes within `range` (world "
        "units)",
        values=(0, 1),
        flag=BTHROW_F_ADVANCE,
    ),
    Param(
        "range",
        BTHROW_ADVANCE,
        1,
        "an advancing boulder thrower's: how near (world units) the player sets it walking",
    ),
)


_BARRELS = (FLOATING_BARREL, FLOATING_MINE)
_HOLDERS = (MOUNT, CARRIED_THROWER)
_MINE_BITS = {WOOD_SHARD: PLANK, BOULDER_DEBRIS + 1: "actors/stave",
              BOULDER_DEBRIS + 2: "actors/splinter"}  # fmt: skip
_OCCUPANTS = {FLOATING_BARREL: "actors/floating_barrel", FLOATING_MINE: "actors/floating_mine",
              **_STAVES, **_MINE_BITS}  # fmt: skip
_BARREL_HOLDER = Ref(
    "link",
    BARREL_LINK,
    _HOLDERS,
    "a floating barrel's or mine's: the mount or carried thrower holding it (which names it back)",
    optional=True,
    mutual=True,
)


KINDS: dict[int, Kind] = {
    WAR_DRUM: Kind(
        "war drum",
        anims=4,  # WARDRUM_WAIT, (1), WARDRUM_BEAT, WARDRUM_KNOCKED
        # WarDrumState: slot 0, its first wait, its reload (the rest zero)
        state=struct.pack("<2i24xi4x", 0, DRUM_FIRST_WAIT, DRUM_RELOAD_TICKS),
        fields=dict(
            render_list=0x20,
            cull_radius=32,
            update_dist=96,
            drop_kind=GEM_5,
            ground_code=GROUND_VALID,
        ),  # fmt: skip
        model="actors/war_drum",
        hosts=_indices(18, 19),
        params=(
            Param(
                "slot",
                0,
                0,
                "the trigger slot (and world animation id) its beats set: "
                "a damage ground's `[slot]`",
                high=DRUM_SLOTS - 1,
            ),  # fmt: skip
            Param("wait", DRUM_WAIT, 1, "frames before its first beat"),
            Param(
                "reload",
                DRUM_RELOAD,
                1,
                f"frames between beats (after each beat's {DRUM_BEAT_TICKS:#x})",
            ),  # fmt: skip
        ),
        drive=Drive("drives", "a war drum's world animation", param="slot", hold=True),
        doc=f"beats now and then: each beat sets trigger slot `slot` for {DRUM_BEAT_TICKS:#x} "
        "frames, arming the damage ground with that `[slot]`, and plays the animation it "
        "`drives` to its last key, holding there, then back. Flame or charge knocks it away "
        "(dropping `drop_kind`); its slot then stays clear",
    ),
    FLIGHT_RING: Kind(
        "flight ring",
        anims=1,
        fields=dict(render_list=0x20, cull_radius=80, update_dist=80),
        model="actors/flight_ring",
        hosts=_indices(11, 17),
        placed=plane_state(1),
        params=(_bonus(0x14, 1),),
        tally=0x18,
        icon=387,
        doc=f"an upright ring spinning in the plane across the way it faces; flown through "
        f"(within {RING_RANGE} units of its empty and {PLANE_RANGE} of its plane) it is "
        f"taken{_TALLIED}",
    ),
    FLIGHT_TARGET: Kind(
        "flight target",
        anims=1,
        # it pulses green (its tint, ``indigo_tint``)
        fields=dict(render_list=0xA0, cull_radius=80, update_dist=80, tint2=0xA0),
        model="actors/flight_target",
        spawns=_TARGET_SHARDS,
        hosts=_indices(5, 11, 17, 23),
        placed=plane_state(3),
        params=(_bonus(0x14, 3),),
        tally=0x18,
        icon=388,
        doc=f"an upright target facing the way it faces; flown through (within {TARGET_RANGE} "
        f"units of its empty and {PLANE_RANGE} of its plane) it bursts into 13 shards "
        f"(types 374..386){_TALLIED}",
    ),
    FLIGHT_CHEST: Kind(
        "flight chest",
        anims=1,
        state=struct.pack("<3i", 3, 0, 0x80),  # FlightChestState: reward, class (as the disc's)
        fields=dict(
            render_list=0x90, cull_radius=80, update_dist=16, tint2=0xA1, tint1=0x86, tint0=0x18
        ),
        model="actors/flight_chest",
        spawns=_CHEST_SHARDS,
        hosts=frozenset(game.FLIGHT_LEVELS),
        params=(_bonus(0, 3),),
        tally=4,
        icon=389,
        doc=f"humming; a flame or a charge breaks it into shards (types 478..480){_TALLIED}",
    ),
    FLAME_FLIGHT_TARGET: Kind(
        "flame flight target",
        anims=1,
        state=struct.pack("<3i", 0, 2, -1),  # FlameTargetState: class, reward, no world animation
        fields=dict(render_list=0x20, cull_radius=96, update_dist=16),
        model="actors/flame_target",
        spawns={FLAME_FLIGHT_TARGET_SPENT: "actors/flame_target_lit"},
        drive=Drive("drives", "a flame flight target's world animation", offset=8, optional=True),
        hosts=_indices(11, 29),
        params=(_bonus(4, 2),),
        tally=0,
        icon=491,
        doc=f"an unlit brazier; flamed, it lights (becoming type 399, the "
        f"`actors/flame_target_lit` model), and plays the animation it `drives` (if any) "
        f"through, once{_TALLIED}",
    ),
    CYCLING_FLIGHT_TARGET: Kind(
        "cycling flight target",
        anims=3,  # FTARGET_ACTIVE, FTARGET_STRUCK (plays out), FTARGET_SPENT
        fields=dict(render_list=0x20, cull_radius=48, update_dist=255),
        routes=cycler_state,
        begins=cycler_begins,
        model="actors/cycling_target",
        spawns={
            TUMBLE_SHARD: PLANK,
            TUMBLE_SHARD + 1: PLANK,
            TUMBLE_SHARD + 2: CHIP,
            SPLASH: "actors/splash",
        },
        hosts=_indices(23),
        params=(_bonus(CYCLER_REWARD, 3),),
        tally=CYCLER_TALLY,
        icon=396,
        doc=f"flies its `path`'s {CYCLER_ROUTES} routes in turn (`;` between them; fewer "
        f"repeat), round and round, {CYCLER_LEG_FRAMES} updates from point to point, banking "
        "into its turns; it starts at the point that is itself, if a route names it, else at its "
        "first route's first, and from each route's last point flies on to the next route's "
        "first. A flame or superflame strikes it: it throws 9 shards (types 359..361), is "
        "knocked on, falls and, landing on the ground "
        f"below, splashes (type 400) and is gone{_TALLIED}",
    ),
    BOBBING_FLIGHT_TARGET: Kind(
        "bobbing flight target",
        anims=3,  # FTARGET_ACTIVE, FTARGET_STRUCK (plays out), FTARGET_SPENT
        fields=dict(render_list=0x20, cull_radius=80, update_dist=16),
        # BobberState: a 3 s time bonus, class 0 (``Level.build`` sets it), phase 0;
        # its home point (0x0C..0x14, the importer's: ``home``) is where it bobs from
        state=struct.pack("<i32x", 3),
        home=BOBBER_HOME,
        model="actors/bobbing_target",
        spawns={BOBBER_SPINOFF: "actors/bobber_spinoff", SPLASH: "actors/splash"},
        hosts=_indices(29),
        params=(
            _bonus(BOBBER_REWARD, 3),
            Param(
                "phase",
                BOBBER_PHASE,
                0,
                "a bobbing flight target's: where in its bob it starts, in ticks from the top "
                f"(of {BOBBER_PERIOD:#x}: {BOBBER_PERIOD // 2:#x} starts it at the bottom)",
                high=BOBBER_PERIOD - 1,
            ),
        ),
        tally=BOBBER_TALLY,
        icon=394,
        doc="bobs up and down over where it stands (from there to 4 m above, once every "
        f"{BOBBER_PERIOD // TICKS_PER_SECOND} s, starting `phase` ticks past the top). A flame "
        "or superflame strikes it: it throws off a spinning part (type 232, gone once it "
        f"lands or after {SPINOFF_TICKS // TICKS_PER_SECOND} s), is knocked away from the "
        "player, falls and, landing on the ground below, splashes (type 400) and is gone{_TALLIED}",
    ),
    BANKING_FLIGHT_TARGET: Kind(
        "banking flight target",
        anims=3,  # BANKER_FLY, BANKER_STRUCK (plays out), BANKER_FLEE
        fields=dict(render_list=0x20, cull_radius=64, update_dist=255),
        path=banker_state,
        model="actors/banking_target",
        spawns={
            SPARK_DEBRIS: CHIP,
            SPARK_DEBRIS + 1: CHIP,
            SPARK_DEBRIS + 2: PLANK,
            SPLASH: "actors/splash",
        },
        hosts=_indices(5, 17, 23),
        params=(_bonus(BANKER_REWARD, 3),),
        tally=BANKER_TALLY,
        icon=393,
        doc="flies its `path` round and round, banking into its turns: it starts at the "
        "point nearest where it stands and flies on from there, "
        f"{BANKER_LEG_FRAMES} updates from point to point (on level 35 "
        f"{BANKER_FLAT_LEG_FRAMES}, level at the height it stands at). A flame or superflame "
        f"strikes it: it throws {BANKER_SPARKS} sparking embers (types 481..483), is knocked "
        "on, falls and, landing on the ground below, splashes (type 400) and is "
        f"gone{_TALLIED}",
    ),
    PATH_ENGINE: Kind(
        "flying engine",
        anims=1,
        fields=dict(render_list=0x20, cull_radius=80, update_dist=255),
        path=smoker_state,
        model="actors/flying_engine",
        spawns={SPARK_DEBRIS: CHIP, SPARK_DEBRIS + 1: CHIP, WRECK_EMBER: "actors/wreck_ember"},
        hosts=_indices(5, 29),
        doc="a flying train's engine: flies its `path` round and round (snapping onto its "
        f"first point, then {SMOKER_LEG_FRAMES} updates from point to point; a train's "
        "engine and cars each name the one path starting from the point it stands on), puffing "
        "smoke from its fourth attach point every 4th update. A supercharge (in flight, a "
        "car target's burst) blasts it: it throws 6 sparking embers (types 481, 482) and a "
        "burning piece (type 362) and is gone",
    ),
    PATH_CAR: Kind(
        "flying car",
        anims=1,
        fields=dict(render_list=0x20, cull_radius=80, update_dist=255),
        path=smoker_state,
        model="actors/flying_car",
        spawns={SPARK_DEBRIS: CHIP, SPARK_DEBRIS + 1: CHIP, WRECK_EMBER: "actors/wreck_ember"},
        hosts=_indices(5, 29),
        doc="a flying train's car: flies its `path` as an engine does (without the smoke), "
        "carrying a car target on its first attach point. A supercharge blasts it as it "
        "does an engine",
    ),
    CAR_TARGET: Kind(
        "car target",
        anims=1,
        # RiderState: reward, class (``Level.build`` sets it), host, timer
        state=struct.pack("<4i", 3, 0, 0, 0),
        fields=dict(render_list=0x3F, cull_radius=80, update_dist=255),
        model="actors/car_target",
        spawns={
            TUMBLE_SHARD: PLANK,
            TUMBLE_SHARD + 1: PLANK,
            TUMBLE_SHARD + 2: CHIP,
        },
        hosts=_indices(5, 29),
        ref=Ref("car", RIDER_HOST, (PATH_CAR, PATH_ENGINE), "the flying car it rides: its name"),
        params=(_bonus(RIDER_REWARD, 3),),
        tally=RIDER_TALLY,
        icon=490,
        doc="rides its `car`'s first attach point, turned as it turns (where it stands is "
        "ignored). A flame strikes it: it bursts into 9 shards (types 359..361) and blasts "
        f"all within {RIDER_BLAST} units as a supercharge would, so its car (and any car, "
        f"engine or car target near) goes too{_TALLIED}",
    ),
    PRESSURE_SWITCH: Kind(
        "pressure switch",
        anims=2,  # PSWITCH_UP, PSWITCH_DOWN
        state=bytes(8),  # SwitchState: shift, idx
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/pressure_switch",
        hosts=_indices(0),
        ref=Ref("sequence", 4, SEQUENCED_PROP, "a pressure switch's sequenced prop"),
        cue_bit=0,
        doc=f"a pad on the floor: stepped on, it cues its `sequence` (one of the "
        f"{PRESSURE_SWITCHES} switches each prop needs); stepping on one again resets them "
        "all. The pads blink while the prop's animation plays",
    ),
    SEQUENCED_PROP: Kind(
        "sequenced prop",
        anims=0,
        drawn=False,
        state=bytes(0xC),  # PropAnimState: chunkAnim, timer, primed
        fields=dict(render_list=0x20, update_dist=255, frame_rate=0, cull_radius=0),
        hosts=_indices(0),
        drive=Drive(
            "drives",
            "a sequenced prop's world animation",
            offset=0,
            back=True,
            far_step=SEQPROP_FAR_STEP,
        ),
        doc=f"unseen: once its {PRESSURE_SWITCHES} pressure switches are all down it plays "
        "the animation it `drives` (2 s or longer) to its end, once; with level 15 visited it is "
        "there as the hub loads",
    ),
    CHARGE_REACT_PROP: Kind(
        "charge-reactive prop",
        anims=2,  # CREACT_IDLE, CREACT_REACT
        state=bytes(4),
        fields=dict(render_list=0x20, ot_bias=2),
        model="actors/charge_prop",
        hosts=_indices(2, 25),
        doc="solid; a charge plays its reaction animation once",
    ),
    FLAME_CHUNK_TRIGGER: Kind(
        "flame trigger",
        anims=3,  # FLAMETRIG_ARMED, FLAMETRIG_FIRED, FLAMETRIG_SPENT
        state=bytes(4),  # the world animation's id
        fields=dict(render_list=0x20, ot_bias=2),
        model="actors/flame_trigger",
        hosts=_indices(2),
        drive=Drive("drives", "a flame trigger's world animation", offset=0),
        doc="flamed, it lights (its last animation holds) and plays the animation it "
        "`drives` through, once",
    ),
    FLAME_CHUNK_SWITCH: Kind(
        "flame switch",
        anims=2,  # FCSWITCH_IDLE, FCSWITCH_TRIPPED
        state=struct.pack("<2i", -1, 0),  # FlameChunkSwitchState: re-arm timer
        fields=dict(render_list=0x20),
        model="actors/flame_switch",
        hosts=_indices(32),
        drive=Drive("drives", "a flame switch's world animation", tag=SWITCH_CHUNK, back=True),
        doc="flamed, it flares and plays the animation it `drives` to its end; flamed again "
        "(0x50 frames on) it plays it back. Every flame switch moves every animation "
        "flame switches drive",
    ),
    BREAKABLE_ROCK: Kind(
        "breakable rock",
        anims=1,
        state=bytes(0x14),  # BreakableRockState
        fields=_tinted(drop_kind=GEM_5),
        model="actors/breakable_rock",
        spawns=SPARKLE_SHARDS,
        hosts=_ROCK_HOSTS,
        doc="flame or charge only shakes it; a supercharge shatters it and drops `drop_kind`",
    ),
    CRACKING_BOULDER: Kind(
        "cracking boulder",
        anims=1,
        state=bytes(0x14),  # CrackingBoulderState
        fields=_tinted(drop_kind=GEM_5),
        model="actors/cracking_boulder",
        spawns=_STONE,
        hosts=_BOULDER_HOSTS,
        doc="a charge bursts it at once; flamed, it cracks and smokes a while first. Its "
        "burst knocks the player back, sets off boulders near it and drops `drop_kind`",
    ),
    FLOATING_BARREL: Kind(
        "floating barrel",
        anims=2,  # FLOATBARREL_FLOAT, FLOATBARREL_FUSE
        state=BARREL_STATE,
        # the originals' cull and update distances; it settles with its centre on the
        # ground or water below (half sunk: afloat)
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/floating_barrel",
        spawns=_STAVES,
        hosts=_indices(31),
        ref=_BARREL_HOLDER,
        doc="floats where it stands, its centre settled on the ground or water below, solid "
        "(a sphere round its centre). A charge or supercharge bursts it at once; flamed, it "
        f"shakes {BARREL_FUSE_TICKS // TICKS_PER_SECOND} s first. Bursting, it throws staves "
        "and splinters (types 151..153), and its blast knocks a player near it back (a "
        "health) and bursts barrels near it, then it is gone. No floor: a player landing on "
        "it slides off. Held (`link`, a mount or carried thrower naming it back), it rides "
        "its holder, and goes with it",
    ),
    FLOATING_MINE: Kind(
        "floating mine",
        anims=2,  # FLOATBARREL_FLOAT, (1)
        state=BARREL_STATE,
        fields=_tinted(cull_radius=32, update_dist=16) | dict(kill_group=0x7F),
        model="actors/floating_mine",
        spawns=_MINE_BITS,
        hosts=_indices(31),
        ref=_BARREL_HOLDER,
        doc="floats as a floating barrel does. A charge sets it running at the best target "
        "ahead (anything a hit reaches, within 0x4000 units; unless a carried thrower holds "
        "it), bursting on what it strikes; a supercharge bursts it at once, and its blast "
        "knocks a player near it back. Held (`link`), it rides its holder. Its empty is its "
        "centre: at the floor's height it bursts instead of running",
    ),
    HATCH: Kind(
        "hatch",
        anims=5,  # HATCH_IDLE, _WAIT, _OPEN, _SEALED_IDLE, _SEALED_WAIT
        state=bytes(0x10),  # HatchState: the barrel kind
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/hatch",
        spawns=_OCCUPANTS,
        hosts=_indices(31),
        params=(
            Param(
                "armored",
                HATCH_KIND,
                0,
                "a hatch's: 1 the sealed kind, holding a mine "
                "(only a charge or supercharge opens it)",
                values=(0, 1),
            ),  # fmt: skip
        ),
        doc="holds a floating barrel (`armored` 1: a mine). Any hit (the sealed kind: a "
        "charge or supercharge) opens it, releasing its occupant struck alike (a charged mine "
        "runs); it closes again once its occupant is gone (lifted or burst) with the player "
        "0x400 and the camera 0xA00 off",
    ),
    HATCH_CARRIER: Kind(
        "hatch carrier",
        anims=4,  # HCARRIER_WAIT, _LIFT (takes it on frame 4), _THROW (on frame 6), _KNOCKED
        state=bytes(HCARRIER_STATE),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/hatch_carrier",
        spawns=_OCCUPANTS,
        hosts=_indices(31),
        ref=Ref("link", HOLDER_LINK, HATCH, "a hatch carrier's: the hatch it empties"),
        doc="waits by its hatch (`link`) and, each time it waits shut, lifts out its "
        "occupant (a barrel or mine) between its hands (attach points 0 and 1), opening it, "
        "and throws it tumbling away to its left, 0x1E frames apart; a tumbling barrel pins a "
        "player it rolls into. A flame or supercharge knocks it away and it bursts, dropping "
        "`drop_kind`",
    ),
    MOUNT: Kind(
        "mount",
        anims=3,  # MOUNT_IDLE, _REACT, _KNOCKED
        state=struct.pack("<5i", -1, 0, 0, 0, 0),  # MountState: no rider yet
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/mount",
        hosts=_indices(31),
        ref=Ref(
            "link",
            HOLDER_LINK,
            _BARRELS,
            "a mount's: the floating barrel or mine it carries (which names it back)",
            mutual=True,
        ),
        doc="carries its rider (`link`, a floating barrel or mine) raised on its back, facing "
        "the player and starting at one within 0x800 units (0x800 up or down). Any hit "
        "knocks it away, and so does its rider bursting or running, and it bursts, dropping "
        "`drop_kind`",
    ),
    CARRIED_THROWER: Kind(
        "carried thrower",
        # CTHROW_HELD_WAIT, _RISE, _READY, _SWING, _LOWER, _GLOAT, then the bare set (6..10),
        # _DROP, _KNOCKED
        anims=13,
        state=struct.pack("<6i", -1, 0, 0, 0, 0, 0),  # CarriedThrowerState: holding nothing
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/carried_thrower",
        hosts=_indices(31),
        ref=Ref(
            "link",
            HOLDER_LINK,
            _BARRELS,
            "a carried thrower's: the floating barrel or mine it swings (which names it back)",
            mutual=True,
        ),
        doc="holds its barrel or mine (`link`) between its hands (attach points 0 and 1): "
        f"once the player comes within {CTHROW_NOTICE:#x} units (0xC00 up or down) it raises "
        f"it and swings it at one within {CTHROW_SWING:#x}, pinning them (a health), gloating "
        "if it lands, and lowers it once they are 0x1600 off. Once its prop bursts or runs "
        "it drops it and fights bare-handed, and then a flame knocks it away and it bursts, "
        "dropping `drop_kind`",
    ),
    BALLOON: Kind(
        "balloon",
        anims=1,
        state=BALLOON_STATE,
        fields=dict(render_list=0x20, cull_radius=60, update_dist=16),  # as the originals'
        model="actors/balloon",
        hosts=BALLOON_HOSTS,
        still=True,
        doc="bobs where it stands (0x100 units up and down); a hub's balloonist flies the "
        "player off in it. A hub scene placing one is placed by its spawn, where a balloon "
        "flight to it sets the player down (`indigo_origin`)",
    ),
    **{BALLOONIST + k: _balloonist(hub) for k, hub in enumerate(HUBS)},
    BREAKABLE_PROP: Kind(
        "breakable prop",
        anims=3,  # BPROP_IDLE, BPROP_WOBBLE, BPROP_BREAK
        state=bytes(4),  # its window for a second supercharge
        fields=dict(render_list=0x20, ground_code=GROUND_VALID, cull_radius=56),
        model="actors/breakable_prop",
        hosts=_indices(6),
        doc="solid; a flame breaks it (its last animation plays, then it is gone), and "
        "so do two supercharges",
    ),
    BREAKABLE_WALL: Kind(
        "breakable wall",
        anims=2,  # BWALL_ANIM_PLAIN, BWALL_ANIM_ARMORED
        state=bytes(0x1C),  # BreakableWallState: plain
        fields=dict(kill_group=KILL_NEVER_RESPAWN, render_list=0x20, cull_radius=40),
        model="actors/breakable_wall",
        spawns={WALL_PART: "actors/wall_part", RUBBLE_SHARD: "actors/rubble"},
        hosts=_indices(27),
        lower=-WALL_RISE,
        params=(Param("armored", 0x10, 0, "1: only a supercharge breaks it", high=1),),
        doc="stands across the way it faces (its four parts, type 132, block and take the "
        "hits up to 0.8 m above its empty); any hit, or with `armored` only a "
        "supercharge, blows it into rubble",
    ),
    **{
        type_: Kind(
            "superflame giver",
            anims=anims,
            fields=dict(render_list=0x20, cull_radius=32, update_dist=255),
            model="actors/superflame_giver",
            model_anims=("Idle", "Cast", "Circle")[:anims],
            hosts=hosts,
            path=giver_state,
            path_needed=False,
            state=giver_state([])[0],
            home=0,
            check=giver_check,
            ref=Ref(
                "link",
                GIVER_LINK,
                ROCK_THROWER,
                "a superflame giver's: the rock thrower guarding it",
                optional=True,
            ),
            params=(
                _SUPERFLAME,
                Param(
                    "circling",
                    GIVER_ALERT,
                    0,
                    "a superflame giver's: 1 circles its `path`'s first point until its `link` "
                    "is gone or lets it go",
                    values=(0, 1),
                ),
            ),
            doc="floats where it stands, turning to the player; walked up to (facing it, "
            f"within {GIVER_RANGE} units, {GIVER_RANGE_FAR} with `superflame` 3) while no "
            "superflame runs, it flies in front of the player under a close camera, casts, "
            "and grants the "
            f"superflame{what}. The player then turns the way it faced when placed and "
            "breathes a superflame; a superflame's breath hits as a supercharge does. With a "
            "`link`, a rock thrower, it grants nothing until that is gone; `circling` 1, it "
            "goes round its `path`'s first point meanwhile, and not, it walks the path to a new "
            "home once the thrower naming it its `partner` is struck or sees the player",
        )
        for type_, anims, hosts, what in (
            (SUPERFLAME_GIVER, 2, _indices(14), ""),
            (SUPERFLAME_GIVER_B, 3, _indices(27), ""),
            (SUPERFLAME_GIVER_ALT, 2, _indices(27), " (later in its cast, motes reaching farther)"),
        )
    },
    **{
        type_: Kind(
            "checkpoint",
            anims=2,  # CHECKPT_ANIM_REST, CHECKPT_ANIM_FLASH
            state=bytes(4),  # none read (the original levels give it a zero word)
            fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
            model="actors/checkpoint",
            hosts=hosts,
            doc=f"touched (the player within {CHECKPOINT_RANGE} units across and "
            f"{CHECKPOINT_DZ} up or down of its empty), it is where the player comes back "
            "after a lost life, standing on its empty and facing the way it faces; it "
            f"flashes (its second animation) for {CHECKPOINT_FLASH} frames and takes another "
            f"touch once the player has been {CHECKPOINT_REARM} units away. What the player "
            "broke or collected before touching it stays gone",
        )
        for type_, hosts in (
            (CHECKPOINT, _indices(0, 1, 2, 3, 4, *range(18, 23), *range(24, 29), 30, 31, 32)),
            (CHECKPOINT_B, _indices(*range(6, 11))),
            (CHECKPOINT_C, _indices(*range(12, 17))),
        )
    },
    LEVEL_EXIT: Kind(
        "exit whirlwind",
        anims=1,
        state=bytes(0x10),  # ExitWhirlState: depth 0, the default 0x2000
        fields=dict(render_list=0x20, cull_radius=48, update_dist=96),
        model="actors/exit_whirl",
        hosts=_EXIT_HOSTS,
        lower=EXIT_SINK,
        doc="stepped into, lifts the player up and back to the hub (level `indigo_level` "
        "/ 10 * 10), which the disc must carry",
    ),
    WHIRLWIND: Kind(
        "whirlwind",
        anims=0,
        drawn=False,  # the level draws its plume
        state=struct.pack("<5i", WHIRL_HEIGHT, WHIRL_RADIUS, 0, 0, -1),
        # no model to animate or cull by
        fields=dict(render_list=0x20, update_dist=16, frame_rate=0, cull_radius=0),
        hosts=_WHIRL_HOSTS,
        gate=(WHIRL_FLAGS, WHIRL_OWNER),
        ref=Ref(
            "owner",
            WHIRL_OWNER,
            (KEY, WISP_STATUE, GEMS[0]),
            "a whirlwind's: the key, wisp statue or gem worth 1 it waits on",
            optional=True,
            named=(WHIRL_FLAGS, WHIRL_GATED),
        ),
        params=(
            Param("height", 0, WHIRL_LOWEST, "how far above its empty it lifts the player"),
            Param("radius", 4, 1, "how near its empty (across) the player is lifted"),
            Param(
                "idle",
                WHIRL_FLAGS,
                0,
                "a whirlwind's: 1 keeps it off until the player comes near, and it idles "
                "again a while after each lift",
                high=1,
                flag=WHIRL_IDLE,
            ),
        ),
        doc="an updraft, drawn as a plume of particles: walked into, it lifts the player "
        "`height` above its empty and sets them gliding the way it faces. With an `owner` it "
        "is off (no plume, no lift) until its owner goes: a wisp statue freed, a gem worth 1 "
        f"collected, or a key taken (then it starts with the player within {WHIRL_KEY_RANGE:#x} "
        f"units). With `idle` 1 it is off until the player comes within {WHIRL_WAKE_RANGE:#x} "
        f"(and 0x400 up or down), starts {WHIRL_WAKE_DELAY:#x} frames later and stops again "
        f"{WHIRL_IDLE_DELAY:#x} frames after its last lift. One a formation of "
        "escorts names as its `leader` is off (no plume, no lift) until the formation breaks "
        "away",
    ),
    SINKING_BLOCK: Kind(
        "sinking block",
        anims=2,  # SINKBLK_IDLE, SINKBLK_SINK (plays out, then it is gone)
        state=SINKBLK_STATE,
        fields=dict(
            kill_group=KILL_NEVER_RESPAWN, render_list=0x20, cull_radius=32, update_dist=16
        ),  # fmt: skip
        model="actors/sinking_block",
        hosts=_indices(26),
        ref=Ref("frees", 0, FORMATION_ESCORT, "a sinking block's escort: the escort it cages"),
        doc="a cage standing on the floor; any hit frees the escort it `frees` (which flies "
        "off along its path) and it sinks into the floor (its last animation plays out), then "
        "is gone",
    ),
    FORMATION_ESCORT: Kind(
        "formation escort",
        anims=1,
        # always back on a reload, as the originals' (ACTOR_KILL_GROUP_ALWAYS_RESPAWN), and
        # no drop kind: caged, it waits until one is set (a reload's), then joins at once
        fields=dict(
            kill_group=0x7E, drop_kind=0, render_list=0x20, cull_radius=32, update_dist=16
        ),  # fmt: skip
        path=escort_state,
        model="actors/escort",
        hosts=_indices(26),
        ref=Ref("leader", ESCORT_LEADER, WHIRLWIND, "a formation escort's whirlwind"),
        refs=(
            Ref(
                "partner",
                ESCORT_PARTNER,
                FORMATION_ESCORT,
                "a formation escort's lead: a wing names the escort leading its formation",
                optional=True,
            ),
        ),
        slot=ESCORT_SLOT,
        doc="hovers where it stands, caged, until the sinking block that `frees` it is struck; "
        f"then it flies its `path` ({ESCORT_LEG_FRAMES} updates from point to point), and from "
        f"its last point rings its `leader` whirlwind ({ESCORT_RING} units out, "
        f"{ESCORT_HOVER} above its empty), in its formation's place. A formation is a lead "
        "(no `partner`) and two wings naming it as their `partner`, all three with one "
        "`leader`, which stays off until the formation breaks: once both wings hold their "
        f"places and the player comes within {ESCORT_BREAK_RANGE} units of the whirlwind, the "
        "three spiral up and away, bursting into streaks, and the whirlwind starts. The three "
        "are an activation `group` of their own: all move while the player is near any of them",
    ),
    COMPANION_FOOD: Kind(
        "companion food",
        anims=1,
        state=bytes(0x18),  # PickupState
        fields=_chest(tint_mode=1),  # TINT_WHITE
        model="actors/companion_food",
        hosts=frozenset(_ALL),
        doc="a pickup lying here; every 20 collected make a 1-up",
    ),
    EGG_THIEF: Kind(
        "egg thief",
        anims=5,  # THIEF_ANIM_IDLE, RUN, (2), CAUGHT, TAUNT
        state=_thief(THIEF_STAND),
        fields=dict(_chest(drop_kind=DRAGON_EGG), cull_radius=32),
        path=thief_state,
        path_needed=False,
        model="actors/egg_thief",
        hosts=_THIEF_HOSTS,
        doc="carries a dragon egg (at its model's first vertex): stands taunting or, with a "
        "`path` (a ring), runs round it away from the player; a hit frees the egg, which "
        "flies to the player and counts",
    ),
    **{
        type_: Kind(
            name,
            anims=len(anims),
            fields=dict(render_list=0x20, ground_code=GROUND_VALID),
            model="actors/critter",
            model_anims=anims,
            spawns=spawns,
            hosts=hosts,
            placed=wanderer(size),
            doc=f"wanders round its spot and shies from the player{what}; any hit knocks it "
            "away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up)",
        )
        for type_, name, size, anims, hosts, spawns, what in (
            (
                WANDERING_CRITTER,
                "wandering critter A",
                0x40,  # CritterKnockState
                ("Walk", "Knocked"),
                _indices(24, 25, 26, 27, 28),
                {},
                "",
            ),
            (
                WANDERING_CRITTER_B,
                "wandering critter B",
                0x40,  # CritterKnockState
                ("Walk", "Knocked"),
                _indices(6, 7),
                {},
                "",
            ),
            (
                ROAMING_CRITTER,
                "roaming critter",
                0x30,  # RoamingCritterState
                # ROAMCRIT_WANDER 0, (1..4), KNOCKED 5, DYING 6, ANIM_DEAD 7
                ("Walk", "", "", "", "", "Knocked", "Knocked", "Knocked"),
                _indices(8),
                {},
                "",
            ),
            (
                WANDERING_CRITTER_C,
                "wandering critter",
                0x30,
                ("Walk", "Knocked", "Rest"),
                _indices(30, 31, 32),
                {},
                ", resting now and then",
            ),
            (
                HOPPING_CRITTER,
                "hopping critter",
                0x2C,
                ("Walk", "Rest", "Knocked"),
                _indices(2),
                {},
                ", pausing now and then",
            ),
            (
                GRAZING_CRITTER,
                "grazing critter",
                0x30,
                ("Walk", "Rest", "Knocked"),
                _indices(3),
                {SWAYING_DEBRIS: CHIP},
                ", grazing now and then; bursts into fluff",
            ),
        )  # fmt: skip
    },
    REARING_CRITTER: Kind(
        "rearing critter",
        anims=11,  # REAR_* poses, REAR_ANIM_FIDGET 1, REAR_ANIM_REARED_FIDGET 10
        state=bytes(0x14),  # RearState
        fields=dict(render_list=0x20, ground_code=GROUND_VALID),
        model="actors/ram",
        hosts=_indices(1),
        doc="rears up and shoves the player back; flame or charge knocks it away, and it "
        "drops `drop_kind` (255: companion food, a butterfly or a 1-up)",
    ),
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
    PATH_PATROLLER: Kind(
        "path patroller",
        anims=4,  # PATROLLER_ANIM_IDLE, _RUN, (2, unused), _KNOCKED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=path_patroller_state,
        model="actors/path_patroller",
        hosts=_indices(0, 1),
        doc="waits until the player comes within 0x1400 units (level with it), then flees "
        "round its `path` (a ring) to the neighbouring node leading away from them, and waits "
        "there; the others of its `group` (numbered from 0) waiting at the same node flee with "
        "it. Any hit knocks it away (its last animation plays out) and it drops `drop_kind`",
    ),
    SWOOPER: Kind(
        "swooper",
        anims=5,  # (0, hover), SWOOP_ANIM_LAUNCH, _FLY, (3, unused), _KNOCKED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        placed=swooper_state,
        model="actors/swooper",
        spawns={BOUNCE_DEBRIS: "actors/feather", BOUNCE_DEBRIS + 1: "actors/feather"},
        hosts=_indices(7, 8),
        shared=SWOOP_ALERT,
        params=(
            Param("range", SWOOP_RANGE, 2, "a swooper's: how near the player must be, in 1024s"),
            Param(
                "dive",
                SWOOP_KIND,
                -1,
                "a swooper's dive: -1 weave either way, 0 / 1 weave one way, 2 straight",
                values=SWOOP_KINDS,
            ),
        ),
        doc="hovers where it is placed, turned its way; once the player, within `range` "
        "(in 1024 units) but 0x7D1 away and 0xBB8 up or down, faces it while it faces them and "
        "sees them for 0x28 frames, it dives at them (weaving as `dive` says), hurting them "
        "within 0x578 units, and flies home on a hit, a miss or a wall. One swooper of a scene "
        "dives at a time. Any hit knocks it away in a burst of feathers (types 288, 289) and "
        "it drops `drop_kind`",
    ),
    SINGING_PATH_WALKER: Kind(
        "singing path walker",
        # SINGER_IDLE, _TURN, _REST, _WALK, _WATCH, (5), SINGER_ANIM_THROWN, SINGER_LANDED,
        # _STRUCK, _SING, _SING_END, (11), _SETTLE: a pose per mode
        anims=13,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=singer_state,
        model="actors/singer",
        hosts=_indices(24, 28),
        drive=Drive(
            "drives", "a singing path walker's world animation", offset=SINGER_CHUNK, back=True
        ),
        role_drives={
            SINGER_PAIRED: Drive(
                "drives",
                "the world animation two paired singers share",
                offset=SINGER_CHUNK,
                back=True,
                midway=True,
            ),
            SINGER_TWO_GATE: Drive(
                "drives",
                "the two world animations (`;` between them) two-gate singers start",
                offset=SINGER_CHUNK,
                back=True,
                tags=SINGER_GATES,
            ),
        },
        check=singer_check,
        ref=Ref(
            "partner",
            SINGER_PARTNER,
            SINGING_PATH_WALKER,
            "a paired singer's (role 2): the other, which names it back",
            optional=True,
            mutual=True,
        ),
        params=(
            Param(
                "role",
                SINGER_ROLE,
                0,
                "a singing path walker's: 0 sings alone, 2 with its `partner`, 4 opens the first "
                "of two gates still shut",
                values=(0, SINGER_PAIRED, SINGER_TWO_GATE),
            ),
            Param("sing", SINGER_PERIOD, 1, "a singing path walker's: frames it sings when hit"),
        ),
        doc="turns to watch a player within 0x2000 units; within 0x1000 it walks round its "
        "`path` (a ring, a leg every 16 frames), and once they are out of reach it rests at "
        "the next point, facing them. Any hit makes it sing, unhurt: once its struck "
        "animation plays out it plays the animation it `drives` to its end, sings `sing` "
        f"frames and {SINGER_SING_END:#x} more, then plays it back and settles, taking hits "
        "again. Two of a pair (`role` 2) share the animation: one singing plays it to its middle "
        "key, the other joining in within the song to its last, and it plays back as the first "
        "song ends, ending both. A two-gate singer (4) plays the first of its two animations, "
        f"or, that one moved, the second. Both of these sing {SINGER_LONG_SING:#x} frames",
    ),
    CHARGING_RAM: Kind(
        "charging ram",
        # CRAM_GRAZE, _BUTT, _WATCH, _BUTT_WATCH, _KNOCKED, _CHARGE (and walking home), _REAR
        anims=7,
        state=_charging_ram_state(),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/charging_ram",
        hosts=_indices(28),
        home=CRAM_HOME,
        params=(
            Param(
                "awake",
                CRAM_AWAKE,
                0,
                "a charging ram's: 1 to start awake, rearing and charging at a player facing it",
                high=1,
            ),
        ),
        doc=f"grazes, turning to face the player, and butts a player within {CRAM_BUTT_RANGE:#x} "
        "units, shoving them away (its model's `[hurt]` sphere knocks them back); then it rests "
        f"a while. Awake (`awake` 1) it watches instead and, once a player within "
        f"{CRAM_REAR_RANGE:#x} faces it with it in the camera's view, rears and charges, "
        "butting them once it catches up; it walks home once they look away a while or it is "
        f"{CRAM_LEASH:#x} from home. A flame or supercharge knocks it away, dropping "
        "`drop_kind`; a charge only bounces off",
    ),
    CHARGING_YAK: Kind(
        "charging yak",
        # YAK_GRAZE, (1), _ROUSE, _WATCH, _BUTT, _SETTLE, _KNOCKED, _BUTT_HOLD, the grazing pair
        anims=10,
        state=bytes(YAK_STATE),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/yak",
        hosts=_indices(9),
        doc=f"grazes where it stands, turning to the player; one within {YAK_ROUSE_RANGE:#x} "
        f"units (and 0x5DC up or down) rouses it, and it watches them, butting one within "
        f"{YAK_BUTT_RANGE:#x}: its model's `[hurt]` sphere pins and hurts them, and a pinned "
        f"player holds it a moment. It settles back to grazing once they are {YAK_CALM_RANGE:#x} "
        "away. A flame or supercharge knocks it away, dropping `drop_kind`",
    ),
    TOUGH_RAM: Kind(
        "tough ram",
        # TRAM_GRAZE, _ROUSE, _WATCH, _BUTT, _SETTLE, _STAGGER, _KNOCKED, _BUTT_HOLD, the
        # grazing pair
        anims=10,
        state=bytes(TRAM_STATE),
        fields=_glowing(0xA0),
        model="actors/tough_ram",
        hosts=_indices(9),
        home=TRAM_DROP,
        doc="grazes, rouses, watches and butts as a charging yak does (butting within "
        f"{TRAM_BUTT_RANGE:#x}), but a charge or supercharge staggers it back along the "
        f"player's heading; the {TRAM_HITS}th knocks it away, dropping `drop_kind`, and so "
        "does a stagger over a drop deeper than 0x800 (its drop then appears where it stood). "
        "Flame does nothing",
    ),
    BIG_CHARGING_RAM: Kind(
        "big charging ram",
        anims=5,  # CRAM_GRAZE, _BUTT, _WATCH, _BUTT_WATCH, _KNOCKED
        state=_charging_ram_state(),
        fields=_glowing(0x90),
        model="actors/big_ram",
        hosts=_indices(28),
        home=CRAM_HOME,
        doc="grazes, turning to face the player, and butts a player within "
        f"{CRAM_BIG_BUTT_RANGE:#x} units, shoving them away (its model's `[hurt]` sphere "
        "knocks them back); then it rests a while. A charge or supercharge knocks it away, "
        "dropping `drop_kind`; flame only bounces off",
    ),
    CHARGING_GUARD: Kind(
        "charging guard",
        anims=5,  # (0, idle), CHARGER_CHARGE, _KNOCKED, _RAM, _TURN_BACK
        fields=dict(render_list=0x20, cull_radius=32, update_dist=96, ground_code=GROUND_VALID),
        path=charging_guard_state,
        path_needed=False,
        state=charging_guard_state([])[0],
        model="actors/charging_guard",
        hosts=_indices(18, 20),
        shared=CHARGER_LOCK,
        home=CHARGER_HOME,
        ref=Ref(
            "leader",
            CHARGER_TARGET,
            BOG_GUNNER,
            "a charging guard's: the bog gunner it walks after",
            optional=True,
            named=(CHARGER_STANCE, CHARGER_FOLLOW),
        ),
        check=charging_guard_check,
        params=(
            Param(
                "stance",
                CHARGER_STANCE,
                0,
                "a charging guard's: 0 stands, 1 patrols its path, 2 holds",
                values=CHARGER_STANCES,
            ),
            Param("range", CHARGER_RANGE, 1, "a charging guard's: its sight range, in 1024s"),
            Param(
                "tramples",
                CHARGER_FILTER,
                0,
                "a charging guard's: besides lurkers, the actor type it tramples charging "
                "(0: it tramples nothing, lurkers included)",
            ),
            Param(
                "speed",
                CHARGER_SPEED,
                0,
                f"a charging guard's: its charge's speed (0: {CHARGER_CHARGE_SPEED:#x})",
            ),
            Param(
                "lurk",
                CHARGER_LURK,
                0,
                f"a charging guard's: 1 is gone at once (dropping its `drop_kind`, unless "
                f"0xFF) with the player within {CHARGER_LURK_RANGE:#x} units as it starts",
                values=(0, 1),
            ),
        ),
        doc="until it charges, keeps its `stance`: stands facing the player (0), walks "
        "between random points of its `path` (1) or holds still (2); with a `leader` it walks "
        "after it, and patrols once it has charged. Standing, following or patrolling, "
        "it charges a player on the ground within `range` (in 1024 units; a patroller's or "
        "follower's from its path's first point) and 0x320 up or down; holding, once the player "
        "comes within 0x5DC of its path's second or third point, circling its first. Lined up "
        "within 0xED8 it rams, knocking the player back and hurting them, turns about and walks "
        "home, resting a while; it gives up when blocked, when the player turns away or 0x4000 "
        "from home. One charging guard of a scene charges at a time; with `tramples` set, its "
        f"charge strikes lurkers and actors of that type within {CHARGER_TRAMPLE:#x} ahead as "
        "a supercharge would. Only flame hurts it: it is knocked away and drops `drop_kind`",
    ),
    SHOOTER: Kind(
        "shooter",
        # SHOOTER_ANIM_IDLE, (_FIRE), _LOWER, (_KNOCKED), _WALK, (5), _AIM, _SHIELD, _DOZE,
        # _BLINK_1, _BLINK_2, (_WAKE), _BLINK_3: a mode entered by ENTER_POSE plays its number
        anims=13,
        fields=_glowing(0xA0),
        path=shooter_state,
        path_needed=False,
        state=shooter_state([])[0],
        model="actors/shooter",
        spawns={
            SHOOTER_SHOT: "actors/split_shot",
            REBOUND_DEBRIS: "actors/chip",
            REBOUND_DEBRIS + 1: "actors/pebble",
        },
        hosts=_indices(7),
        home=SHOOTER_HOME,
        check=shooter_check,
        params=(
            Param(
                "guard",
                SHOOTER_ROLE,
                0,
                "a shooter's role: 0 dozes until the player comes near, 1 stands guard behind "
                "its shield",
                values=SHOOTER_ROLES,
            ),
            Param(
                "range",
                SHOOTER_RANGE,
                0,
                "a shooter's: how near (in 1024 units) the player wakes it; then it walks its "
                "`path` toward them",
            ),
        ),
        doc="a dozer (`guard` 0) dozes, blinking now and then, until the player comes within "
        f"{SHOOTER_WAKE_RANGE:#x} units (and 0x3E8 up or down) or its `range`; it wakes, turns "
        "to them and, with a `range`, walks its `path` toward them until they are within "
        f"{SHOOTER_ADVANCE_STOP:#x}. Then, as a guard (`guard` 1) does from the start, it "
        "turns to the player behind its raised shield, lowers it, aims and, the player in "
        f"sight within {SHOOTER_WAKE_RANGE:#x} ({SHOOTER_GUARD_FIRE:#x} a guard), fires a shot "
        "(type 197) from its attach point 0 at them, which knocks them back and hurts them, "
        "and raises its shield again. A guard ducks behind it while the player is "
        f"{SHOOTER_GUARD_FIRE:#x}..+0x1C00 away. Its shield turns flame (and any blow but a "
        "charge) aside; otherwise any hit knocks it away, dropping `drop_kind`",
    ),
    LUNGER: Kind(
        "lunger",
        # per hit taken (LUNGE_SET apart): idle, walk home, leap, (3), knocked, (5, its
        # unreached burst), (6); then the second set's, and LUNGER_RECOIL (13)
        anims=14,
        state=_lunger_state(),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/lunger",
        hosts=_indices(4),
        shared=LUNGE_FLAG,
        home=LUNGE_HOME,
        params=(
            Param(
                "hits",
                LUNGE_HITS,
                0,
                "a lunger's: the flames it takes (each a recoil, then a leap) before the "
                "one that knocks it away",
                values=(0, 1),
            ),
            Param(
                "guard",
                LUNGE_GUARD,
                0,
                "a lunger's guard kind: 0 walks home after a flame's leap; 1..3 make where "
                "the flame found it (and its facing then) its new home, raising the word the "
                "scene's lungers share till it is back there; 4 or more ignore all flames but "
                "the knocking one (the originals' are all 0)",
                high=0x7FFFFFFF,
            ),
        ),
        doc="waits where it stands, facing its way; once the player comes within "
        f"{LUNGER_AIM_RANGE:#x} units it turns to where they stood and leaps there, homing "
        "on them late in its fall: its model's `[hurt]` sphere crushes and pins them, and "
        "it holds them pinned and burning a moment once landed. Then it walks home, nudging "
        f"the player off, turns its way and waits {LUNGER_WAIT:#x} frames. A flame or "
        "supercharge makes it recoil and leap at once (its second set of animations from "
        "then on), `hits` times; the next knocks it away, dropping `drop_kind`. A charge "
        "does nothing. With no ground below it, it bursts, dropping `drop_kind` where it "
        "stands",
    ),
    CHASING_PATH_GUARD: Kind(
        "chasing path guard",
        # CPGUARD_PATROL, _RETURN, _CHASE, _ATTACK (plays out), _KNOCKED (plays out)
        anims=5,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=chasing_guard_state,
        path_needed=False,
        state=chasing_guard_state([])[0],
        model="actors/chasing_guard",
        hosts=_indices(26),
        home=CPGUARD_HOME,
        doc="walks its `path` round and round from its first point or, without one, stands "
        "where it is placed, turning to face the player. Once a player on screen, in its line "
        f"of sight and within {CPGUARD_SIGHT:#x} units (and {CPGUARD_SIGHT:#x} up or down) is "
        "in front of it, it chases them, lunging once it faces them; it gives up after "
        f"{CPGUARD_CHASE_FRAMES:#x} frames or out of sight, and walks back to its path (the "
        "nearest point) or where it stood. Any hit knocks it away (it bursts once its last "
        "animation plays out or it lands) and it drops `drop_kind`",
    ),
    PATH_GUARD: Kind(
        "path guard",
        anims=3,  # PATHGUARD_WALK, PATHGUARD_THROW, PATHGUARD_KNOCKED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=path_guard_state,
        model="actors/path_guard",
        spawns={SPLIT_SHOT: "actors/split_shot"},
        hosts=_indices(12, 15, 16),
        ref=Ref(
            "partner",
            PATHGUARD_PARTNER,
            PATH_GUARD,
            "a path guard's ring partner",
            optional=True,
            mutual=True,
            named=(PATHGUARD_FLAGS, PATHGUARD_RING),
        ),
        params=(
            Param(
                "turn",
                PATHGUARD_ANGLE,
                -PATHGUARD_TURN,
                "a path guard's: which way a ring pair circles, 32 or -32 (the other way)",
                values=(PATHGUARD_TURN, -PATHGUARD_TURN),
            ),
            Param(
                "delay",
                PATHGUARD_TIMER,
                0,
                "a path guard's: frames it holds its first throw once the player is near "
                "(the originals' 0 or 20)",
            ),
        ),
        doc="walks to its `path`'s first point and stands there; with a `partner` (each of "
        "the pair naming the other) the two circle that point instead, on opposite sides. With "
        "the player within 0x1000 units (and 0x800 up or down) it throws three split shots "
        "(type 38, on its throw's frames 0, 2 and 6), each splitting in four on reaching the "
        "player and hurting them, then holds at its path's last point, throwing while they "
        "stay near; `delay` holds its first throw that many frames, and a ring pair circles "
        "the other way with `turn` -32. Any hit knocks it away (its last animation plays "
        "out) and it drops `drop_kind`",
    ),
    PATH_WALKER: Kind(
        "path walker",
        anims=3,  # PATHWALK_WAIT, PATHWALK_PACE, PATHWALK_DYING
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=path_walker_state,
        model="actors/path_walker",
        hosts=_indices(12, 13, 14, 15),
        params=(
            Param(
                "loop",
                0x10,
                0,
                "a path walker's: 1 to walk its path as a ring, wrapping at its ends "
                "(else it turns back there)",
                high=1,
            ),
        ),
        doc="waits until the player comes within 0x1800 units (level with it), then paces "
        "its `path`, at each node heading for the neighbour leading away from the player, "
        "and waits again once they are out of range. Any hit kills it (its last animation "
        "plays out) and it drops `drop_kind`",
    ),
    BOMB_LOBBER: Kind(
        "bomb lobber",
        anims=3,  # BLOBBER_WATCH, BLOBBER_LOB, BLOBBER_KNOCKED
        state=struct.pack("<4i", 0, 0, 0, LOBBER_RELOAD),  # BombLobberState: its first lob at once
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/bomb_lobber",
        spawns={LOBBED_BOMB: "actors/lobbed_bomb"},
        hosts=_indices(25, 26),
        params=(Param("reload", 0x0C, 1, "a bomb lobber's: frames between its lobs"),),
        doc="turns to face the player; while on screen with the player within 0x2800 units "
        "(and 0xA00 up or down) it lobs a bomb (type 55, from its model's first attach point, "
        "on its lob's frame 6) at where they stand, once every `reload` frames; a bomb "
        "reaching the player hurts them. A flame knocks it away, dropping `drop_kind`; a "
        "charge only bounces off",
    ),
    SHEPHERD: Kind(
        "shepherd",
        anims=17,  # SHEPHERD_IDLE, _ANIM_RUN, ..., _KNOCKED 3, _SWING 4, ..., _ANIM_LOITER 6
        fields=dict(
            render_list=0x20,
            cull_radius=32,
            update_dist=16,
            tint_mode=2,
            drop_kind=GEM_5,
            ground_code=GROUND_VALID,
        ),  # fmt: skip
        model="actors/shepherd",
        hosts=_indices(12, 13),
        path=shepherd_state,
        path_needed=False,
        state=shepherd_state([])[0],
        home=0x04,
        shared=SHEPHERD_DONE,
        shared_by_group=True,
        check=shepherd_check,
        spawns={SHEPHERD_THROW: "actors/crook"},
        ref=Ref(
            "partner",
            SHEPHERD_PARTNER,
            (SHEPHERD, GUARD_CAPTAIN),
            "a shepherd's: whom it sends after the player (post 4), rides (5: a guard captain "
            "at post 2), walks with (6: a shepherd naming it back) or covers (10)",
            optional=True,
        ),
        refs=(
            Ref(
                "friend",
                SHEPHERD_PARTNER2,
                (SHEPHERD, GUARD_CAPTAIN),
                "a covering shepherd's (post 10): the second it covers",
                optional=True,
            ),
        ),
        params=(
            Param(
                "range",
                SHEPHERD_RANGE,
                1,
                "a leaping shepherd's (post 5): how near (in 1024 units) a player standing above "
                "its path's first point sends it leaping",
            ),
            Param(
                "post",
                SHEPHERD_POST,
                0,
                "a shepherd's post: 0 guard, 1 run its path, 2 loiter, 3 guard level, 4 throw and "
                "signal, 5 leap on its partner, 6 patrol with its partner, 7 patrol, 9 watch, 10 "
                "cover its two partners",
                values=SHEPHERD_POSTS,
            ),
        ),
        doc="keeps its `post`, facing the player: a guard (0) swings its crook at a player "
        "within 0x898 units and just above its feet, a level guard (3) at one within 0x4B0 "
        "and 0x320 up or down; a loiterer (2) stands facing its way and chases a player "
        "coming within 0x1C00 while they face it, and a watcher (9) chases one landing within "
        "0x2000; either swings once close and walks home once the player turns away or leads "
        "it 0x1800 from home. With a `path`: one (1) runs it with its whole `group` once the "
        "player comes within 0x3800, then guards; a patroller (7) walks it round and chases a "
        "player within 0x1C00; two of a pair (6) walk theirs, stopping to face each other "
        "where they meet, and part to flank a player within 0x1000. Throwing crooks (type "
        "315): a thrower (4) sends its `partner` after a player within 0x3000, then watches; "
        "one covering (10) two partners swings at a player within 0x1800, and once either is "
        "knocked away watches (9); a leaper (5) leaps on its `partner`, a guard captain at "
        "post 2, and rides it after the player until it is knocked away, then comes itself. "
        "Flame only makes it glow; a charge knocks it away, dropping `drop_kind` (a gem)",
    ),
    ROAMING_RAM: Kind(
        "roaming ram",
        anims=5,  # RAM_GRAZE, RAM_WANDER, RAM_QUIET_KNOCKED, RAM_KNOCKED, RAM_TRAPPED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=ram_state,
        model="actors/roaming_ram",
        hosts=_indices(18, 19, 20, 22),
        params=(
            Param(
                "slot",
                RAM_SLOT,
                0,
                "a roaming ram's: the trigger slot (a war drum's) that traps it inside its `trap`",
                high=DRUM_SLOTS - 1,
            ),
        ),
        ref=Ref(
            "partner",
            RAM_PARTNER,
            BOG_GUNNER,
            "a roaming ram's: the lookout bog gunner it runs to",
            optional=True,
            named=(RAM_KIND, RAM_PATH_KIND),
        ),
        refs=(
            Ref(
                "shot_by",
                RAM_TARGET,
                BOLT_GUARD,
                "a roaming ram's: the bolt guard that shoots it",
                optional=True,
            ),
        ),
        chain=("shot_by", RAM_PARTNER),
        trap=(RAM_BOX, RAM_SLOT),
        doc="grazes at a waypoint of its `path`; with the player within 0x1388 units it "
        "picks the waypoint whose bearing is farthest from theirs and trots there. Any hit "
        "knocks it away, dropping `drop_kind`. With a `slot` and a `trap` (a mesh: its "
        "bounds across), while a war drum sets the slot and it is inside the trap it "
        "struggles there, and once the slot clears it is knocked away, dropping `drop_kind`. "
        "With a `partner` (a lookout bog gunner) it runs its `path` once, as the player comes "
        "within 0x1800, and at its end rouses the partner. One `shot_by` a bolt guard is its "
        "mark, and its bolts knock it away (dropping nothing)",
    ),
    ROAMING_RAM_QUIET: Kind(
        "quiet roaming ram",
        anims=5,  # RAM_GRAZE, RAM_WANDER, RAM_QUIET_KNOCKED (its own), (3, 4)
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=ram_state,
        model="actors/roaming_ram",
        hosts=_indices(21),
        doc="grazes at a waypoint of its `path`; with the player within 0x1388 units it "
        "picks the waypoint whose bearing is farthest from theirs and trots there. Any hit "
        "knocks it tumbling away and it bursts, dropping `drop_kind`",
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
        fields=_tinted(drop_kind=GEM_25),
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
        fields=_tinted(drop_kind=GEM_5),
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
        hosts=_STATUE_HOSTS,
        rescue=True,
        ref=Ref(
            "checkpoint",
            STATUE_PARTNER,
            CHECKPOINTS,
            "a wisp statue's: the checkpoint it stands on, held until the wisp is freed",
            optional=True,
        ),
        doc="touched, frees its wisp: a cutscene (below), and the rescue count goes up; the "
        "player comes back there after a lost life. With a `checkpoint` (one it stands on) "
        "that checkpoint takes no touch until then, flashes through the rescue and is where "
        "the player comes back, facing its way",
    ),
    SEED_POD: Kind(
        "seed pod",
        anims=2,  # SEEDPOD_CLOSED, SEEDPOD_OPEN
        state=bytes(0x14),  # SeedPodState
        # as the originals' (always updating until it first opens), on the main list
        fields=_tinted(cull_radius=32, update_dist=255, drop_kind=GEM_5),
        model="actors/seed_pod",
        spawns={
            SEED_POD_SHARD: "actors/petal",
            SEED_POD_SHARD + 1: "actors/petal",
            SEED_POD_SHARD + 2: CHIP,
        },
        hosts=_POD_HOSTS,
        doc="a closed bud, glinting now and then; any hit opens it (a burst of sparkles) "
        f"and its prize (`drop_kind`) floats {POD_HOVER:#x} units above it, bobbing, while "
        "it shakes. A player reaching the prize (within "
        f"{POD_RANGE:#x} units across and about its height: jump onto the pod) takes it, "
        "and the pod bursts into petals (types 67..69); so does a supercharge, at once, "
        f"or one striking the open pod, which drops the prize. Untaken for {POD_OPEN_TICKS:#x} "
        "frames, the prize goes and the pod closes, to be struck again",
    ),
    SPIN_CHEST: Kind(
        "spin chest",
        anims=1,
        state=bytes(0x14),  # SpinChestState
        fields=_tinted(cull_radius=32, update_dist=255, drop_kind=GEM_10),  # as the originals'
        model="actors/spin_chest",
        spawns={SPIN_CHEST_LID: "actors/spin_lid", **SPARKLE_SHARDS},
        hosts=_SPIN_HOSTS,
        doc="a drum its lid (type 392) sits on, turning slowly. Each flame spins the lid "
        f"faster (by {SPIN_FLAME:#x}, at most every {SPIN_COOLDOWN:#x} frames; it slows by 1 "
        "a frame), with a rising whir; spun past "
        f"{SPIN_BURST:#x} (about three flames in a row), or supercharged, the chest bursts "
        "into shards (types 309..311), dropping `drop_kind`, and the lid flies off at the "
        "hittable actor best lined up ahead of the player "
        f"({LID_MIN_RANGE:#x}..{LID_MAX_RANGE:#x} units from it), else straight away from "
        "them, and bursts on what it hits, striking every actor within "
        f"{LID_BLAST:#x} as a flame and a charge",
    ),
    SAVE_HOST: Kind(
        "save host",
        anims=1,
        state=bytes(SAVE_STATE),
        # as the originals': hidden until it pops in, its height kept off the ground
        fields=dict(
            kill_group=KILL_NEVER_RESPAWN,
            render_list=0x20,
            cull_radius=0,
            update_dist=16,
            drop_kind=0xFF,
            ground_code=GROUND_VALID,
        ),  # fmt: skip
        model="actors/save_host",
        hosts=_SAVE_HOSTS,
        ref=Ref("armer", SAVE_ARMER, WISP_STATUE, "a save host's wisp statue: freed, it arms"),
        refs=(
            Ref("anchor", SAVE_ANCHOR, CHECKPOINTS, "a save host's checkpoint: where it prompts"),
        ),
        doc="hidden until its `armer` (a wisp statue) is freed, with the player once "
        f"{SAVE_REARM:#x} units from its `anchor` (a checkpoint, usually the statue's); "
        f"then, with the player within {SAVE_APPEAR:#x} (and 0x800 up or down), it pops in "
        "where it was placed (spinning and shrinking in), and hovers there, bobbing, "
        "gliding now and then to a point near the anchor on the player's side. A player "
        f"standing still within {SAVE_PROMPT:#x} of the anchor (and 0x200 up or down) once "
        "it has settled opens the save menu (save the game, replay the rescue, continue), "
        f"and it pops out; it pops out too once they are {SAVE_LEASH:#x} away. Place it "
        "above its anchor (the originals' stand 0x400 over it)",
    ),
    RESPAWNER: Kind(
        "respawner",
        anims=0,
        drawn=False,
        state=struct.pack("<3i", 0, 0, RESPAWN_TICKS),
        # as the originals' (always updating); no model to animate or cull by
        fields=dict(
            kill_group=0x7F, render_list=0x20, update_dist=255, frame_rate=0, cull_radius=0
        ),  # fmt: skip
        hosts=_RESPAWN_HOSTS,
        params=(
            Param(
                "respawns",
                RESPAWN_TYPE,
                1,
                "a respawner's: the type of actor it brings back home (one whose state starts "
                "with its home: a path patroller, path walker, roaming ram or wandering critter)",
            ),
            Param("period", RESPAWN_PERIOD, 1, "a respawner's: frames between its rounds"),
        ),
        check=respawner_check,
        doc="unseen, riding on the player: every `period` frames (default "
        f"{RESPAWN_TICKS:#x}) it brings each gone actor of type `respawns` (knocked away, "
        f"its drop dropped) whose home is over {RESPAWN_RANGE:#x} units from the player back "
        "to life at its home: a path patroller's or path walker's first path point, a "
        "roaming ram's first waypoint, a wandering critter's spot",
    ),
    CIRCLING_BIRD: Kind(
        "circling bird",
        anims=5,  # CBIRD_PERCH, _CIRCLE, _TAKE_OFF, _LAND, _KNOCKED: each mode its animation
        state=bytes(BIRD_STATE),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, drop_kind=BUTTERFLY),
        model="actors/circling_bird",
        hosts=_indices(9),
        home=0,
        doc=f"perches where it stands; with the player within {BIRD_RANGE:#x} units it takes "
        f"off and circles them for {BIRD_TICKS:#x} frames (0x400..0x5FF out, level with them, "
        "calling), then flies home, lands and rests as long. Harmless: its sphere stops "
        "nothing. Any hit knocks it out of the air (its last animation plays out), dropping "
        "`drop_kind` (a butterfly, as the originals')",
    ),
    BOLT_GUARD: Kind(
        "bolt guard",
        # BGUARD_WATCH, _ROUSE, _FIRE, (3), BGUARD_ANIM_RUN, BGUARD_WIND_UP, BGUARD_ANIM_KNOCKED
        anims=7,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=bolt_guard_state,
        path_needed=False,
        state=bolt_guard_state([])[0],
        armed=(BGUARD_BOX, BGUARD_CUE),
        check=bolt_guard_check,
        named_by=("shot_by", bolt_guard_aims),
        model="actors/bolt_guard",
        spawns={AIMED_BOLT: "actors/bolt", GROUND_BOUNCE_SHARD: CHIP},
        hosts=_indices(19),
        params=(
            Param(
                "range",
                BGUARD_RANGE,
                1,
                "a bolt guard's: how near (in 1024 units) the player sets it running its `path`, "
                "or shooting its rams",
            ),
        ),
        doc="turns to face the player; with them within "
        f"{BGUARD_FIRE_RANGE:#x} units (and {BGUARD_FIRE_DZ:#x} up or down) it winds up and "
        "fires a pair of bolts (type 494) from its attach points 0 and 1 every 8 frames for "
        f"0x28, each flying {BOLT_RANGE:#x} straight ahead and hurting the player it meets, "
        f"then waits {BGUARD_RELOAD:#x}. With a `path`, once the player comes within `range` "
        "(in 1024 units; 0xBB8 up or down), or enters its `trigger` mesh's bounds (across), "
        "it first runs the path, stopping at its end or "
        f"with them within {BGUARD_RUN_STOP:#x}, and with it every other in its `group`. Naming "
        "it their `shot_by`, roaming rams are its marks: the player within `range`, it shoots "
        "them in turn, unless they come within 0x1400. Only a charge or supercharge hurts it: it "
        "shatters (shards, type 93), tumbles away and bursts, dropping `drop_kind`; flame "
        "only makes it glow",
    ),
    SPINNER: Kind(
        "spinner",
        anims=11,  # the REAR_* poses, REAR_ANIM_FIDGET 1, REAR_ANIM_REARED_FIDGET 10
        state=bytes(0x14),  # SpinnerState
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/spinner",
        hosts=_indices(4),
        doc="idles, fidgeting, turned to the player; with them within 0x2000 units it rears "
        "up and, with them within 0xBB8 (and 0x4B0 up or down), shoves them: its model's "
        "`[hurt]` sphere knocks them back, and it gloats; it drops back down once they are "
        "0x2400 away. Any hit spins it away and it bursts, dropping `drop_kind`",
    ),
    SENTRY: Kind(
        "sentry",
        anims=5,  # SENTRY_WATCH, _CIRCLE (and walking home), _KNOCKED, _LUNGE, _RECOVER
        state=bytes(SENTRY_STATE),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/sentry",
        hosts=_indices(1),
        home=0,
        shared=SENTRY_ALERT,
        doc="watches the player from its post; once they come within "
        f"{SENTRY_ENGAGE:#x} units (and 0x5DC up or down) it circles in on their flank and, "
        f"within {SENTRY_LUNGE:#x} and lined up, lunges, knocking them back (a health) within "
        f"{SENTRY_HIT:#x} unless they are charging, and swings the camera round to it; then "
        "it skids to a stop and walks home. It gives up when the player turns away or it "
        f"strays {SENTRY_LEASH:#x} from home. One sentry of a scene engages at a time. Any "
        "hit knocks it spinning away and it bursts, dropping `drop_kind`",
    ),
    TETHERED_GUARD: Kind(
        "tethered guard",
        # TGUARD_IDLE, _RISE, _GUARD, _STRIKE, _LOWER, _KNOCKED, _STRIKE_HOLD, _BOUND, _LOOK,
        # _SIGNAL
        anims=10,
        # TetherState: no keeper (link -1), no owner, no command
        state=struct.pack("<7i", 0, 0, 0, -1, 0, 0, 0),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/tethered_guard",
        hosts=_indices(15),
        ref=Ref(
            "owner",
            TGUARD_OWNER,
            None,
            "a tethered guard's: the actor (any) it stands bound to, frozen, until it goes",
            optional=True,
            named=(TGUARD_CMD, 1),
        ),
        doc="crouches, turned to the player; with them within "
        f"{TGUARD_RISE:#x} units (and 0x5DC up or down) it rises and guards, looking about "
        f"now and then, and at one within {TGUARD_SLAM:#x} slams down at them (its model's "
        "`[hurt]` sphere crushing and pinning them, holding a moment after a pin); it lowers "
        f"once they are {TGUARD_LOWER:#x} off. With an `owner` it stands frozen (unhurt) "
        "until that actor goes, then stirs. A flame or supercharge knocks it away and it "
        "bursts, dropping `drop_kind`",
    ),
    SOLDIER: _SOLDIER,
    SOLDIER_B: _SOLDIER,
    FIREBALL_CANNON: Kind(
        "fireball cannon",
        anims=4,  # FBCANNON_ANIM_REST, _TURN_NEG, _TURN_POS, _FIRE
        state=FBCANNON,
        fields=dict(render_list=0x20, cull_radius=56, update_dist=16, ground_code=GROUND_VALID),
        model="actors/fireball_cannon",
        spawns={
            FIREBALL: "actors/fireball",
            REBOUND_DEBRIS: CHIP,
            REBOUND_DEBRIS + 1: "actors/pebble",
        },  # fmt: skip
        hosts=_indices(6),
        ref=Ref(
            "link",
            FBCANNON_LINK,
            (SOLDIER, SOLDIER_B),
            "a fireball cannon's: its crew (a soldier naming it its `link`)",
            mutual=True,
        ),
        refs=(
            Ref(
                "rival",
                FBCANNON_RIVAL,
                FIREBALL_CANNON,
                "a fireball cannon's: the cannon its duelist fires at (which names it back)",
                optional=True,
                mutual=True,
            ),
        ),
        doc="its crew (`link`, a soldier) fires it, turning it on the player; once the crew is "
        "down, flamed from behind it smokes 0x3C frames and lobs a fireball (type 237) ahead, "
        "at the best target in a narrow cone within 0x6800 units (anything a hit reaches, "
        "or a reward burst); a fireball bursts on what it strikes, blasting all within 0x800 as "
        "a supercharge would, and hurts a player it meets. With the player at its side it holds "
        "the camera on itself",
    ),
    REWARD_BURST: Kind(
        "reward burst",
        anims=0,
        state=struct.pack("<2i", 1, 0),  # bursts once struck
        # as the originals'; no model to animate or cull by
        fields=dict(
            kill_group=126,
            render_list=0x20,
            update_dist=255,
            drop_kind=16,
            frame_rate=0,
            cull_radius=0,
        ),
        drawn=False,
        spawns=_SPARKS,
        hosts=_indices(6),
        drive=Drive("drives", "a reward burst's world animation", tag=0, unless=("burst", 0)),
        params=(
            Param(
                "burst",
                0,
                0,
                "a reward burst's: 0: struck, it just goes (its followers drop their prizes), "
                "driving nothing",
                high=1,
            ),
        ),
        doc="unseen: a fireball cannon's mark. Struck by the fireball a cannon lobs at it, it "
        "bursts into sparks (types 454..456), counts as killed (its followers drop their "
        "prizes) and plays the animation it `drives` through, once",
    ),
    GUARD_CAPTAIN: Kind(
        "guard captain",
        # CAPTAIN_ANIM_STAND, (1), _GUARD, CAPTAIN_KNOCKED, (4, 5), _FIGHT_DRAW, _WALK,
        # _SHEATHE, _ROUSE, _BASH, _START, _DRAW
        anims=13,
        fields=dict(render_list=0x20, cull_radius=56, update_dist=16, ground_code=GROUND_VALID),
        path=guard_captain_state,
        path_needed=False,
        state=guard_captain_state([])[0],
        home=0,
        check=guard_captain_check,
        model="actors/guard_captain",
        hosts=_indices(13),
        ref=Ref(
            "partner",
            GCAPTAIN_PARTNER,
            (SHEPHERD, VILLAGER),
            "a guard captain's (post 0, 4): the shepherd it keeps by; (5): the villager "
            "(`role` 2) that wakes it, naming it back",
            optional=True,
        ),
        params=(
            Param(
                "post",
                GCAPTAIN_POST,
                0,
                "a guard captain's: 0 stands by its `partner` (a shepherd), 1 is a lookout, "
                "2 stalks from its ledge once a shepherd leaps on it, 3 fights, 4 patrols once its "
                "`partner` falls, 5 waits for its `partner` (a villager) to wake it, then is as 2",
                values=GCAPTAIN_POSTS,
            ),
            Param(
                "range",
                GCAPTAIN_RANGE,
                1,
                "a lookout guard captain's: how near (in 1024 units) the player rouses its group",
            ),
        ),
        doc="keeps its `post`. A fighter (3) stands guard and, with the player within "
        f"{GCAPTAIN_NOTICE:#x} units, draws its sword and spars, striking at one within "
        f"{GCAPTAIN_STRIKE:#x} (0x384 up or down; the blow pins them within 0xED8), resting "
        "now and then, and sheathes it once they are 0x1C00 off. A lookout (1) rouses its "
        "whole `group` with the player within `range`: each draws and advances along its "
        "`path`, fighting at its end or with the player within 0xC00. A sentry (0) holds its "
        "heading by its `partner` (a shepherd) until the player comes within 0x1400 or the "
        "shepherd falls, then fights; a patroller (4) walks between random points of its "
        "`path`'s first four once its shepherd is knocked, fighting a player within 0x1800. "
        "One on a ledge (2), a leaping shepherd up on its back, stalks a player within 0x2800 "
        "standing above its `path`'s first point, which is then its home; one waiting (5) does "
        "once its villager starts to talk. "
        "Advancing, it shoulder-bashes a player within 0x7D0, flinging them, then walks home. "
        "A flame or supercharge knocks it away and it bursts, dropping `drop_kind`",
    ),
    VILLAGER: Kind(
        "villager",
        # VILLAGER_IDLE, (1, 2), _KNOCKED, _ANIM_CHATTER, (5, 6), _ANIM_COWER, _ANIM_RUN,
        # _ANIM_REACT
        anims=10,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=villager_state,
        path_needed=False,
        state=VILLAGER_BASE,
        check=villager_check,
        model="actors/villager",
        hosts=_indices(12, 13),
        drive=Drive(
            "drives",
            "a villager's world animation",
            offset=VIL_ANIM,
            back=True,
            zero="calls",
            zero_hosts=_indices(13),
        ),
        ref=Ref(
            "partner",
            VIL_LINK,
            (VILLAGER, GUARD_CAPTAIN),
            "a villager's (role 2): the villager it talks in turn with, or the guard captain "
            "(post 5) it wakes (which names it back)",
            optional=True,
            mutual=True,
        ),
        refs=(
            Ref(
                "friend",
                VIL_FRIEND,
                None,
                "a villager's: the actor (any) it sparkles at, and faces (role 1); one "
                "with a `captor`: a floor marker (type 328), brought over it as it is freed",
                optional=True,
            ),
            Ref(
                "captor",
                VIL_LINK,
                SORCERER,
                "a villager's: the sorcerer holding it (which names it its `captive`)",
                optional=True,
                mutual=True,
                back="captive",
                named=(VIL_ROLE, VIL_CAPTIVE),
            ),
        ),
        params=(
            Param(
                "role",
                VIL_ROLE,
                0,
                "a villager's: 0 chats with the player, 1 faces its `friend` and talks by "
                "turns, 2 talks in turn with its `partner`",
                values=VIL_ROLES,
            ),
            Param("talk", VIL_TALK, 0, "a villager's: how near (in 1024 units) it chats"),
            Param("flee", VIL_FLEE, 0, "a villager's: how near (in 1024 units) it runs off"),
            Param(
                "view",
                VIL_CAM,
                0,
                "a villager's: how near (in 1024 units) a player facing it while it talks "
                "pulls the camera in",
            ),
        ),
        doc="talks by playing the animation it `drives` to its last key (its first two keys "
        "are silence) and back. A chatter (`role` 0) turns to the player and talks while they "
        "are within `talk` (in 1024 units; 0xC00 more unless they charge), stopping 0x800 past "
        "it. A facer (1) faces its `friend` and, with the player farther than `flee`, talks "
        "and falls silent by turns (0x1E and 0x28 frames); one of a pair (2) waits sparkling "
        "at its `friend` until the player comes within 0x3400 or its `partner` goes, then "
        "talks, cueing its partner 0x46 frames on. A player within `flee` of a facer (its "
        "whole `group`), or near one of a pair whose partner is down, sends it cowering and "
        "running between random points of its `path` until they are 0x1388 past `flee`, "
        "pausing to catch its breath now and then. A player facing one that talks within "
        "`view` pulls the camera in. One with a `captor` turns to it, starts at its casts and "
        "talks now and then, until it is freed: then it chats (role 0). Any hit knocks it away "
        "and, once its animation is "
        "back, it bursts, dropping `drop_kind`",
    ),
    POST_GRABBER: Kind(
        "post grabber",
        anims=6,  # PGRAB_WAIT, _GRAB, _CHASE, _STAND_DOWN, _EMERGE, _KNOCKED
        state=PGRAB,
        home=0,
        shared=PGRAB_SLOT,
        shared_by_group=True,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/post_grabber",
        spawns={GRABBER_LOOKOUT: "actors/grabber_lookout"},
        hosts=_indices(25),
        ref=Ref(
            "link",
            PGRAB_LINK,
            LANTERN,
            "a post grabber's: the lantern it keeps by (without one it is a lookout)",
            optional=True,
        ),
        doc="keeps by its lantern (`link`): while the lantern is dark, a grabber watching the "
        f"player from its post; one on the ground in front of it within {PGRAB_NOTICE:#x} "
        "units (not charging) it rushes and, within "
        f"{PGRAB_GRAB:#x}, seizes, holding them up before it, and throws them back out, "
        "knocking them back (a health), then walks back to its post. Only one of its `group` "
        "engages at a time. Once the lantern is lit it stands down as a lookout (type 51, "
        "drawn with `actors/grabber_lookout`), which snaps at a player in front of it within "
        f"{LOOKOUT_NOTICE:#x} and any hit knocks away; once the lantern goes dark again it "
        "emerges a grabber, shoving the player clear. A flame or supercharge knocks a grabber "
        "away (not while it holds the player). Either bursts, dropping `drop_kind`",
    ),
    ALARM_SENTRY: Kind(
        "alarm sentry",
        anims=4,  # ASENTRY_WATCH, _FIRE, _ROUSE, _SETTLE
        state=struct.pack("<5i", 0, 0, 0, -1, 0),  # AlarmSentryState: no lantern yet
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/alarm_sentry",
        spawns={ROUSED_SENTRY: "actors/roused_sentry", FLYING_EMBER: "actors/flying_ember"},
        hosts=_indices(25),
        ref=Ref(
            "link",
            ASENTRY_LINK,
            LANTERN,
            "an alarm sentry's: the lantern it keeps by (without one it is roused for good)",
            optional=True,
        ),
        doc="keeps by its lantern (`link`), turned to the player; one in front of it within "
        f"{ASENTRY_RANGE:#x} units (0x800 up or down) draws its fire, a flying ember (type "
        "155) skimming at them (a health) now and then. While the lantern is dark nothing "
        "hurts it; once it is lit the sentry rouses (type 54, drawn with "
        "`actors/roused_sentry`), firing as before, and a charge or supercharge knocks it "
        "spinning away to burst where it lands, dropping `drop_kind`. Once the lantern goes "
        "dark again it settles back",
    ),
    **{
        t: Kind(
            "boulder thrower",
            # BTHROW_IDLE, _ROUSE, _WATCH, _KNOCKED, _THROW, _PATROL, _ANIM_LEAP, _ANIM_HURTLE
            anims=8,
            fields=dict(
                render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID
            ),  # fmt: skip
            path=boulder_thrower_state,
            path_needed=False,
            state=boulder_thrower_state([])[0],
            home=BTHROW_HOME,
            check=boulder_thrower_check,
            armed=(BTHROW_BOX, None),
            hops=(BTHROW_BOX, BTHROW_FLAGS),
            drive=_THROWER_DRIVE,
            shared=BTHROW_RELEASE,
            shared_by_group=True,
            model="actors/boulder_thrower",
            spawns={ROLLING_BOULDER: "actors/rolling_boulder"},
            hosts=_indices(_THROWER_HOST[t]),
            params=(
                *_THROWER_PARAMS,
                _rider(BTHROW_READY),
            ),
            ref=_catcher(BTHROW_COMMAND),
            refs=(
                _NEXT_UP,
                Ref(
                    "circles",
                    BTHROW_PARTNER,
                    (GATEKEEPER, GATEKEEPER_B),
                    "a boulder thrower's: the gatekeeper it circles, and that sends it at the "
                    "player",
                    optional=True,
                    named=(BTHROW_COMMAND, PAIRED),
                ),
            ),
            doc="idles until roused (`wake` 1: watching from the start), by its `group` "
            "(once one with `alert` 1 is roused) or a gatekeeper's. Watching, it turns to "
            "the player and, with them in sight within `reach` (0x1F4 up or down), picks up "
            "a boulder (type 57) and hurls it, rolling along the ground at them; it bursts on "
            "the player (knocking them back), a wall or after 0x78 frames; it rests 0x78 "
            "frames (type 102: 0x50) between throws. Advancing (`advance` 1), or once the "
            "player enters its `trigger` mesh's bounds, it walks its `path` to its end, "
            "throwing at a player within 0x1400. Any hit knocks it away (type 102: not a "
            "flame alone), dropping its boulder, and it bursts, dropping `drop_kind`. With a "
            "`catcher` it does none of that: once `ready` (in `group` 1, once the automaton's "
            "second round starts) it walks its `path` from the first point ahead of it (facing one "
            "within 90 degrees, or it never finds its way) round to its first, turns to him, "
            "leaps into his hands and is flung at the player, knocking them back; it breaks "
            "power pods in its way. One that `circles` a gatekeeper waits by it; the player "
            "near, it walks round it to the side they are on, and at the gatekeeper's swing "
            "hurtles at them. With `hops` (two meshes) it stands at the first or second point "
            "of its `path`, whichever mesh's bounds the player is in. As one with `alert` 1 is "
            "roused, the animation it `drives` (if any) plays to its end",
        )
        for t in (BOULDER_THROWER, BOULDER_THROWER_B)
    },
    **{
        t: Kind(
            "gatekeeper",
            # GATEKEEPER_IDLE, _ROUSE, _WATCH, _STALK, _SWIPE, _KNOCKED, _ANIM_WALK, _LEAP,
            # _HURTLE
            anims=9,
            fields=dict(
                render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID
            ),  # fmt: skip
            path=gatekeeper_state,
            path_needed=False,
            state=gatekeeper_state([])[0],
            check=gatekeeper_check,
            hops=(GKEEP_BOX, GKEEP_MODE),
            named_by=("circles", gatekeeper_calls),
            drive=_THROWER_DRIVE if t == GATEKEEPER else None,
            ref=_catcher(GKEEP_COMMAND),
            refs=(_NEXT_UP,),
            shared=GKEEP_RELEASE,
            shared_by_group=True,
            model="actors/gatekeeper",
            hosts=_indices(_THROWER_HOST[t]),
            params=(
                *(_THROWER_PARAMS[:2] if t == GATEKEEPER else _THROWER_PARAMS[:1]),
                _rider(BTHROW_READY),
                Param(
                    "reach",
                    GKEEP_RANGE,
                    0x400,
                    "a gatekeeper's that throwers circle: how near (world units) it sends them",
                    encode=lambda units: units >> 10,
                ),
                Param(
                    "sends_toward",
                    GKEEP_FACING,
                    0,
                    "a gatekeeper's that throwers circle: it sends them only at a player this way "
                    "from it (degrees counterclockwise from the scene's +X, about 40 either side)",
                    high=359,
                    encode=lambda degrees: round(degrees * 256 / 360) & 0xFF,
                ),
            ),
            doc="idles until roused (`wake` 1: at once), by its `group`: roused it rises "
            "and, with `alert` 1, rouses its whole `group` too (type 170 does neither). Then it "
            f"watches the player and, within {GKEEP_STALK:#x} units, stalks them, swiping at "
            f"one within {GKEEP_SWIPE:#x} (and 0xC8..0x577 above its feet) on frames 6..9 of "
            "its swipe, knocking them back, then resting 0x78 frames; past 0x2400 it watches "
            "again. A flame or supercharge knocks it away and it bursts, dropping `drop_kind`. "
            "While a boulder thrower or two `circles` it, it only watches: with the player "
            "facing it within `reach`, it swings, sending each at them in turn. A `catcher`, "
            "`hops` and what it `drives` are as a boulder thrower's",
        )
        for t in (GATEKEEPER, GATEKEEPER_B)
    },
    **{
        t: Kind(
            name,
            # LGUARD_IDLE, _PACE, _LUNGE, _KNOCKED as the big kind (0..3), then the small (4..7)
            anims=8,
            fields=dict(
                render_list=0x20, cull_radius=64, update_dist=28, ground_code=GROUND_VALID
            ),  # fmt: skip
            path=lunging_guard_state(big),
            path_needed=False,
            state=lunging_guard_state(big)([])[0],
            check=lunging_guard_check,
            model=model,
            hosts=_indices(24),
            params=(
                Param(
                    "big",
                    LGUARD_KIND,
                    0,
                    "a lunging guard's: 1 the big kind, 0 the small",
                    values=(0, 1),
                ),  # fmt: skip
                Param(
                    "advance",
                    LGUARD_FLAGS,
                    0,
                    "a lunging guard's: 1 paces its `path` once the player comes within "
                    "`range` (world units)",
                    values=(0, 1),
                    flag=LGUARD_F_PACE,
                ),
                Param(
                    "range",
                    LGUARD_PACE_RANGE,
                    1,
                    "a pacing lunging guard's: how near (world units) the player sets it pacing",
                ),  # fmt: skip
                Param(
                    "reach",
                    LGUARD_CUE,
                    0,
                    "a lunging guard's: how near (world units) the "
                    "player cues its `partner` (a comet cannon)",
                ),  # fmt: skip
            ),
            ref=Ref(
                "partner",
                LGUARD_PARTNER,
                COMET_CANNON,
                "a lunging guard's: the comet cannon it cues (with a `reach`)",
                optional=True,
            ),
            doc="faces the player; the big kind (`big` 1) lunges at one within 0x1F40 units "
            f"(0x190 up or down), striking {strike} once close, then rests; the small kind "
            f"lunges at one within {small:#x}, butting them back. Pacing (`advance` 1), "
            "once the player comes within `range` it walks its `path` to its end (stopping "
            "with them within 0xC00). With a `reach`, once the player comes within it its "
            "`partner` (a comet cannon) lobs a comet at it, and the comet's blast turns it "
            "the other kind (a small one bursts and swells big, a big one dwindles and bursts "
            f"small). {hits}, it spins away and bursts, dropping `drop_kind`",
        )
        for t, name, big, model, strike, small, hits in (
            (
                LUNGING_GUARD,
                "lunging guard",
                False,
                "actors/lunging_guard",
                "(its model's `[hurt]` sphere crushing them)",
                0x5DC,
                "Any hit knocks it away (a big one shrugs off a charge)",
            ),
            (
                BIG_LUNGING_GUARD,
                "big lunging guard",
                True,
                "actors/big_lunging_guard",
                "(its model's `[hurt]` sphere)",
                0x4B0,
                "A charge or supercharge (a big one shrugs off a charge) knocks it away",
            ),
        )  # fmt: skip
    },
    COMET_CANNON: Kind(
        "comet cannon",
        anims=4,  # CCANNON_WATCH, (1, 2), CCANNON_FIRE (back to WATCH from frame 0xE)
        state=CCANNON,
        fields=dict(render_list=0x20, cull_radius=56, update_dist=16, ground_code=GROUND_VALID),
        model="actors/fireball_cannon",
        spawns={COMET: "actors/comet", COMET_SPARK: "actors/pellet"},
        hosts=_indices(24),
        ref=Ref(
            "link",
            CCANNON_LINK,
            None,
            "a comet cannon's: the actor (any; the originals' a lunging guard) whose fall frees "
            "it to the player",
        ),
        doc="lobs a comet (type 104, drawn as a fading trail, dropping sparks, type 77) at a "
        "lunging guard that cues it, blasting it. Once its `link` is gone, flamed from behind "
        "it lobs a comet ahead, at the best target in a narrow cone within 0xAFFF units "
        "(anything a hit reaches); a comet blasts all it passes within 0x258. With the player "
        "at its side it holds the camera on itself",
    ),
    FLEEING_WALKER: Kind(
        "fleeing walker",
        anims=4,  # FLEEWALK_WALK, _STAND, _KNOCKED, _FLEE
        fields=_glowing(0xA0),
        routes=fleeing_walker_state,
        path=lambda nodes: fleeing_walker_state([nodes]),
        model="actors/fleeing_walker",
        hosts=_indices(14),
        params=(
            Param(
                "range",
                FWALK_RANGE,
                1,
                "a fleeing walker's: how near (world units) a "
                "player on the ground sends it fleeing",
            ),  # fmt: skip
            Param(
                "phase",
                FWALK_MODE,
                0,
                "a fleeing walker's: the furthest of its paths A, B, "
                "C (1..3) the player has reached as it starts (0: none)",
                high=3,
            ),  # fmt: skip
        ),
        doc="paces its `path`'s first route back and forth, pausing 0x3C frames at each end; a "
        "player on the ground within `range` (and 0x140 of its height) sends it scurrying at "
        "them, steering off walls, bumping one within 0x540 (a health), until they are off; it "
        "stands still 0x78 frames after hurting them. Its later routes are paths A, B and C "
        "(`;` between them): the player coming within 0xC00 of path A's end sends it walking "
        "back there; of a later path's end (once `phase` has passed it), back to the start of "
        "the path before. Only a supercharge knocks it away, sliding along the player's "
        "heading, and it bursts, dropping `drop_kind`",
    ),
    PORTAL_NAME: Kind(
        "portal name",
        anims=0,
        drawn=False,
        state=bytes(4),  # the level index whose name it spells (g_apLevelNameStrings)
        # as the originals' (none has a model)
        fields=dict(render_list=0x20, update_dist=16, frame_rate=0, cull_radius=0),
        hosts=_indices(0, 6, 12, 18, 24, 30),
        params=(
            Param(
                "names",
                0,
                10,
                "a portal name's: the level id whose name it spells",
                values=tuple(sorted(_ALL)),
                encode=game.level_index,
            ),
        ),
        doc="unseen: once the camera comes within 11 m it spells out the name of the level it "
        "`names` in floating letters (the resident letter models) on an arc round it, facing "
        "the way it faces, and spells it again whenever the camera crosses from its front "
        "(within 56 of its facing, 8-bit) to its back (past 71) or back; place one by a "
        "portal",
    ),
    ALARM_POST_GUARD: Kind(
        "alarm post guard",
        # APGUARD_ANIM_STAND, _STEP, _HIT, _SHOVE, _FIDGET, _HAND_OFF, _HIDDEN, then the
        # partner's STAND .. SHOVE (7..10)
        anims=11,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=40, ground_code=GROUND_VALID),
        routes=alarm_post_guard_state,
        model="actors/alarm_post_guard",
        hosts=_indices(4),
        ref=Ref(
            "partner",
            APGUARD_PARTNER,
            ALARM_POST_GUARD,
            "an alarm post guard's: the alarm post guard it hands off to at its second post "
            "(placed with `cull_radius` 0 and `update_dist` 0, so it waits unseen)",
            optional=True,
        ),
        doc="falls back post by post: its `path` holds its walk path, then (`;`) its three "
        "posts. At each it keeps between its post and the player, sidestepping round it, while "
        "activation group 0, 1 or 2 (by its stage) has an actor standing; once that group is "
        "cleared it watches and shoves a player within 0xBB8 back every 0xB4 frames. A flame "
        "or supercharge strikes it: at its first post it resumes world animation 0 and walks "
        "on to its second; at its second it resumes animation 1 and hands off to its "
        "`partner`, which takes its place as it vanishes, and walks on to the third; struck "
        "there, it resumes animation 2 and bursts, dropping `drop_kind`",
    ),
    **{
        t: Kind(
            "path runner",
            anims=5,  # RUNNER_RUN, (1), _KNOCKED, its prod, RUNNER_ANIM_STAND
            fields=dict(
                render_list=0x20, cull_radius=48, update_dist=255, ground_code=GROUND_VALID
            ),  # fmt: skip
            routes=path_runner_state,
            gaits=True,
            armed=(PRUNNER_BOX, PRUNNER_MODE),
            model="actors/path_runner",
            hosts=_indices(21),
            params=(
                Param(
                    "range",
                    PRUNNER_RANGE,
                    1,
                    "a path runner's: how near (world units) a player facing it, at its goal, "
                    "sends it home",
                ),  # fmt: skip
            ),
            ref=Ref(
                "partner",
                PRUNNER_TARGET,
                (BOULDER_THROWER, BOULDER_THROWER_B),
                "a path runner's: the boulder thrower it prods awake as it runs by (within "
                "0x9C4), then that one's `partner`",
                optional=True,
            ),
            doc="its `path` holds its run, then (`;`) its way home. It runs the first at once "
            "or, with a `trigger`, once the player enters that mesh's bounds (watching them "
            "until then), at 0xB4 a frame, dropping off ledges. Past the run's end it goes "
            "home: at its last node it circles away from the player 0xC80 out, edges back "
            "once they have kept off 0x78 frames, and stands facing them until they come "
            "within 0x12C0 or charge. Struck there it is knocked away and bursts, dropping "
            "`drop_kind`; running, nothing hurts it. A run of 29 nodes or more (11 with a "
            "`trigger`) has a goal: the player near as it reaches the 28th (10th), it stands "
            "at the run's end instead, going home once they come within `range` facing it",
        )
        for t in (PATH_RUNNER, PATH_RUNNER + 1)
    },
    CHUNK_OPERATOR: Kind(
        "chunk operator",
        anims=5,  # CHUNKOP_WAIT, _RUN, _START, _KNOCKED, _FLINCH
        fields=dict(render_list=0x20, cull_radius=32, update_dist=32, ground_code=GROUND_VALID),
        path=chunk_operator_state,
        model="actors/chunk_operator",
        hosts=_indices(14),
        drive=Drive(
            "drives",
            "a chunk operator's world animation",
            offset=CHUNKOP_ANIM,
            back=True,
            far_step=CHUNKOP_FAR_STEP,
        ),
        ref=Ref(
            "target",
            CHUNKOP_SPARK,
            None,
            "a chunk operator's: the actor (any) its sparks stream to",
        ),
        params=(
            Param(
                "rides",
                CHUNKOP_RIDES,
                0,
                "a chunk operator's: 1 rides the moving floor under it (which it `drives`)",
                values=(0, 1),
            ),
        ),
        doc="works the animation it `drives`, streaming sparks to its `target`: with the player "
        "within 0x2000 units of its `path`'s last point it plays it to its last key, with them "
        "past 0x3000 back to its first; knocked away (a flame, charge or supercharge) it plays "
        "it back once more and bursts, dropping `drop_kind`. One that `rides` the floor it "
        "drives keeps it going to and fro until it is knocked away. A nudge (a bolt caster's "
        "or waypoint runner's) makes it flinch and keep it going too",
    ),
    RUNNER_SPAWNER: Kind(
        "runner spawner",
        anims=5,  # RSPAWNER_IDLE, _FIDGET, _FLINCH, _RELEASE, _KNOCKED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=runner_spawner_state,
        model="actors/runner_spawner",
        spawns={WAYPOINT_RUNNER: "actors/waypoint_runner"},
        hosts=_indices(14),
        ref=Ref(
            "target",
            RSPAWNER_TARGET,
            None,
            "a runner spawner's: the actor (any) its runners pop on, nudging it",
            optional=True,
        ),
        doc="every 0xB4 frames, with none out, sends a waypoint runner (type 304) down its "
        "`path`: it pops at the path's end, on its `target` (nudging it) or on a player within "
        "0x280, hurting them. Any hit knocks the spawner away and it bursts, dropping "
        "`drop_kind`",
    ),
    CARRIER: Kind(
        "carrier",
        anims=3,  # its flight, then an escort's beside the player, left and right
        fields=dict(render_list=0x20, cull_radius=32, update_dist=127),
        routes=carrier_state,
        path_needed=False,
        state=carrier_state([])[0],
        home=CARRIER_HOME,
        check=carrier_check,
        model="actors/carrier",
        hosts=_indices(14),
        params=(
            Param(
                "escorts",
                CARRIER_MODE,
                0,
                "a carrier's: 1 (left) or 2 (right) escorts its `leader`, taking no `path`; "
                "0 leads",
                values=(0, 1, 2),
            ),
        ),
        ref=Ref(
            "leader",
            CARRIER_LEAD,
            CARRIER,
            "an escorting carrier's: the carrier it escorts",
            optional=True,
        ),
        doc="hovers near a player within 0x3000 units of where it stands or of its paths. Once "
        f"they fall below height {CARRIER_PICKUP_Z:#x} (1.41 m under the scene's zero, unless "
        "it sets `indigo_origin`) it grabs them, carries them home and on along its `path`'s "
        "first route, drops them at its end and flies home. Its later routes (up to three, `;` "
        "between them) lead home from elsewhere: it takes the one passing nearest the player. "
        "An escort trails its `leader`, flying beside the player while it carries them",
    ),
    EXIT_GATED_PROP: Kind(
        "exit-gated prop",
        anims=0,
        drawn=False,
        state=bytes(0xC),  # AnimState: chunkAnim, started, idx
        fields=dict(render_list=0x20, update_dist=255, frame_rate=0, cull_radius=0),
        hosts=_indices(0),
        drive=Drive(
            "drives",
            "an exit-gated prop's world animation",
            offset=0,
            back=True,
            far_step=EXITPROP_FAR_STEP,
        ),
        ref=Ref(
            "awaits",
            8,
            None,
            "an exit-gated prop's: the actor (any: a gem, an enemy) that must be gone first",
        ),
        doc="unseen: once the player has left level 11, 12, 13 or 14 by its exit and the actor "
        "it `awaits` is gone (collected, killed), it plays the animation it `drives` to its "
        "last key while they are within 0x4000 units, and back once they are past 0x4800; "
        "again as they return. With level 14 visited it starts at its last key",
    ),
    AMBIENT_SOUND: Kind(
        "ambient sound",
        anims=0,
        drawn=False,
        path=ambient_sound_state,
        path_needed=False,
        state=ambient_sound_state([])[0],
        check=ambient_sound_check,
        fields=dict(render_list=0x20, update_dist=255, frame_rate=0, cull_radius=0),
        hosts=_indices(0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 24, 30, 31, 34),
        params=(
            Param(
                "sound",
                AMBIENT_MODE,
                0,
                "an ambient sound's: 0 a brook, 1 birds now and then, 2 a bird flying along its "
                "`path`, 3 frogs, 4 chimes, 7 a waterfall, 8 a portal's hum, 9 a whirlwind",
                values=AMBIENT_SOUNDS,
            ),
            Param(
                "range",
                AMBIENT_RANGE,
                1,
                "an ambient sound's: how far it carries, in 0x400 units",
                high=0xFF,
            ),
        ),
        doc="unseen: plays a background `sound` (`geom/ambience.py`), heard within `range`: the "
        "steady ones all the time, the calls every five to ten seconds",
    ),
    **{
        t: Kind(
            "static prop",
            anims=1,
            fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
            model=model,
            doc="stands there, playing its model's animation round and round",
        )
        for model, types in STATIC_PROPS.items()
        for t in types
    },
    VAULT_KEY: Kind(
        "vault key",
        anims=1,
        fields=dict(ot_bias=4, gate_chunk=0xFF, cull_radius=32, update_dist=16),
        state=vault_key_state(),
        model="actors/vortex_key",
        hosts=_indices(33, 34),
        armed=(VAULTKEY_BOX, None),
        drive=Drive("drives", "a vault key's world animation", offset=VAULTKEY_ANIM),
        ref=Ref(
            "held_by",
            VAULTKEY_HOLDER,
            (LANE_RUNNER, LOOT_CRITTER, LOOT_THIEF),
            "a vault key's: the lane runner, loot critter or loot thief to beat for it",
        ),
        refs=(
            Ref("lock", VAULTKEY_LOCK, VAULT_LOCK, "a vault key's: the lock (type 185) it opens"),
        ),
        check=vault_key_check,
        doc="hangs where it is (a runner whose `carries` names it takes it along) until the "
        "actor `held_by` names is beaten; then it spins, and the player takes it by coming within "
        "0x200 units "
        "(a loot thief's stays hidden, and is theirs once it is beaten). Once they stand in its "
        "`trigger` facing its `lock`, it flies into the "
        "lock (Cross skips that) and plays the animation it `drives` to its end",
    ),
    VAULT_LOCK: Kind(
        "vault lock",
        anims=1,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        state=bytes(4),
        model="actors/vault_lock",
        hosts=_indices(33, 34),
        doc="stands there: a vault key's `lock`, its keyhole towards +X",
    ),
    HUB_PATH_GATE: Kind(
        "hub path gate",
        anims=0,
        drawn=False,
        state=bytes(8),  # PathGateState: started; then the builder's path number (unread)
        fields=dict(render_list=0x20, update_dist=255, frame_rate=0, cull_radius=0),
        hosts=_indices(30),
        params=(
            Param(
                "opens",
                PATHGATE_PATH,
                0,
                "a hub path gate's: the path its animation is: 0 opens once level 62 is visited, "
                "or 61 exited with a wisp of the hub's freed; 1 once level 63 is visited or 62 "
                "exited; 2 once level 64 is visited, or 12000 treasure, 80 wisps and 12 eggs are "
                "found",
                high=2,
            ),
        ),
        drive=Drive(
            "drives",
            "a hub path gate's world animation",
            param="opens",
            far_step=PATHGATE_FAR_STEP,
        ),
        doc="unseen: plays the animation it `drives` to its end once the player has earned the "
        "path it `opens`, for good; one already open on a return to the hub plays it as they "
        "arrive",
    ),
    LOOT_THIEF: Kind(
        "loot thief",
        anims=2,  # LTHIEF_RUN, _KNOCKED
        fields=dict(render_list=0x3F, cull_radius=80, update_dist=16),
        routes=loot_thief_state,
        model="actors/loot_thief",
        spawns={SPARK_DEBRIS: CHIP, SPARK_DEBRIS + 1: CHIP, SPARK_DEBRIS + 2: CHIP},
        hosts=_indices(34),
        drive=Drive(
            "emerges",
            "a loot thief's: the object whose animation, once it has started, brings it out",
            offset=THIEF_ANIM,
            watch=True,
        ),
        doc="hidden until the animation of the object `emerges` names has started (a vault "
        "key's, say; one nobody drives has from the start). With a `path` of two routes it "
        "flies the first (the camera watching, the player held), then round the second for "
        f"good, rising towards z {THIEF_DODGE_Z:#x} while it heads for the player (so place the "
        "scene's `indigo_origin` some 6 m below that). With four (a ring, a cross path and two "
        "spurs, as `path` says) it hovers at the spurs' far end until the player comes within "
        "0x2000 units, flies in and laps the ring and cross path, each lap a little slower, "
        "and back out once they are 0x3800 off. Flame or supercharge (no plain charge) knocks "
        "it down and it bursts, dropping `drop_kind`",
    ),
    MASKED_HEALER: Kind(
        "masked healer",
        anims=20,  # SHEMP_ANIM_*
        fields=dict(
            render_list=0xA0,
            cull_radius=48,
            update_dist=64,
            tint_mode=1,
            ot_bias=2,
            gate_chunk=0xFF,
            sound_range=32,
            ground_code=GROUND_VALID,
        ),  # fmt: skip
        routes=masked_healer_state,
        model="actors/masked_healer",
        hosts=_indices(10),
        ref=Ref(
            "holders",
            HEALER_CHAIN,
            GEM_HOLDER,
            "The masked healer's: the first of the gem holders he sheds one a round",
            optional=True,
        ),
        drive=Drive(
            "drives", "the world animations the masked healer's rounds end with", tags=(0, 1, 2)
        ),
        doc="a boss of three rounds, each at a place of his `path`. In the first (the player "
        "within 0x2328 units) he keeps to their side of it, charges and strikes; in the second "
        "(within 0x1964) he slams his staff down on a player within 0x16A8; in the third he "
        "sweeps it round, to be jumped. His blows hurt the player. Flame or supercharge hurts him "
        "only from behind, or while his slam is raised: he sheds the next gem of his `holders`, "
        "plays the round's animation of those he `drives` (up to three objects, `;` between "
        "them), and runs on to the next place, the camera on him. The third such hit beats him: "
        "he bursts, dropping `drop_kind`",
    ),
    STORM_WIZARD: Kind(
        "storm wizard",
        anims=8,  # BLOWHARD_ANIM_*, _HIT, _DYING
        fields=dict(
            render_list=0x20,
            cull_radius=32,
            update_dist=64,
            ot_bias=4,
            gate_chunk=0xFF,
            ground_code=GROUND_VALID,
        ),  # fmt: skip
        routes=storm_wizard_state,
        model="actors/storm_wizard",
        spawns={STORM_PATCH: "actors/storm_patch", STORM_BOLT: "actors/storm_bolt"},
        hosts=_indices(16),
        armed=(STORM_WIZARD_BOX, None),
        ref=Ref(
            "holders",
            STORM_WIZARD_CHAIN,
            GEM_HOLDER,
            "The storm wizard's: the first of the two gem holders (one the other's `next`) he "
            "sheds one a round",
        ),
        drive=Drive(
            "drives",
            "the world animation the storm wizard's first round ends with",
            offset=STORM_WIZARD_ANIM,
            tags=(0,),
        ),
        doc="a boss of three rounds. The player is held for 0x78 frames as the level starts. He "
        "hovers 0x578 up, facing a player within 0x2800 units, and sinks to drop a storm patch "
        "(type 37), which creeps towards them and calls a bolt (39) down that hurts them. In "
        "rounds two and three he flies round a route, dropping one at each point. A flame or "
        "supercharge in his sight ends the round: he sheds the next gem of his `holders`, plays "
        "the animation he `drives` (the first round's end only) and flies on; the third beats "
        "him and he drops `drop_kind`. Inside his `trigger` he is heard from farther off",
    ),
    JESTER: Kind(
        "jester",
        anims=4,  # JACQUES_WATCH, (1), _THROW, _DEFEATED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ot_bias=4, gate_chunk=0xFF),
        routes=jester_state,
        most_routes=len(JESTER_LEGS),
        model="actors/jester",
        spawns={HURLED_ROCK: "actors/hurled_rock"},
        hosts=_indices(28),
        params=(
            Param(
                "freezes",
                JESTER_FREEZES,
                0,
                "The jester's: 1 holds the player while he hops",
                high=1,
            ),
        ),
        drive=Drive("drives", "the world animations the jester starts", tags=(7, 8, 9, 10)),
        doc="a boss of seven hops, each a route of his `path` to the next place. Watching, he "
        "throws rocks (type 47) at a player within 0x2800 units whose camera sees him; they hurt. "
        "A flame or supercharge sends him on; so does coming within 0x1000 of him, but at his "
        "third, fifth and last places, where only a hit does. Hit at the last, he bursts (with no "
        "drop). Of the animations he `drives` (up to four objects, `;` between them) the first two "
        "start with the level, the third as he is hit at his fifth place, the fourth as he "
        "leaves his sixth",
    ),
    AUTOMATON: Kind(
        "automaton",
        anims=14,  # METALHEAD_IDLE, _FLING, (2, 3), _ANIM_TURN .. _ANIM_LOB
        fields=dict(
            kill_group=0x7E,
            render_list=0x20,
            cull_radius=64,
            update_dist=38,
            ot_bias=4,
            gate_chunk=0xFF,
            ground_code=GROUND_VALID,
        ),  # fmt: skip
        path=automaton_state,
        check=automaton_check,
        model="actors/automaton",
        spawns={POWER_SHOT: "actors/power_shot", METAL_BOLT: "actors/metal_bolt"},
        hosts=_indices(22),
        drive=Drive(
            "drives", "the world animations the automaton's two rounds end with", tags=(4, 5)
        ),
        doc="a boss of two rounds, each lasting while its power pods (type 65: `group` 2, then 3) "
        "stand; no hit hurts him. The camera follows him while a player within 0x6400 units "
        "(0x578 up or down) is not charging. He turns to the player and, at random, flings a "
        "boulder thrower naming him its `catcher` at one 0x2000..0x6400 off, sprays power shots "
        "(type 82) ahead or lobs bolts (70) at where they stand; the shots hurt and knock his own "
        "pods out too. The first round over, his `group` 0 throwers are knocked away and he runs "
        "his `path` to its end, rousing `group` 1; the second beats him and he drops "
        "`drop_kind`. The animations he `drives` (up to two objects, `;` between them) play as "
        "each round ends",
    ),
    POWER_POD: Kind(
        "power pod",
        anims=3,  # PPOD_WAIT, _OPEN, _UP
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ot_bias=2),
        state=POD,
        shared=POD_COUNTER,
        shared_by_group=True,
        crowd=POD_COUNT,
        model="actors/power_pod",
        spawns={
            POWER_RING: "actors/power_ring",
            POWER_SHOT: "actors/power_shot",
            GROUND_BOUNCE_SHARD: CHIP,
        },
        hosts=_indices(22),
        ref=Ref("partner", POD_PARTNER, AUTOMATON, "a power pod's: the automaton it feeds"),
        params=(
            Param(
                "delay",
                POD_DELAY,
                0,
                "a power pod's: how many seconds it waits before it first opens",
            ),
            Param("period", POD_PERIOD, 1, "a power pod's: how many frames it stays open"),
        ),
        doc="feeds the automaton (its `partner`): it opens after `delay` seconds, four rings (type "
        "210) rising over it and, in his round (`group` 2 his first, 3 his second), shots (82) "
        "flying to him, for `period` frames, then stays shut a second for each pod of its group "
        "still standing. Shut or opening, a charge breaks it (shards, type 93); a thrower he "
        "flings, or his own shots, break it at any time. It drops nothing",
    ),
    WARLORD: Kind(
        "warlord",
        anims=9,  # GNASTY_WAIT, _ANIM_RUN, _THROW .. _LOOKOUT, (5, 6), _FLAMED, _DEFEATED
        fields=dict(render_list=0x20, cull_radius=80, update_dist=80, gate_chunk=0xFF),
        routes=warlord_state,
        gaits=True,
        home=WARLORD_HOME_AT,
        armed=(WARLORD_BOX, None),
        doorway=WARLORD_DOOR_BOX,
        named_by=("parent", warlord_prizes),
        model="actors/warlord",
        spawns={
            TRAIL_BOMB: "actors/trail_bomb",
            TRAIL_PUFF: "actors/trail_puff",
            SHOCK_RING: "actors/shock_ring",
        },
        stand_in=FOLLOW_FACER,
        hosts=_indices(33),
        ref=Ref(
            "awaits",
            WARLORD_KEY,
            VAULT_KEY,
            "The warlord's: the vault key whose taking sends him running",
        ),
        refs=(
            Ref(
                "gives",
                WARLORD_GIVES,
                FOLLOWER,
                "The warlord's: the follower whose prize drops as he is first flamed",
                optional=True,
                own=True,
            ),
        ),
        drive=Drive("drives", "the world animations the warlord starts", tags=(1, 0)),
        doc="the last boss. By his home he turns to the player and, once they have been in his "
        "`trigger` mesh's bounds and are 0x1800..0x6800 units off (and within 0x3000 of his home), "
        "throws volleys of four trail bombs (type 169), each bursting into a shockwave (143) that "
        "hurts. Once the player has the vault key he `awaits` and comes facing him within 0x1B58, "
        "he makes for the second point of his `path`'s first route, and once they near him runs "
        "it to its end, where he swipes at one within 0xE10. Flamed there he plays the first "
        "animation he `drives` and runs the second route, waits at its end till the player is in "
        "his `doorway` mesh's bounds, plays the second animation and runs the third route. At "
        "its end he throws and swipes; flamed there he is beaten, dropping `drop_kind` and the "
        "prizes of up to three followers whose `parent` he is, and the game goes on to its "
        "ending cutscene and the credits, then to level 60: a scenario's `ending` "
        "(`assets/endings/`) and `levels` put them on its disc, and without them the game hangs "
        "there",
    ),
    VAULT_TIMER: Kind(
        "vault timer",
        anims=0,
        drawn=False,
        state=struct.pack("<i", VAULT_TICKS),
        # hidden: its code runs on into the gem digits', which would move it
        fields=dict(render_list=0x20, update_dist=255, frame_rate=0, cull_radius=0),
        hosts=_indices(34),
        params=(
            Param(
                "delay",
                0,
                1,
                "a vault timer's: how many ticks into the lift the ending "
                "starts, the last 16 fading out",
            ),
        ),
        doc="the game's second ending: with all 14000 treasure found, once the player has ridden "
        "a lift (a whirlwind, 300) for its `delay`, wherever in the level, the game goes on to "
        "its cutscene and the credits, then to level 10, which the scenario's `ending` and "
        "`levels` put on the disc",
    ),
    HUMMING_BELL: Kind(
        "humming bell",
        anims=4,  # HBELL_INIT, _STRUCK, _HUM, (3)
        state=HBELL,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=255),
        model="actors/humming_bell",
        hosts=_indices(16),
        ref=Ref(
            "target", HBELL_TARGET, None, "a humming bell's: the actor (any) its sparks stream to"
        ),  # fmt: skip
        params=(
            Param(
                "slot",
                HBELL_ANIM,
                0,
                "a humming bell's: the id of the animation it drives (no other animation may "
                "have it)",
                values=HBELL_ANIMS,
            ),
            Param("period", HBELL_PERIOD, 0, "a humming bell's: frames between its hums"),
        ),
        drive=Drive("drives", "a humming bell's world animation", param="slot", back=True),
        doc="hums, streaming sparks to its `target`: every `period` frames it plays the "
        "animation it `drives` on to its next end (to its last key, then back to its first, "
        "and so on). A flame or supercharge strikes it: it rings out and bursts, dropping "
        "`drop_kind`, plays the animation back to its first key if it stands at its last, and "
        "is gone",
    ),
    LANE_RUNNER: Kind(
        "lane runner",
        anims=3,  # LANEPAT_WATCH, _RUN, _KNOCKED
        fields=dict(render_list=0x20, cull_radius=40, update_dist=48, ground_code=GROUND_VALID),
        path=lane_runner_state,
        model="actors/lane_runner",
        hosts=_indices(33),
        ref=Ref(
            "carries",
            LANERUN_CARRIES,
            None,
            "a lane runner's: the actor (any) it carries at its attach point 0",
            optional=True,
        ),
        doc=f"watches the player; once they come within {LANERUN_NOTICE:#x} units (and "
        "0x578 up or down) it bolts for its `path`'s last point and on round the path, fast "
        "at first and slowing as it goes, turning back when the player heads it off, until "
        "it arrives at an end, where it watches again (each run starts a little slower). "
        "It carries the actor `carries` names. Any hit knocks it away and it "
        "bursts, dropping `drop_kind`",
    ),
    FENCE_CAPTAIN: Kind(
        "fence captain",
        anims=5,  # FCAPTAIN_WATCH, _SUMMON, (2), _VOLLEY, _KNOCKED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=50, ground_code=GROUND_VALID),
        path=fence_captain_state,
        check=fence_captain_check,
        armed=(FCAPTAIN_RESET, None),
        leads=FCAPTAIN_CREW,
        model="actors/fence_captain",
        spawns={SPLIT_SHOT: "actors/split_shot"},
        hosts=_indices(27),
        doc="watches the player and wakes its fence guards (those naming it their `captain`) "
        "one at a time, in scene order: once the player has entered the next one's `trigger` "
        "mesh's bounds (across; 0x7D0 up or down) it sends a wisp (from its attach points 0 "
        "and 1) flying to that guard, which wakes on its arrival. A player within "
        f"{FCAPTAIN_VOLLEY:#x} units (0x418 up or down) draws a volley of three split shots "
        "(type 38), after which it walks to another point of its `path`. Once the player "
        "enters its own `trigger` mesh's bounds every guard goes back to sleep and it starts "
        "over. Any hit knocks it away and it bursts, dropping `drop_kind`",
    ),
    FENCE_GUARD: Kind(
        "fence guard",
        anims=5,  # FGUARD_ASLEEP, _WAKE, _WATCH, _ATTACK, (4)
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=fence_guard_state,
        path_needed=False,
        state=fence_guard_state([])[0],
        check=fence_guard_check,
        model="actors/fence_guard",
        crew="captain",
        spawns={RUBBLE_SHARD_B: "actors/fence_piece"},
        hosts=_indices(27),
        ref=Ref(
            "link",
            FGUARD_LINK,
            None,
            "a fence guard's: the actor (any) it holds off attacking until it goes",
            optional=True,
        ),
        params=(
            Param(
                "wake",
                FGUARD_WAKE,
                0,
                "a fence guard's: 1 is awake from the start; 0 sleeps (the originals', "
                "until their captain, which the builder lacks, wakes them)",
                values=(0, 1),
            ),
        ),
        doc="awake, it watches the player and, with them in its sight within "
        f"{FGUARD_NOTICE:#x} units (and its `link`, if any, gone), attacks: winding its club "
        f"round until they come within {FGUARD_STRIKE:#x} ({FGUARD_SIDE_STRIKE:#x} from its "
        "flank) and 0x320 up or down, then swinging it down, striking and pinning them; "
        "0xB4 frames between attacks. With a `path` it keeps to the fence between the path's "
        "first two points, sliding along it toward the player. Only a supercharge breaks "
        "it, into six pieces (type 215) flying apart",
    ),
    SENTINEL: Kind(
        "sentinel",
        # SENTINEL_IDLE, _WALK, _ALERT, _TRACK, _CAST, _POWER_GUARD, _KNOCKED, (7)
        anims=8,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=sentinel_state,
        path_needed=False,
        state=sentinel_state([])[0],
        model="actors/sentinel",
        spawns={HOMING_WISP: "actors/homing_wisp", FALLING_DEBRIS: CHIP},
        hosts=_indices(15),
        params=(
            Param(
                "reach",
                SENTINEL_REACH,
                1,
                "a sentinel's: how near (world units) a player above it must be for it to "
                f"cast (default {SENTINEL_DEFAULT_REACH:#x})",
            ),
        ),
        doc="waits; with the player within `reach` and above it (by less than 4 m) it "
        "starts, turns to them and casts, three homing wisps (type 295) a cast (dropped "
        "right on a player within 0xA00), casting again while they stay; with a `path` it "
        "walks the path, stopping to cast at them, and at its end stays. A "
        "flame or supercharge knocks it away and it bursts, dropping `drop_kind`",
    ),
    TETHER_KEEPER: Kind(
        "tether keeper",
        # KEEPER_IDLE, _REACT, _COMMAND, _WATCH_GUARD, _STEP_OUT, _KNOCKED, _KNOCKED_ALT,
        # _STRUCK
        anims=8,
        state=struct.pack("<8i", 0, 0, 0, -1, 0, 0, 0, 0),  # KeeperState: no guard
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/tether_keeper",
        hosts=_indices(15),
        home=KEEPER_POST,
        check=keeper_check,
        ref=Ref(
            "keeps",
            KEEPER_GUARD,
            TETHERED_GUARD,
            "a tether keeper's: the tethered guard it commands (one with an `owner`)",
            optional=True,
        ),
        params=(
            Param(
                "command",
                KEEPER_CMD,
                0,
                "a tether keeper's: what it bids the guard it `keeps` once the guard is freed: 4 "
                "swat it (the guard turns on it), 5 watch it (guarding, turned its way), 6 "
                "rise (and it steps out from its post as the guard signals)",
                values=KEEPER_CMDS,
            ),
        ),
        doc="faces a player within 0x1000 units; with one within 0x898, not far above it, "
        "it swipes at them (its model's `[hurt]` sphere), resting 0x78 after. Given a "
        "tethered guard it `keeps` (one bound to an `owner`) and a `command`, once the guard is "
        "freed it turns to it and bids it so: told to swat, the guard turns and swats it "
        "away (it bursts, dropping `drop_kind`); told to watch, the guard keeps watch "
        "toward it; told to rise, the guard rises and, as it signals, the keeper steps out "
        "from its post and back. A charge or supercharge knocks it away and it bursts, "
        "dropping `drop_kind`",
    ),
    ROCK_THROWER: Kind(
        "rock thrower",
        anims=5,  # ROCKTHROW_WATCH, _WALK, _THROW, _KNOCKED, ROCKTHROW_ANIM_DOWN
        state=_ROCKTHROW,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=_walking(_ROCKTHROW, ROCKTHROW_PATH),
        path_needed=False,
        armed=(ROCKTHROW_BOX, ROCKTHROW_FLAGS),
        check=rock_thrower_check,
        model="actors/rock_thrower",
        spawns={
            THROWN_ROCK: "actors/thrown_rock",
            REBOUND_DEBRIS: CHIP,
            REBOUND_DEBRIS + 1: "actors/pebble",
        },
        hosts=_indices(27),
        params=(
            Param(
                "reach",
                ROCKTHROW_REACH,
                0,
                "a rock thrower's: how near (world units) a player in its sight must be for "
                f"it to throw (default {ROCKTHROW_DEFAULT_REACH:#x})",
            ),
        ),
        ref=Ref(
            "partner",
            ROCKTHROW_PARTNER,
            (SUPERFLAME_GIVER_B, SUPERFLAME_GIVER_ALT),
            "a rock thrower's: the superflame giver it walks after",
            optional=True,
            named=(ROCKTHROW_FLAGS, ROCKTHROW_ESCORT),
        ),
        doc="watches the player and, with them in its sight within `reach` (and not much "
        "above it), throws a rock (type 135) at them every 0x28 frames or so: the rock "
        "skims the ground straight on and bursts into rubble (types 458, 459) on striking a "
        "wall or the player (knocking them back) or after 0x5B frames. With a `trigger` (a "
        "mesh object) and a `path`, once the player enters the mesh's bounds it walks the "
        "path, turning to them at its end. With a `partner`, a superflame giver, it walks "
        "after it, throwing nothing, until the player enters its `trigger`'s bounds. Any hit "
        "knocks it away, dropping its rock, and "
        "it bursts, dropping `drop_kind`",
    ),
    BOG_GUNNER: Kind(
        "bog gunner",
        # GUNNER_IDLE, _WAKE, _TURN, _CHAT, _GUARD, _KNOCKED, (6), _ADVANCE, _FIRE, _STARTLE
        anims=10,
        path=bog_gunner_state,
        path_needed=False,
        state=bog_gunner_state([])[0],
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/bog_gunner",
        hosts=_indices(20),
        check=bog_gunner_check,
        ref=Ref(
            "partner",
            BOGGUN_PARTNER,
            (ONE_SHOT_PROP, CHARGING_GUARD),
            "a lookout bog gunner's: the toppling prop beside it; a patrolling one's: the "
            "charging guard behind it",
            optional=True,
        ),
        params=(
            Param(
                "role",
                BOGGUN_ROLE,
                0,
                "a bog gunner's: 0 guards; 1 walks its `path` until its `partner` (a charging "
                "guard) charges, then guards; 2 is a lookout by its `partner` (a toppling prop), "
                "starting at a player that comes close while the prop stands",
                values=(BOGGUN_GUARD, BOGGUN_PATROL, BOGGUN_LOOKOUT),
            ),
            Param(
                "range",
                BOGGUN_RANGE,
                0,
                "a bog gunner's: how near (in 1024 units) a player sets it advancing, once "
                "(0: never)",
                high=0x1F,
            ),
        ),
        doc="guards, turned to the player; the first time they come within `range` (in "
        f"1024 units; not charging) it advances on them for {BOGGUN_ADVANCE:#x} frames or "
        f"until within 0x3E8, then blasts; at a player within {BOGGUN_FIRE:#x} it blasts "
        f"every {BOGGUN_ADVANCE:#x} frames, its model's `[hurt]` sphere hurting them. A "
        f"lookout idles until a player comes within {BOGGUN_STARTLE:#x} while its partner "
        "prop stands, starts and guards; a roaming ram naming it its `partner` has it nudge "
        "the prop over, turn to it a while, then guard. A charge or supercharge knocks "
        "it away (into water it sinks) and it bursts, dropping `drop_kind`",
    ),
    BOB_PLATFORM: Kind(
        "bobbing platform",
        anims=2,  # PPLAT_BOB, PPLAT_BREAK
        # PartnerPlatformState: its rider (the importer's), phase 0xFF (at the top), where
        # it stands (``home``: its bob's foot), big
        state=struct.pack("<6i", 0, 0xFF, 0, 0, 0, 1),
        fields=dict(render_list=0x20, cull_radius=48, update_dist=16),
        model="actors/bob_platform",
        hosts=_indices(26),
        home=0x08,
        ref=Ref(
            "rider",
            0,
            PLATFORM_RIDER,
            "a bobbing platform's: the bouncer riding it (which names it back)",
        ),
        params=(
            Param(
                "big",
                0x14,
                0,
                "a bobbing platform's: 1 bobs 4 m up and down, 0 a quarter of a metre",
                values=(0, 1),
            ),
            Param(
                "phase",
                0x04,
                0,
                "a bobbing platform's: where in its bob it starts (0xFF the top, 0x80 the "
                "bottom; it counts down a tick a frame)",
                high=0xFF,
            ),
        ),
        doc="bobs up and down over where it stands, turned to the player, once every 0x100 "
        "frames (from there to 4 m up with `big`, else a quarter of a metre), its `rider` on "
        "its attach point 0, cueing the rider to bounce near the top. A flame or supercharge "
        "breaks it and it is gone; it is gone too once its rider is",
    ),
    PLATFORM_RIDER: Kind(
        "platform rider",
        anims=4,  # PBOUNCER_RIDE, _BOUNCE, _THROWN, _FALL
        state=bytes(0x10),  # PartnerBouncerState: its platform (the importer's), knock
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/platform_rider",
        hosts=_indices(26),
        ref=Ref(
            "platform",
            0,
            BOB_PLATFORM,
            "a platform rider's: the bobbing platform it rides (which names it back)",
        ),
        doc="rides its `platform`'s attach point 0, turned as it turns; near the top of the "
        "platform's bob, with the player within 0xC00 units across and below it by less "
        "than that, it bounces, its model's `[hurt]` sphere hurting them. A supercharge "
        "throws it off (breaking the platform too), and it falls and bursts, dropping "
        "`drop_kind`; so does a platform breaking under it",
    ),
    GEM_TOSSER: Kind(
        "gem tosser",
        anims=2,  # OTHROW_HOLD, OTHROW_HIT
        state=struct.pack("<i", -1),  # the gem it holds: none
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/gem_tosser",
        hosts=_indices(9, 10),
        ref=Ref(
            "gem",
            0,
            GEMS,
            "a gem tosser's: the gem it spins overhead",
            optional=True,
        ),
        doc="spins its `gem` (any scene gem; it cannot be taken there) 0x800 units above "
        "itself. A charge or supercharge makes it toss the gem toward the player, bouncing "
        "to rest where they can take it; it is unhurt",
    ),
    POST_GUARD: Kind(
        "post guard",
        # POSTGUARD_ANIM_STAND, _RUN, _KNOCKED, _KNOCKED_END, _REST, _READY, _LUNGE, _SHOUT
        anims=8,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=post_guard_state,
        path_needed=False,
        state=post_guard_state([])[0],
        model="actors/post_guard",
        hosts=_indices(2),
        check=post_guard_check,
        ref=Ref(
            "partner",
            POSTG_PARTNER,
            POST_GUARD,
            "a post guard's: the ambusher that rouses with it (each names the other)",
            optional=True,
            mutual=True,
        ),
        params=(
            Param(
                "stance",
                POSTG_ROLE,
                0,
                "a post guard's: 0 waits between the two posts of its `path` and steps out to "
                "the one nearer the player; 1 patrols its path, alerting the rest of its "
                "`group`; 2 watches where it stands; 3 ambushes with its `partner`, running its "
                "path",
                values=(POSTG_PICK, POSTG_PATROL, POSTG_WATCH, POSTG_AMBUSH),
            ),
        ),
        doc=f"keeps its `stance`: picking, once the player comes within {POSTG_POST:#x} units "
        "of one of its two posts (its path's points) and it is not between them, it runs "
        "to that post (stopping short with them within 0xC00); patrolling, it runs its path "
        "round and, with them within 0x1400, turns to them and shouts (the rest of its "
        f"`group` too); watching, it waits for them within {POSTG_WATCH_RANGE:#x}; "
        f"ambushing, once they come within {POSTG_AMBUSH_RANGE:#x}, below it on the ground, "
        "it and its `partner` (a moment later) shout and run their paths to the end. Then "
        "it hops on the spot facing them, resting crouched (when a flame alone does not "
        f"hurt it) and readying by turns, and lunges at them within {POSTG_LUNGE:#x} (its "
        "model's `[hurt]` sphere hurts them), until they are "
        f"{POSTG_LEAVE:#x} off. A charge, or a flame while it is not resting, knocks it "
        "spinning away and it bursts, dropping `drop_kind`",
    ),
    FLOCK_LEADER: Kind(
        "flock leader",
        anims=6,  # FLOCK_IDLE, _ROUSE, _RUN, _RUN_ALT, _BOLT, _KNOCKED
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, drop_kind=GEMS[0]),
        path=flock_state,
        model="actors/flock_leader",
        hosts=_indices(0),
        ref=Ref(
            "holders",
            FLOCK_CHAIN_A,
            GEM_HOLDER,
            "a flock leader's: the first of the gem holders it sheds one a hit",
            optional=True,
        ),
        refs=(
            Ref(
                "hoard",
                FLOCK_CHAIN_B,
                GEM_HOLDER,
                "a flock leader's: the first of the gem holders its last hit sheds at once",
                optional=True,
            ),
        ),
        doc="faces a player within 0x2800 units; within "
        f"{FLOCK_ROUSE:#x} (and 0x400 up or down) it rouses and runs its looped `path`, "
        "at each point turning the way that leads away from them, until they are "
        f"{FLOCK_ROUSE:#x} off. Each hit while its `holders` chain (gem holders, each "
        "naming its `next`) lasts drops the next holder's `drop_kind` scattering from it "
        "and sends it bolting; the hit after drops each of its `hoard` chain's and its own "
        "`drop_kind` in a ring round it and knocks it away, and it bursts",
    ),
    GEM_HOLDER: Kind(
        "gem holder",
        anims=0,
        drawn=False,
        # GemHolderState: the next holder (none), then where it stands, as the originals'
        state=struct.pack("<4i", -1, 0, 0, 0),
        fields=dict(
            render_list=0x20, update_dist=16, frame_rate=0, cull_radius=0, drop_kind=GEMS[0]
        ),  # fmt: skip
        hosts=_indices(0, 4, 10, 16),  # as the originals' (no overlay updates it)
        home=4,
        ref=Ref("next", 0, GEM_HOLDER, "a gem holder's: the next in its chain", optional=True),
        doc="unseen and still: a `drop_kind` held in a flock leader's chain (`holders` or "
        "`hoard`), which goes when the leader sheds it",
    ),
    LOOT_CRITTER: Kind(
        "loot critter",
        anims=3,  # LCRITTER_WATCH, _FLEE, _KNOCKED
        fields=dict(render_list=0x10, cull_radius=32, update_dist=48),
        path=loot_critter_state,
        model="actors/loot_critter",
        hosts=_indices(34),
        ref=Ref(
            "carries",
            CRITTER_CARRIES,
            None,
            "a loot critter's: the actor it carries on its back (not the scene's first)",
            optional=True,
        ),
        doc="faces the player, chattering; once they come within "
        f"{CRITTER_NOTICE:#x} units it flees. With a one-point `path` it runs round that "
        f"point ({CRITTER_ORBIT:#x} out) keeping it between them, breaking out the other way "
        "when cornered, and stops to watch once they are behind its home; with a longer "
        "one it dashes along it away from them, walking on once "
        f"{CRITTER_CLEAR:#x} clear, and stops at an end. It carries the actor `carries` "
        "names at its attach point 0. Any hit knocks it flying and it bursts, dropping, "
        "with `drop_kind` 0xFF, companion food",
    ),
    PATROL_WARD: Kind(
        "patrol ward",
        # WARD_IDLE, _ADVANCE, _TURN, (3), WARD_KNOCKED, _DAZED, WARD_ANIM_DAZED_STIR, (7),
        # WARD_ANIM_SHOVE, WARD_BURN
        anims=10,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=ward_state,
        path_needed=False,
        state=ward_state([])[0],
        model="actors/patrol_ward",
        hosts=_indices(3),
        home=0,
        check=ward_check,
        ref=Ref(
            "link",
            WARD_LINK,
            None,
            "a patrol ward's: the actor (any) whose going ends its ring",
            optional=True,
            named=(WARD_ROLE, WARD_RING),
        ),
        doc="without a `path` it stands guard, facing the player, and walks at one within "
        f"{WARD_ADVANCE:#x} units (and 0x320 up or down), going home once they look away a "
        f"while or it strays {WARD_LEASH:#x}; with a `path` it walks it, turning about at "
        "each point; with a `link` too it circles its path's first point (as far out as the "
        "second) until the linked actor goes, then walks the path. Any of them shoves a "
        f"player within {WARD_SHOVE:#x} ahead with its shield, knocking them back (a "
        "health). A charge knocks it spinning and it lies dazed, stirring now and then; a "
        "flame burns it (dazed or not) and it bursts, and so does a dazed one once the "
        "player is 0x2800 away. Any hit drops `drop_kind`",
    ),
    SQUIRE: Kind(
        "squire",
        # LFOLLOW_IDLE, _FOLLOW, (2), _KNOCKED, LFOLLOW_ANIM_TUMBLE, _SET_OFF, (6), (7),
        # _TAUNT, (9)
        anims=10,
        fields=dict(render_list=0x10, cull_radius=32, update_dist=16),
        path=squire_state,
        model="actors/squire",
        hosts=_indices(3),
        home=SQUIRE_HOME,
        ref=Ref("ward", SQUIRE_LINK, PATROL_WARD, "a squire's: the patrol ward it follows"),
        doc="waits where it stands, facing a player within 0x2000 units and, now and "
        f"then, taunting one within {SQUIRE_TAUNT:#x}. Once its `ward` (on its feet) "
        f"comes within {SQUIRE_SET_OFF:#x} it turns the way the ward faces and runs round "
        "its `path`'s first point (as far out as the second: name the ward's ring path) "
        f"after it, stopping when back within {SQUIRE_STOP:#x} of where it stood, or when "
        "the ward is knocked. Any hit knocks it spinning into the air, and it bursts, "
        "dropping `drop_kind`. A ring ward naming it as its `link` rings until it goes",
    ),
    PATH_CHARGER: Kind(
        "path charger",
        # PCHARGER_PATROL, _KNOCKED, _CHARGE, (3), PCHARGER_ANIM_BUTT, (5), PCHARGER_TAUNT,
        # _TAUNT_ALT
        anims=8,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=path_charger_state,
        model="actors/path_charger",
        hosts=_indices(2),
        check=path_charger_check,
        doc="walks its `path` back and forth (from its first point on), turning at each "
        "end, where it may paw and snort at a player ahead. With the player ahead along "
        f"the path within {PCHARGER_RANGE:#x} units (and not far above it) it charges down "
        f"the path at them and, reaching them ({PCHARGER_BUTT:#x}), butts them flying on "
        "along it (unhurt); blocked, or the player off the path behind it, it gives up a "
        "while. Its armoured brow turns flame aside: only a flame or supercharge from its "
        "side or behind hurts it, and it keels over and bursts, dropping `drop_kind`",
    ),
    **{
        SNOWBALL_THROWER + k: Kind(
            "snowball thrower",
            anims=4,  # SNOWTHROW_WAIT, _ADVANCE, _THROW, _KNOCKED
            fields=dict(
                render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID
            ),  # fmt: skip
            path=snowball_thrower_state(speed),
            model="actors/snowball_thrower",
            model_anims=anims,
            spawns={THROWN_SNOWBALL: "actors/snowball"},
            hosts=_indices(9),
            params=(
                Param(
                    "wake",
                    SNOWTHROW_WAKE,
                    0,
                    "a snowball thrower's: how near (in 1024 units) the player wakes it "
                    f"(0: {SNOWTHROW_WAKE_RANGE:#x} units)",
                ),
            ),
            doc="waits, then with the player within `wake` (in 1024 units; default "
            f"{SNOWTHROW_WAKE_RANGE:#x} units) circles its post (its `path`'s first point, "
            f"at the distance it stands from it; speed {speed:#x}) toward them and, with "
            f"them in sight for {SNOWTHROW_SIGHT:#x} frames, throws a snowball (type 209, "
            f"from its attach point 0 on frame {frame:#x}) at them, which hurts them; then "
            "circles away, turns its back a while and waits again (or, blocked, aims and "
            "throws again). Any hit knocks it away and it bursts, dropping `drop_kind`",
        )
        for k, (speed, frame, anims) in enumerate(
            (
                (SNOWTHROW_SPEEDS[0], 0x17, ()),
                (SNOWTHROW_SPEEDS[1], 0x13, ("Wait", "WalkSlow", "ThrowQuick", "Knocked")),
            )
        )
    },
    **{
        type_: Kind(
            "bell",
            anims=5,  # BELL_ANIM_REST, _WOBBLE, _SWING, _RING, _SETTLE
            state=bytes(4),  # none read
            fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
            model="actors/bell",
            spawns={BELL_RIPPLE: "actors/bell_ripple"},
            hosts=_indices(7, 8),
            doc="a flame swings it, and it rings, sending out a ripple (type 493), and "
            f"rings on a while (one ring per {BELL_COOLDOWN:#x} frames), then settles; any "
            "other hit only wobbles it. Solid; nothing breaks it",
        )
        for type_ in BELLS
    },
    BELL_POST: Kind(
        "bell post",
        anims=5,  # BELLPOST_IDLE, _RING, _SCORCH, _FLAMED, _FLAMED_RING
        state=bytes(4),  # none read
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/bell_post",
        hosts=_indices(18),
        doc="a charge rings its bell (its second animation, once); a flame scorches it "
        "(its third, into its fourth, held), after which any hit rings it (its fifth). "
        "Nothing breaks it",
    ),
    **{
        type_: Kind(
            "animated scenery",
            anims=3,  # SCENERY_ANIM_IDLE, _HIT, _AFTER_HIT
            state=bytes(4),  # none read
            fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
            model="actors/fern",
            hosts=frozenset({10}),
            doc="plays its first animation round and round, each time at a slightly "
            "different speed; flamed, it plays its second through, then holds its third",
        )
        for type_ in (ANIMATED_SCENERY, ANIMATED_SCENERY_B)
    },
    **{
        GROUND_PROP + k: Kind(
            "ground-tilted prop",
            anims=1,
            state=bytes(4),  # set once it has tilted
            fields=dict(render_list=0x20, cull_radius=48, update_dist=16),
            model="actors/marker_stone",
            hosts=_indices(1),
            doc="on its first frame it settles onto the ground below and tilts to it, "
            "standing out along the ground's slope (its facing is the slope's); then it "
            "only stands",
        )
        for k in range(3)
    },
    FLOOR_MARKER: Kind(
        "floor marker",
        anims=0,
        drawn=False,
        state=struct.pack("<i", -1),  # the floor triangle it sits on: none yet
        # as the originals' (none has a model)
        fields=dict(render_list=0x20, update_dist=16, frame_rate=0, cull_radius=0),
        hosts=_indices(12, 13, 14, 16),
        doc="unseen: each update until it finds one, it looks for a floor within 0x400 "
        "units of 0x200 above where it stands; once found it sits at the centre of the "
        "floor triangle, staying there",
    ),
    PATCH_RIDER: Kind(
        "patch rider",
        anims=0,
        drawn=False,
        # PatchRideState: the world triangle it rides (none yet), its offset from it
        state=struct.pack("<4i", -1, 0, 0, 0),
        # as the originals' (neither has a model)
        fields=dict(render_list=0x20, update_dist=32, frame_rate=0, cull_radius=0),
        hosts=_indices(0),
        doc="unseen: each update until it finds one, it casts a ray from 0x800 units "
        "ahead of it (the way it faces, level) back to where it stands and takes the world "
        "triangle the ray hits (one facing the way it faces: stand it behind or within a "
        "wall it faces out of); from then on it holds its place against that triangle's "
        "centre (riding it as it moves) and, every 4th update, gives off a slowing spark "
        "ahead",
    ),
    TIMED_EMITTER: Kind(
        "timed emitter",
        anims=0,
        drawn=False,
        state=bytes(4),  # its timer
        # no model to animate or cull by
        fields=dict(render_list=0x20, update_dist=16, frame_rate=0, cull_radius=0),
        hosts=frozenset({10, 30, 31}),
        doc="unseen: gives off a drifting mote now and then (every 0..0xE frames) where it stands",
    ),
    LANTERN: Kind(
        "lantern",
        anims=7,  # LANTERN_IDLE, _SNUFF, _LIGHT, _STRUCK, _HOLD_LIT, (5), (6)
        # LanternState: toggling (held 0), no world animation (chunkAnim -1)
        state=struct.pack("<7i", 0, 0, 0, 0, 0, 0, -1),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/lantern",
        spawns={LANTERN_FLAME: "actors/lantern_flame"},
        drive=Drive(
            "drives",
            "a lantern's world animation",
            offset=LANTERN_CHUNK,
            back=True,
            far_step=LANTERN_FAR_STEP,
            optional=True,
        ),
        hosts=_indices(25),
        params=(
            Param(
                "steady",
                0,
                0,
                "a lantern's: 1 keeps it dark until struck (else it lights and goes out by turns)",
                high=1,
            ),
        ),
        doc=f"lights up and goes out by turns, every {LANTERN_TOGGLE:#x} frames, its glow "
        "growing and fading (with `steady` 1 it stays dark). Any hit lights it with a burst of "
        f"flame (type 124), and it stays lit {LANTERN_HOLD:#x} frames, then a last flame "
        "puts it back to its turns. The animation it `drives` (if any) plays to its end as it "
        "lights, and back as it goes out. Nothing breaks it",
    ),
    ONE_SHOT_PROP: Kind(
        "toppling prop",
        anims=5,  # ONESHOT_IDLE, _PLAY, _PLAYED, _HIT, _HIT_DONE
        state=bytes(4),  # none read
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/fence",
        hosts=_indices(20),
        doc="stands; any hit plays its fourth animation (to frame 0x13), and it holds its "
        "fifth for good. (The originals' partner cues its second, to frame 0xE, then its "
        "third.)",
    ),
    CANNON: Kind(
        "cannon",
        anims=1,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        path=cannon_state,
        model="actors/cannonball",
        hosts=_indices(8, 19, 25, 34),
        check=cannon_check,
        ref=Ref(
            "target",
            CANNON_LINK,
            None,
            "a cannon's: the actor its shot strikes, as a supercharge, at its path's end",
            optional=True,
        ),
        doc="the shot of a cannon (its barrel is the scene's to model): flamed, it smokes "
        f"from 0x14C along its first leg for {CANNON_SMOKE:#x} frames, then sparks and "
        f"recoils until {CANNON_FIRE:#x}, then fires: it flies its `path` from point to point "
        f"({CANNON_LEG} updates a leg, in a curve) and at its end strikes its `target` (any "
        "actor: a breakable rock shatters) as a supercharge, and is gone. Once its target "
        "has gone it is gone too",
    ),
    CATAPULT: Kind(
        "catapult",
        anims=1,  # its swing: CatapultState.angle >> 5 picks the frame
        state=struct.pack("<5i", 0, 0, -1, 0, 0),  # CatapultState: nothing to fling
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16),
        model="actors/catapult",
        hosts=_indices(8),
        ref=Ref(
            "gem",
            8,
            GEMS,
            "a catapult's: the gem it holds, hidden until flung to where it was placed",
            optional=True,
        ),
        doc="holds its `gem` (any scene gem) hidden in its cup. A flame swings it (the "
        "nearer the player and the more squarely they face it, the harder), and it flings "
        "the gem from its cup to where the gem was placed, sparkling as it flies and "
        "bouncing to rest there; it swings back and can be flamed again",
    ),
    TWO_PATH_RUNNER: Kind(
        "two-path runner",
        # TPRUNNER_IDLE, (1..3), _GUARD, _KNOCKED, _REACT, TPRUNNER_ANIM_RUN, TPRUNNER_SWIPE
        anims=9,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        routes=runner_state,
        path_needed=False,
        state=runner_state([])[0],
        model="actors/runner",
        hosts=_indices(8),
        check=runner_check,
        params=(
            Param(
                "range",
                RUNNER_RANGE,
                1,
                "a two-path runner's: how near (in 1024 units) the player must come to a "
                "route's last point to set it running that route",
            ),
        ),
        doc="stands guard, turned to the player, swiping at one within "
        f"{RUNNER_SWIPE:#x} units (its model's `[hurt]` sphere) every 0x78 frames. With a "
        "`path` of two routes (`;` between them) it is armed: once the player comes within "
        "`range` (in 1024 units) of a route's last point (the shorter route's length) it runs "
        "that route to it, stopping if they catch up within 0x5DC, then guards there. With a "
        "`path` of one route it idles until a guard lookout naming it rouses it, then walks "
        "back to the route's first point and guards there. Only a charge or supercharge "
        "knocks it away, and it bursts, dropping `drop_kind`",
    ),
    SORCERER: Kind(
        "sorcerer",
        # SORCERER_IDLE, SORCERER_ANIM_WALK, _TAUNT, _CONJURE, _CAST, (5), _KNOCKED,
        # SORCERER_ANIM_REST
        anims=8,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=sorcerer_state,
        check=sorcerer_check,
        ref=Ref(
            "captive",
            SORCERER_TARGET,
            VILLAGER,
            "a sorcerer's: the villager it holds and casts at (which names it its `captor`)",
            optional=True,
            mutual=True,
            back="captor",
            named=(SORCERER_ROLE, SORCERER_CASTER),
        ),
        drive=Drive(
            "drives",
            "the world animation a sorcerer's captive starts as the sorcerer rests on its way",
            tag=SORCERER_CUE,
            optional=True,
        ),
        model="actors/sorcerer",
        spawns={HOMING_WISP: "actors/homing_wisp", FALLING_DEBRIS: CHIP},
        hosts=_indices(13),
        params=(
            Param(
                "watch",
                SORCERER_RANGE,
                1,
                "a sorcerer's: how near its watch point (its `path`'s first point; world "
                "units) the player sets it casting",
            ),
        ),
        doc="stands turned to the player; once they come within `watch` units of its watch "
        f"point (its `path`'s first point; default {SORCERER_DEFAULT_RANGE:#x}) or "
        f"{SORCERER_NOTICE:#x} of it, it conjures and casts three homing wisps (type 295) "
        "that fly at them and knock them back (a health), and casts again while they stay; "
        "angered, it conjures again a while after they leave. A flame or supercharge knocks "
        "it away and it bursts, dropping `drop_kind`. With a `group`, one of them seeing the "
        "player sets them all conjuring (one too far from them gives up again). One with a "
        "`captive` walks its `path` over and over, "
        f"casting at the villager at its point {SORCERER_CAST_POINT} and resting on the way "
        f"to point {SORCERER_CAST_POINT - 1}, until flamed or a player on the ground comes "
        f"within {SORCERER_FREE:#x}: that frees the villager, and it is a sentry like the rest",
    ),
    BOLT_CASTER: Kind(
        "bolt caster",
        anims=6,  # BCASTER_IDLE, _NOTICE, _AIM, _CAST, _KNOCKED, _FLINCH
        state=struct.pack("<4i", -1, 0, 0, 0),  # BoltCasterState: no target
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/sorcerer",
        model_anims=("Idle", "Taunt", "Conjure", "Cast", "Knocked", "Rest"),
        spawns={HOMING_WISP: "actors/homing_wisp", FALLING_DEBRIS: CHIP},
        hosts=_indices(14),
        ref=Ref(
            "target",
            0,
            None,
            "a bolt caster's: the actor (any) it practises on while the player is away",
            optional=True,
        ),
        doc="with the player within 0x1000 units (and 0xC00 up or down) it notices them "
        "(once), aims and casts three homing wisps (type 295) that fly at them and knock them "
        "back, again while they stay within 0x1800. While they are away it casts at its "
        "`target` now and then (any actor; none: it waits). A nudge makes it flinch; a flame "
        "or supercharge knocks it away and it bursts, dropping `drop_kind`",
    ),
    GUARD_PAIR: Kind(
        "hammer guard",
        # GPAIR_IDLE, (1), _ROUSE, _WATCH, _SWING, _LOWER, _KNOCKED, _GLOAT, GPAIR_ANIM_SIGNAL
        anims=9,
        state=struct.pack("<6i", 0, 0, 0, 0x5A, -1, 0),  # GuardPairState: no partner
        fields=dict(render_list=0x20, cull_radius=40, update_dist=16, ground_code=GROUND_VALID),
        model="actors/brute",
        hosts=_indices(2),
        doc="stands turned to the player; with them within 0x2000 units (and 0x5DC up or "
        "down) it raises its hammer and watches, and slams it down at one within 0xBB8: its "
        "model's `[hurt]` sphere pins them (a health), and it gloats. It lowers its hammer "
        "once they are 0x2400 away. Only a flame or supercharge knocks it away, and it bursts, "
        "dropping `drop_kind`",
    ),
    BRAWLER: Kind(
        "brawler",
        anims=7,  # BRAWLER_IDLE, (_SEND), _RAISE, _GUARD, _PUNCH, _LOWER, _KNOCKED
        state=bytes(0x18),  # BrawlerState: no bolt path (nothing sends a bolt)
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/brawler",
        spawns={
            SWOOPER: "actors/swooper",
            BOUNCE_DEBRIS: "actors/feather",
            BOUNCE_DEBRIS + 1: "actors/feather",
        },
        hosts=_indices(7),
        doc="stands turned to the player; with them within 0x2000 units (and 0x3E8 up or "
        "down) it raises its fists and guards, punching one within 0x9C4 every 0x8C frames "
        "(its model's `[hurt]` sphere: a health); it lowers its fists once they are 0x2400 "
        "away. A flame or supercharge knocks it away: the swooper riding it (type 230) flies "
        "off knocked, in a burst of feathers, and it bursts, dropping `drop_kind`",
    ),
    LURKER: Kind(
        "lurker",
        anims=5,  # LURKER_WATCH, LURKER_ANIM_TURN, _KNOCKED, LURKER_ANIM_LASH, _SPIN
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=lurker_state,
        path_needed=False,
        state=lurker_state([])[0],
        model="actors/lurker",
        spawns={LURKER_TETHER: "actors/lurker_tongue", SPLASH: "actors/splash"},
        hosts=_indices(20),
        doc="turns to face the player; with one close ahead (within "
        f"{LURKER_LASH:#x} units, 0x5DC up or down, in the camera's view) it lashes its "
        "tongue (type 31) at them, hurting them, then rests 0xB4 frames. With a `path` it "
        "hops between the path's points, to one nearer a player 0xFA1..0x2000 away, or to a "
        "random one while they are farther. Any hit knocks it away and it bursts, dropping "
        "`drop_kind` (landing in water, it sinks)",
    ),
    BOLT_SENTRY: Kind(
        "bolt sentry",
        # each mode its animation: BSENTRY_IDLE, _PATROL, _ROUSE, _WATCH, _THROW, _LOWER,
        # _KNOCKED, _RECOVER, _CUE, _LEAP, _SUMMON
        anims=11,
        state=_BSENTRY,
        path=_walking(_BSENTRY, BSENTRY_PATH),
        path_needed=False,
        check=bolt_sentry_check,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/bolt_sentry",
        spawns={
            AIMED_BOLT: "actors/bolt",
            ATTACH_BEAD: "actors/guard_bead",
            CARRIED_EGG: "actors/bolt_glow",
        },
        hosts=_indices(19),
        params=(
            Param(
                "guarded",
                BSENTRY_GUARDS,
                0,
                "a bolt sentry's: 1 has its three guards streaming along its rod from the "
                "start; 0 summons them once the player comes within its `range`",
                high=1,
            ),
            Param(
                "range",
                BSENTRY_RANGE,
                0,
                "a bolt sentry's: how near (in 1024 units) the player makes an unguarded one "
                "summon its guards, or cues its leap",
            ),
            Param(
                "cue",
                BSENTRY_CUE,
                0,
                "a bolt sentry's: 1 leaps to its `path`'s second point once the player comes "
                "within `range` (and 0x3E8 up or down); 2 walks its path to the end once the "
                f"player comes within {BSENTRY_PATROL_CUE:#x} ahead of it",
                values=BSENTRY_CUES,
            ),
        ),
        doc="its three guards (type 343) stream from its rod's tip to its hand (with "
        "`guarded` 0, once the player comes within `range`, in 1024 units, it summons them "
        f"first). With the player within {BSENTRY_ROUSE:#x} units (and 0x44C up or down) it "
        f"rouses and watches, and at one within {BSENTRY_THROW:#x} draws a bolt (type 494, "
        "glowing: type 32) and zaps them with it (a health), gloating after a hit; it lowers "
        "its hand once they are 0x2000 away. With a `cue` it waits on it first: leaping down "
        "to its path's second point, or patrolling its path to the end (throwing at a player "
        "ahead). Only a flame or supercharge from within "
        f"{BSENTRY_HIT:#x} knocks it away, and it bursts, dropping `drop_kind`",
    ),
    GRABBER: Kind(
        "grabber",
        # GRABBER_ANIM_LURK, _EMERGE, _REACH, _MOVE, _CARRY, _THROW, (6), _THROW_SHORT,
        # _DEVOUR, _HIT, _HUSK
        anims=11,
        state=bytes(GRABBER_STATE),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/grabber",
        hosts=_indices(20),
        home=GRABBER_HOME,
        shared=GRABBER_HELD,
        doc="lurks sunk where it stands, turned to the player; with them within 0x2400 units "
        "(and in the camera's view) it may rise and rush at them, the nearer the likelier, "
        "seize them (hidden in its grip), carry them a moment and throw them clear, knocking "
        "them back (a health; with no companion left the hold kills them), then go back to "
        "its lair. One grabber of a scene holds the player at a time. Only a flame or "
        "supercharge knocks it away (letting them go), leaving a husk that sinks, and it "
        "bursts, dropping `drop_kind`",
    ),
    BURST_GUNNER: Kind(
        "burst gunner",
        anims=5,  # BURSTGUN_WATCH, (1), _WALK, _FIRE, _KNOCKED
        state=_BURSTGUN,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=_walking(_BURSTGUN, BURSTGUN_PATH),
        path_needed=False,
        armed=(BURSTGUN_BOX, 0),
        restarts=BURSTGUN_RESTARTS,
        check=gunner_check,
        model="actors/gunner",
        spawns={BURST_GUNNER_SHOT: "actors/pellet"},
        hosts=_indices(32),
        params=(
            Param("reload", BURSTGUN_RELOAD, 1, "a burst gunner's: frames between its bursts"),
        ),
        doc="turns to face the player; with them within "
        f"{BURSTGUN_FIRE:#x} units, it in the camera's view and they higher than its feet, it "
        "fires a burst of shots (type 156, from attach point 0, spread a little) that knock "
        "them back (a health), once every `reload` frames. With a `trigger` (a mesh object) "
        "and a `path`, once the player enters the mesh's bounds (across) it walks the path "
        "(turning at its end) until they come near; with a `restart` too, it walks at once if "
        "the level starts with the player within that. Any hit knocks it away (into water it "
        "sinks) and it bursts, dropping `drop_kind`",
    ),
    SWEEP_GUNNER: Kind(
        "sweep gunner",
        anims=6,  # SWEEPGUN_IDLE, (1), _ADVANCE, _SWEEP, _KNOCKED, SWEEPGUN_ANIM_TURN
        state=_SWEEPGUN,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=_walking(_SWEEPGUN, SWEEPGUN_PATH),
        path_needed=False,
        armed=(SWEEPGUN_BOX, 0),
        restarts=SWEEPGUN_RESTARTS,
        check=gunner_check,
        model="actors/gunner",
        model_anims=("Watch", "", "Walk", "Fire", "Knocked", "Watch"),
        spawns={BURST_GUNNER_SHOT: "actors/pellet"},
        hosts=_indices(32),
        params=(
            Param(
                "sweep",
                SWEEPGUN_RATE,
                -0x80,
                "a sweep gunner's: how fast it sweeps its fire (heading units << 4 a frame; "
                "the originals' 0x14, or -0x14 starting the other way)",
                high=0x80,
            ),
        ),
        doc="turns to face the player; with them within "
        f"{SWEEPGUN_RANGE:#x} units (and 0x5DC up or down) it opens fire, a shot (type 156) "
        "every other frame, sweeping its aim across them at `sweep` and turning back once it "
        "overshoots, until they leave (0x4000); a shot knocks them back (a health). Armed "
        "with a `trigger` and a `path`, it walks the path as a burst gunner does. Only a "
        "flame or supercharge knocks it away, and it bursts (into water it sinks), dropping "
        "`drop_kind`",
    ),
    LOB_GUNNER: Kind(
        "lob gunner",
        anims=6,  # LOBGUN_WATCH, LOBGUN_ANIM_FIDGET, _WALK, _SWIPE, _KNOCKED, _LOB
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        routes=lob_gunner_state,
        most_routes=2,
        armed=(LOBGUN_BOX, 0),
        restarts=LOBGUN_RESTARTS,
        check=lob_gunner_check,
        model="actors/lob_gunner",
        spawns={
            LOB_GUNNER_LOB: "actors/harbor_bomb",
            REBOUND_DEBRIS: CHIP,
            REBOUND_DEBRIS + 1: "actors/pebble",
        },
        hosts=_indices(32),
        params=(
            Param(
                "range",
                LOBGUN_AIM,
                0,
                "a lob gunner's: beyond how far (world units) it lobs at its `path`'s points "
                "in turn instead of at the player",
            ),
        ),
        doc="turns to face the player; at one within "
        f"{LOBGUN_SWIPE:#x} units (0x258 up or down) it swipes (its model's `[hurt]` sphere); "
        "farther off it lobs a bomb (type 176) at them every 0x3C frames, which bursts where "
        "it lands, knocking a player within 0x8CA back (a health). Beyond `range` (world units; "
        "default: never) it lobs at its `path`'s points in turn instead. With a `trigger`, it "
        "lobs nothing until "
        "the player enters the mesh's bounds, then walks its `path`'s second route (`;` "
        "between them) and lobs from its end. Only a flame or "
        "supercharge knocks it away, and it bursts (into water it sinks), dropping `drop_kind`",
    ),
    HOODED_GUARD: Kind(
        "hooded guard",
        # SGUARD_ANIM_IDLE, _CHASE, _ROUSE, _KNOCKED, SGUARD_ANIM_STANCE, _SWIPE, _FALL, (7)
        anims=8,
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        path=hooded_guard_state,
        model="actors/hooded_guard",
        hosts=_indices(10),
        params=(
            Param(
                "range",
                SGUARD_RANGE,
                1,
                "a hooded guard's: how near (in 1024 units) a player in view rouses it",
            ),
        ),
        doc="stands turned to the player; one in view within `range` (in 1024 units; 0x800 "
        "up or down) rouses it and it chases them, speeding up, and rushes once lined up "
        "within 0xC00, butting a player in its way back (a health) unless they charge. Then it "
        "brakes, turning toward its `path`'s nearest point, catches its breath and stands "
        "guard, swiping its club at a player within 0x578 (its model's `[hurt]` sphere). Run "
        "off a ledge, it falls, dropping `drop_kind` on its path. A charge, or a flame from "
        "behind while it is not chasing, knocks it away and it bursts, dropping `drop_kind`",
    ),
    HORN_LOOKOUT: Kind(
        "horn lookout",
        # GLOOK_WATCH, GLOOK_ANIM_FIDGET, _IDLE, (3), _STAND, _WATCH_ALT, GLOOK_SWIPE,
        # _KNOCKED, GLOOK_ANIM_CALL
        anims=9,
        state=bytes(LOOKOUT_LINK)
        + struct.pack("<i", -1)
        + bytes(LOOKOUT_RANGE - LOOKOUT_LINK - 4)
        + struct.pack("<2i", LOOKOUT_DEFAULT_RANGE, 0),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/lookout",
        hosts=_indices(10),
        ref=Ref(
            "rouses",
            LOOKOUT_LINK,
            HOODED_GUARD,
            "a horn lookout's: the hooded guard it blows its horn to rouse",
        ),
        params=(
            Param(
                "range",
                LOOKOUT_RANGE,
                1,
                "a horn lookout's: how near (in 1024 units) the player sets it calling",
            ),
        ),
        doc="watches the player, fidgeting; once they come within `range` (in 1024 units; "
        "0x5DC up or down) while the hooded guard it `rouses` is idle, it turns to the guard "
        "and blows its horn, and the guard gives chase. A player close below it (within "
        "0x9C4) it swipes away, swinging the camera round to it. Only a flame or supercharge "
        "knocks it away, and it bursts, dropping `drop_kind`",
    ),
    GUARD_LOOKOUT: Kind(
        "guard lookout",
        # GLOOK_WATCH, GLOOK_ANIM_FIDGET, _IDLE, (3), _STAND, _WATCH_ALT, GLOOK_SWIPE,
        # _KNOCKED, GLOOK_ANIM_CALL
        anims=9,
        # LookoutState: nothing to rouse (link -1), the originals' range 0xE and wait 0x30
        state=bytes(LOOKOUT_LINK)
        + struct.pack("<i", -1)
        + bytes(LOOKOUT_RANGE - LOOKOUT_LINK - 4)
        + struct.pack("<2i", 0xE, 0x30),
        fields=dict(render_list=0x20, cull_radius=32, update_dist=16, ground_code=GROUND_VALID),
        model="actors/lookout",
        hosts=_indices(8),
        ref=Ref(
            "rouses",
            LOOKOUT_LINK,
            TWO_PATH_RUNNER,
            "a guard lookout's: the idle two-path runner (a one-route `path`) it rouses",
            optional=True,
        ),
        params=(
            Param(
                "range",
                LOOKOUT_RANGE,
                1,
                "a guard lookout's: how near (in 1024 units) the player sets it rousing its "
                "runner (the originals' 14)",
            ),
        ),
        doc="watches the player within 0x2000 units, fidgeting (else faces its way, idling); "
        "a player close below it (within 0x9C4) it swipes away, swinging the camera round to "
        "it. With the player within `range` (above it, and 0x5DC up or down) it turns to the "
        "idle runner it `rouses` and calls it, once, sending it walking back to its post. "
        "Only a flame or supercharge knocks it away, and it bursts, dropping `drop_kind`",
    ),
    FOLLOWER: Kind(
        "follower",
        anims=0,
        drawn=False,
        # FollowState: its parent (the importer's), where its drop lands (``home``),
        # active, as the originals'
        state=struct.pack("<10i", 0, 0, 0, 0, 0, 1, 0, 0, 0, 0),
        # as the originals' (always updating); no model to animate or cull by
        fields=dict(
            kill_group=KILL_NEVER_RESPAWN,
            render_list=0x20,
            update_dist=255,
            frame_rate=0,
            cull_radius=0,
            drop_kind=GEM_5,
        ),  # fmt: skip
        hosts=_FOLLOWER_HOSTS,
        home=FOLLOW_POS,
        ref=Ref("parent", FOLLOW_PARENT, None, "a follower's parent: the actor holding it"),
        doc="unseen: a prize its `parent` (any actor: a chest, a breakable rock, a boulder, an "
        "enemy) holds. Once the parent goes (broken, opened, knocked away) the followers it "
        f"holds drop their `drop_kind` in turn, {FOLLOW_STAGGER} frames apart, each with a "
        "higher tone, landing on the ground below where each stands (within "
        f"{FOLLOW_PROBE:#x} units; else scattered about): a parent holds as many prizes as it "
        "has followers, besides its own `drop_kind`",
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

# the types whose state starts with their home, which a respawner reads
RESPAWNABLE = frozenset({PATH_PATROLLER, PATH_WALKER, ROAMING_RAM, ROAMING_RAM_QUIET,
                         CIRCLING_BIRD, WANDERING_CRITTER, WANDERING_CRITTER_B,
                         WANDERING_CRITTER_C, ROAMING_CRITTER, HOPPING_CRITTER,
                         GRAZING_CRITTER})  # fmt: skip

# what the engine spawns in any level: the companion at the start, and a death drop's
# roll (``SpawnActorDeathDrop``): companion food, a butterfly, a 1-up or the companion again
ENGINE_MODELS: dict[int, str] = {
    COMPANION: "actors/companion",  # SPARX_ANIM_GREEN, _BLUE, _GOLD, each with its catch
    BUTTERFLY: "actors/butterfly",
    COMPANION_FOOD: "actors/companion_food",
    EXTRA_LIFE: "actors/extra_life",
}
