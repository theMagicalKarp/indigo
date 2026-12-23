"""Level builder, on synthetic inputs only."""

import struct

import pytest

from indigo import archive, game, level, model, pete
from indigo.binio import FormatError
from indigo.builder import (
    FLIGHT_DROP,
    IDENTITY,
    PICKUP_STATE,
    PLAYER_RADIUS,
    PORTAL_GUIDE,
    RESIDENT_SLOTS,
    TRIGGER_HAZARD,
    TRIGGER_PORTAL,
    Level,
    translate,
)
from indigo.geom import chunks as geom_chunks
from indigo.geom import sky as geom_sky
from indigo.geom import textures as geom_textures
from indigo.geom.collision import CELL
from indigo.geom.textures import checker
from indigo.gltf_doc_test import level_doc
from indigo.gltf_import import import_gltf
from indigo.scenarios import testbed0


def test_level_builds_and_decodes_to_its_geometry() -> None:
    lvl = Level()
    tile = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
    lvl.floor(4 * CELL, 4 * CELL, 8 * CELL, 6 * CELL, 0x1000, tile)
    lvl.spawn_on(6 * CELL, 5 * CELL, 0x1000, yaw=64)
    built = lvl.build()

    slot = level.decode(level.encode(built.slot))
    assert slot.archive.spawn.pos == (6 * CELL, 5 * CELL, 0x1000 + PLAYER_RADIUS)
    assert slot.archive.spawn.yaw == 64
    quads = (4 * CELL // (CELL // 2)) * (2 * CELL // (CELL // 2))
    assert len(slot.bundle.collision.tris) == 2 * quads
    assert all(v[2] == 0x1000 for t in slot.bundle.collision.tris for v in t.verts)
    assert sum(len(c.detail.faces) for c in slot.bundle.chunks) == quads
    assert len(slot.bundle.textures) == 1
    assert len(slot.tim_pages) == 2
    assert slot.archive.actors == [] and slot.dragon_chunks == []
    stream = slot.data_ext.models[0].model
    assert isinstance(stream, model.PlayerAnimStream) and stream.anims == []


def test_pete_has_player_with_every_animation_and_the_resident_models() -> None:
    lvl = testbed0.build()
    directory = pete.decode(pete.encode(lvl.build().pete))
    assert [m.mesh_slot for m in directory.models] == [0, *RESIDENT_SLOTS]
    player = directory.models[0].model
    assert isinstance(player, model.Model)
    counts = []
    for a in player.anims:
        assert a is not None
        anim = player.blocks[a]
        assert isinstance(anim, model.PlayerAnim)
        counts.append(len(anim.frames))
    assert counts == list(game.PLAYER_ANIM_FRAMES)
    # every the player face textured (RasterizeSpyroModel crashes on an untextured one)
    faces = player.blocks[player.data]
    assert isinstance(faces, model.FaceList)
    assert all(f.texture is not None for f in faces.faces)
    assert all(isinstance(m.model, model.SimpleModel) for m in directory.models[1:])


def test_actors_triggers_and_ground_codes_decode() -> None:
    lvl = Level()
    tile = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
    hazard = lvl.trigger(TRIGGER_HAZARD, 0, 1)
    lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tile)
    lvl.surface(
        6 * CELL, 4 * CELL, 7 * CELL, 6 * CELL, lambda x, y: 0x1000, tile, ground_code=hazard
    )
    lvl.wall((7 * CELL, 4 * CELL), (7 * CELL, 6 * CELL), 0x1000, 0x2000, tile)
    lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
    gem = lvl.gem(5 * CELL, 5 * CELL + 0x800, 0x1000, 25)
    lvl.actor(1234, (1, 2, 3), b"\x01\x02\x03", mode=7)
    slot = level.decode(level.encode(lvl.build().slot))
    tris = slot.bundle.collision.tris
    coded = [t for t in tris if t.ground_code is not None]
    assert coded and all(t.ground_code == hazard for t in coded)
    assert tris[: len(coded)] == coded  # ground-coded triangles are the prefix
    # the wall: vertical triangles up to its top
    assert max(v[2] for t in tris for v in t.verts) == 0x2000
    assert [(r.type, r.data) for r in slot.bundle.triggers] == [(TRIGGER_HAZARD, [0, 1])]
    actors = slot.archive.actors
    assert [a.type for a in actors] == [87, 1234]
    assert actors[gem].pos == (5 * CELL, 5 * CELL + 0x800, 0x1000)
    assert actors[1].bytes_["mode"] == 7
    heap = slot.archive.heap.data
    assert heap[actors[1].state : actors[1].state + 3] == b"\x01\x02\x03"
    assert heap[actors[0].state : actors[0].state + PICKUP_STATE] == bytes(PICKUP_STATE)


def test_portal_vis_zones_and_sky_dome_decode() -> None:
    lvl = Level(sky_dome=True)
    tile = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
    lvl.vis_zone(0, sees=[0, 1])
    lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tile)
    lvl.vis_zone(1, sees=[1])
    lvl.floor(6 * CELL, 4 * CELL, 8 * CELL, 6 * CELL, 0x1000, tile)
    ring = [
        (7 * CELL, 5 * CELL, 0x1000),
        (7 * CELL, 5 * CELL, 0x1800),
        (7 * CELL, 5 * CELL + 0x400, 0x1000),
    ]
    through = ((7 * CELL - 0x800, 5 * CELL, 0x1400), (7 * CELL + 0x800, 5 * CELL, 0x1400))
    code = lvl.portal(ring, (4096, 0, 0), 11, through)
    lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
    slot = level.decode(level.encode(lvl.build().slot))
    b = slot.bundle
    assert sum(len(c.faces) for c in b.sky.chunks) == 8 * geom_sky.SUBDIV**2
    assert (
        b.vis_zones is not None and b.vis_zones.sky_zones == [bytes(range(len(b.sky.chunks)))] * 2
    )  # all, from each zone
    (portal,) = b.portals
    assert portal.level_id == 11 and portal.sky.chunks  # the transition needs sky chunks
    guide = slot.archive.actors[portal.actor]
    assert guide.type == PORTAL_GUIDE
    assert [(r.type, r.data) for r in b.triggers] == [(TRIGGER_PORTAL, [11, 0])] and code == 0
    # the guide's state points at its camera path, 0x1C bytes in
    heap = slot.archive.heap
    assert heap.pointers == [guide.state]
    assert struct.unpack_from("<i", heap.data, guide.state)[0] == guide.state + 0x1C
    # chunks are built per zone; zone 1 sees only its own
    assert b.vis_zones is not None
    zone0, zone1 = (set(z) for z in b.vis_zones.zones)
    assert zone1 < zone0 and zone0 == set(range(len(b.chunks)))
    assert {t.vis_zone for t in b.collision.tris} == {0, 1}


def test_seeing_an_undeclared_vis_zone_is_a_format_error() -> None:
    lvl = Level()
    tex = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
    lvl.vis_zone(0, sees=[0, 1])
    lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tex)
    lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
    with pytest.raises(FormatError, match=r"vis zones \[1\] are seen but never declared"):
        lvl.build()


def test_lift_and_animated_texture_decode() -> None:
    lvl = Level()
    tex = lvl.animated_texture([checker((200, 0, 0), (0, 0, 200)), checker((0, 200, 0), (0, 0, 0))])
    lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tex)
    hazard = lvl.trigger(TRIGGER_HAZARD, 0, 0)  # ground-coded triangles move to the front
    lvl.surface(
        4 * CELL, 6 * CELL, 5 * CELL, 7 * CELL, lambda x, y: 0x1000, tex, ground_code=hazard
    )
    lvl.lift(6 * CELL, 4 * CELL, 7 * CELL, 5 * CELL, 0x1000, 0x1800, tex, hold=10, travel=4)
    lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
    slot = level.decode(level.encode(lvl.build().slot))
    anims = slot.archive.anims
    assert sorted(anims) == ["collision_morphs", "detail_verts", "lod_verts", "texture_frames"]
    (frames,) = anims["texture_frames"]
    assert isinstance(frames, archive.TextureFrames) and [s.value for s in frames.steps] == [0, 1]
    (morph,) = anims["collision_morphs"]
    assert isinstance(morph, archive.CollisionMorph)
    tris = slot.bundle.collision.tris
    low, high = morph.keys
    # the morph addresses the lift's own triangles (after the ground-coded ones)
    assert [v for v, _ in low] == [t.verts for t in tris[morph.first_tri :][: len(low)]]
    for (ta, _), (tb, _) in zip(low, high, strict=True):
        assert all(b[2] - a[2] == 0x800 for a, b in zip(ta, tb, strict=True))
    # the steps loop: hold low, rise, hold high, sink, back to step 0
    steps = morph.steps
    assert steps[-1].next == 0 and steps[0].delay == 10 and len(steps) == 2 * (1 + 4)
    for mk in anims["detail_verts"]:
        assert isinstance(mk, archive.MeshKeyframes)
        down, up = mk.keys
        assert len(down) == len(slot.bundle.chunks[mk.chunk].detail.verts)
        assert all(u[2] - d[2] == 0x800 // 16 for d, u in zip(down, up, strict=True))


def test_lift_is_listed_in_every_cell_it_passes() -> None:
    lvl = Level()
    tex = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
    lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tex)
    lvl.lift(6 * CELL, 4 * CELL, 7 * CELL, 5 * CELL, 0x1000, 0x4000, tex)
    lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
    slot = level.decode(level.encode(lvl.build().slot))
    (morph,) = slot.archive.anims["collision_morphs"]
    assert isinstance(morph, archive.CollisionMorph)
    lift = set(range(morph.first_tri, morph.first_tri + len(morph.keys[0])))
    grid = slot.bundle.collision.grid
    for cz in range(1, 5):  # the keys sit in cells 1 and 4; the travel crosses 2 and 3
        zs = grid[cz]
        assert zs is not None
        ys = zs[4]
        assert ys is not None
        assert lift <= set(ys[6] or []), cz


def test_a_mover_may_mix_ground_coded_and_plain_triangles() -> None:
    def build(movers: int) -> level.LevelSlot:
        lvl = Level()
        tex = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
        hazard = lvl.trigger(TRIGGER_HAZARD, 0, 0)
        lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tex)
        flat = lambda x, y: 0x1000  # noqa: E731
        lvl.surface(4 * CELL, 6 * CELL, 5 * CELL, 7 * CELL, flat, tex, ground_code=hazard)
        up = [IDENTITY, translate(0, 0, 0x800)]
        for k in range(movers):
            y = (8 + 2 * k) * CELL
            with lvl.moving(up, [(0, 1, 8), (1, 0, 8)]):
                lvl.floor(6 * CELL, y, 7 * CELL, y + CELL, 0x1000, tex)
                lvl.surface(7 * CELL, y, 8 * CELL, y + CELL, flat, tex, ground_code=hazard)
        lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
        return level.decode(level.encode(lvl.build().slot))

    slot = build(1)
    (morph,) = slot.archive.anims["collision_morphs"]
    assert isinstance(morph, archive.CollisionMorph)
    tris = slot.bundle.collision.tris
    run = tris[morph.first_tri :][: len(morph.keys[0])]
    assert [v for v, _ in morph.keys[0]] == [t.verts for t in run]
    assert {t.ground_code is None for t in run} == {True, False}
    with pytest.raises(FormatError, match="2 moving objects mix"):
        build(2)


def test_animated_texture_delay_fits_its_byte() -> None:
    frames = [checker((200, 0, 0), (0, 0, 200)), checker((0, 200, 0), (0, 0, 0))]
    Level().animated_texture(frames, delay=63)
    with pytest.raises(FormatError, match="delay 64"):
        Level().animated_texture(frames, delay=64)


def test_texture_budget_names_its_users() -> None:
    imp = import_gltf(level_doc().gltf())
    for _ in range(130):
        imp.level.texture(geom_textures.checker((1, 2, 3), (4, 5, 6)))
    # a detail face's texture index is 7 bits
    with pytest.raises(FormatError, match=r"131 world textures, at most 128"):
        imp.level.build()


def test_too_many_lossless_chunks_fall_back_to_simplified_ones() -> None:
    # 6000 unshared triangles in one group: some 285 lossless chunks (64
    # vertices each), so the far meshes are simplified instead
    faces = [
        geom_chunks.Face(((x, y, 0), (x + 64, y, 0), (x, y + 64, 0)), [(128, 128, 128)] * 3)
        for x in range(0, 75 * 128, 128)
        for y in range(0, 80 * 128, 128)
    ]
    chunks, _, _ = Level().split_chunks(faces, [(0, -1)] * len(faces))
    assert len(chunks) <= geom_chunks.MAX_CHUNKS
    assert sum(len(c.detail.faces) for c in chunks) == len(faces)


def test_a_held_segment_loops_until_branched() -> None:
    from indigo.builder import motion_steps

    steps = motion_steps([(0, 0, 1), (0, 1, 4), (1, 1, 1), (1, 0, 4)], frozenset({0}),
                         frozenset({2}))  # fmt: skip
    hold = next(k for k, s in enumerate(steps) if s.key_a == s.key_b == 1)
    assert (steps[hold].next, steps[hold].alt) == (hold, hold + 1)
    assert steps[0].ctl == 2 and steps[-1].next == steps[-1].alt == 0


def test_activation_groups_become_the_pickup_lists() -> None:
    def level_with(*groups: int) -> Level:
        lvl = Level()
        tile = lvl.texture(checker((200, 0, 0), (0, 0, 200)))
        lvl.floor(4 * CELL, 4 * CELL, 6 * CELL, 6 * CELL, 0x1000, tile)
        lvl.spawn_on(5 * CELL, 5 * CELL, 0x1000)
        for g in groups:
            lvl.actor(1234, (1, 2, 3), bytes(4), group=g)
        return lvl

    arc = level.decode(level.encode(level_with(1, 0xFF, 0, 1).build().slot)).archive
    assert arc.pickup_lists == [[2], [0, 3]] and arc.pickup_table == [0, 1]
    with pytest.raises(FormatError, match=r"activation groups \[0, 2\]: number them 0..1"):
        level_with(0, 2).build()
    with pytest.raises(FormatError, match="group 32; 0..31 or 255"):
        level_with(0x20).build()


def test_a_flying_start_is_above_the_death_plane() -> None:
    """Measured where the player starts, FLIGHT_DROP below the spawn point."""
    plane = game.death_plane(15)
    lvl = Level(level_id=15)
    lvl.spawn_flying(0, 0, plane)
    assert lvl.spawn.pos[2] == plane + FLIGHT_DROP
    lvl._check_spawn()
    lvl.spawn_flying(0, 0, plane - 1)
    with pytest.raises(FormatError, match="the flying start is at z"):
        lvl._check_spawn()
