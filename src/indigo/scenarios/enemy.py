"""Enemy: level 10's path enemy (type 114, ``PENEMY_*``) stands in front of
the player. It spots it and flees along its path, which ends where it stands, so
it hides on the spot; the player walks up and flames it. It is knocked spinning,
falls, bursts and drops a gem worth 2, which the player collects.

The enemy's model is a generated box (``geom.models.box_actor``) the level
carries in its data-ext chunk; its state block points at its path.
"""

from __future__ import annotations

from indigo import run
from indigo.actor_kinds import KINDS, PATH_ENEMY, walker_state
from indigo.builder import Level
from indigo.geom import models as geom_models
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.scenarios import Scenario

GEM_2 = 84
FLOOR_Z = 0x1000
CENTRE = 0x10000
ENEMY_X = CENTRE + 0x900
ANIMS = KINDS[PATH_ENEMY].anims
ACTOR_BYTES = 0x58
MODE = 0x48  # Actor.mode
DORMANT = 0x80  # ACTOR_MODE_DORMANT: despawned


def build() -> Level:
    lvl = Level()
    tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
    lo, hi = CENTRE - 6 * CELL, CENTRE + 6 * CELL
    lvl.floor(lo, lo, hi, hi, FLOOR_Z, tile)
    lvl.spawn_on(CENTRE, CENTRE, FLOOR_Z)
    lvl.add_model(
        PATH_ENEMY,
        geom_models.box_actor(
            [8] * ANIMS, (120, 120, 200), ((200, 60, 60), (140, 30, 30)),
            hit_radius=400, bob=40,
        ),
    )  # fmt: skip
    # a flight path that ends where it stands: it spots the player, "flees" and hides
    # on the spot
    nodes = [(ENEMY_X, CENTRE, FLOOR_Z), (ENEMY_X + 0x100, CENTRE, FLOOR_Z)]
    state, ptrs = walker_state(nodes)
    lvl.actor(
        PATH_ENEMY, (ENEMY_X, CENTRE, FLOOR_Z), state, ptrs,
        rot_z=0x80, render_list=0x20, cull_radius=32, update_dist=96, drop_kind=GEM_2,
        ground_code=-0x80000000,
    )  # fmt: skip
    return lvl


# Walk up to it, flame it, then walk on over the dropped gem.
SCRIPT = [(40, "up", 50), (110, "circle", 20), (150, "circle", 20), (200, "up", 60)]
FRAMES = 400


def _killed(r: run.RunResult) -> list[str]:
    base = r.word("g_pActorListBase")
    mode = r.word(base, MODE, "<B")
    out = []
    if mode < DORMANT:
        out.append(f"the enemy is still alive (mode {mode:#x})")
    if r.probes[-1].gems != 2:
        out.append(f"its gem was not collected (gems {r.probes[-1].gems})")
    return out


SCENARIO = Scenario(
    build,
    "a path enemy: flamed, it bursts and drops a gem worth 2 that is collected",
    script=SCRIPT,
    frames=FRAMES,
    check=_killed,
)
