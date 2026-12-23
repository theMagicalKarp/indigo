"""model_assets: the bundled actor model assets."""

import shutil
from pathlib import Path

import pytest

from indigo import model, model_assets
from indigo.binio import FormatError


def test_walker_asset() -> None:
    g, spec = model_assets.load("actors/walker")
    assert len(spec.anims) == 10 and spec.hit_radius == 400
    baked = model_assets.baked("actors/walker", tuple(spec.anims))
    assert baked.texture is not None
    heads = [a for a in baked.model.anims if a is not None]
    assert len(heads) == 10 == len(set(heads))


def test_enemy_actions_outlast_the_frames_their_code_waits_for() -> None:
    from indigo.actor_kinds import (
        CHARGER_KNOCK_SPIN_FRAMES,
        CHARGER_RAM_DRAG_FRAME,
        SHEPHERD_SWING_END,
        SWOOP_LAUNCH_HOLD,
    )

    def frames(name: str, action: str) -> int:
        m = model_assets.baked(name, (action,)).model
        (k,) = m.anims
        assert k is not None
        anim = m.blocks[k]
        assert isinstance(anim, model.ActorAnim)
        return len(anim.frames)

    # a shepherd's swing ends once its frame reaches SHEPHERD_SWING_END (a shorter
    # one would loop for good); a bomb lobber's bomb leaves its hand on frame 6,
    # as a path guard's third split shot does; a swooper's launch holds it still
    # until frame SWOOP_LAUNCH_HOLD; a charging guard's ram slows from frame
    # CHARGER_RAM_DRAG_FRAME and its knock spins it until CHARGER_KNOCK_SPIN_FRAMES
    assert frames("actors/shepherd", "Swing") > SHEPHERD_SWING_END
    assert frames("actors/bomb_lobber", "Lob") > 6
    assert frames("actors/path_guard", "Throw") > 6
    assert frames("actors/swooper", "Launch") > SWOOP_LAUNCH_HOLD
    assert frames("actors/charging_guard", "Ram") > CHARGER_RAM_DRAG_FRAME
    assert frames("actors/charging_guard", "Knocked") > CHARGER_KNOCK_SPIN_FRAMES


def test_a_hurt_sphere_rides_its_attach_point_through_its_animations() -> None:
    from indigo import mesh

    _, spec = model_assets.load("actors/chasing_guard")
    assert spec.hurt is not None and spec.hurt.anims == ("Attack",)
    m = model_assets.default("actors/chasing_guard").model
    plain, hurting = m.collision[0], m.collision[1]
    assert plain is not None and hurting is not None and m.collision[2:] == [None] * 6
    coll = m.blocks[hurting.block]
    assert isinstance(coll, mesh.CollisionModel)
    body, spear = coll.shapes
    assert (body.kind, body.events) == (mesh.SHAPE_SPHERE, 0)
    # round attach point 0 (vertex 0), passing through, hurting the player
    assert (spear.kind, spear.radius, spear.params, spear.events) == (
        mesh.SHAPE_VERTEX_SPHERE, spec.hurt.radius, [0], 1
    )  # fmt: skip
    assert spear.flags == mesh.SHAPE_PASS_THROUGH | mesh.SHAPE_NO_HIT_BITS
    assert coll.radius > spec.hurt.radius  # its reach: the spear tip's farthest
    # each frame's collision slot (word 0 bits 21..23): the attack's is the hurting one
    slots = []
    for k in m.anims:
        assert k is not None
        anim = m.blocks[k]
        assert isinstance(anim, model.ActorAnim)
        slots.append({f.aux for f in anim.frames})
    assert slots == [{0}, {0}, {0}, {1}, {0}]


def test_a_body_changes_size_and_bonks_a_charge() -> None:
    from indigo import mesh

    def shapes(name: str, slot: int) -> list:
        m = model_assets.default(name).model
        ref = m.collision[slot]
        assert ref is not None
        coll = m.blocks[ref.block]
        assert isinstance(coll, mesh.CollisionModel)
        return [(s.kind, s.radius, s.events) for s in coll.shapes]

    # the shooter behind its shield
    assert shapes("actors/shooter", 0) == [(mesh.SHAPE_SPHERE, 480, 0)]
    assert shapes("actors/shooter", 1) == [(mesh.SHAPE_SPHERE, 600, 0)]
    # a yak's body raises SPYRO_EV_CONTACT, by its butt too
    assert shapes("actors/yak", 0) == [(mesh.SHAPE_SPHERE, 520, 4)]
    assert shapes("actors/yak", 1)[0] == (mesh.SHAPE_SPHERE, 520, 4)


def test_a_hurt_sphere_starts_within_its_animation(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    source = model_assets.asset_dir("actors/chasing_guard")
    shutil.copytree(source, tmp_path / "guard")
    toml = tmp_path / "guard" / "model.toml"
    toml.write_text(toml.read_text().replace("[hurt]", "[hurt]\nstart = 500"))
    monkeypatch.setattr(model_assets, "asset_dir", lambda _: tmp_path / "guard")
    with pytest.raises(FormatError, match="hurt start 500 is past animation 'Attack'"):
        model_assets.baked("late guard", tuple(model_assets.load("late guard")[1].anims))
