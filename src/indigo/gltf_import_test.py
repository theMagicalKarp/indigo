"""gltf_import: the level and model importer, on hand-written documents only."""

import base64
import math
import struct
from pathlib import Path

import pytest

from indigo import archive, gltf, level, mesh, model, png
from indigo.binio import FormatError
from indigo.builder import PLAYER_RADIUS, TRIGGER_CHARGE_HOLD, TRIGGER_HAZARD
from indigo.geom import collision as geom_collision
from indigo.geom import models as geom_models
from indigo.gltf_doc_test import Doc, actor_doc, box_doc, floor, level_doc
from indigo.gltf_import import (
    MAX_KEY_GAP,
    ORIGIN,
    SCALE,
    NoCustomProperties,
    Vec3,
    bake,
    import_gltf,
    key_times,
    split_tri,
    split_uv_tri,
)


def test_import_maps_axes_roles_and_materials() -> None:
    imp = import_gltf(level_doc().gltf())
    lvl = imp.level
    ox, oy, oz = ORIGIN
    # +90 degrees about glTF +Y turns +X to -Z, i.e. world +y: yaw a quarter turn
    assert lvl.spawn.pos == (ox, oy, oz + PLAYER_RADIUS) and lvl.spawn.yaw == 64
    assert imp.points["Mark"] == (ox, oy + 3 * SCALE, oz)  # glTF -Z is world +y
    (gem,) = lvl.actors
    assert gem.type == 85 and gem.pos == (ox + SCALE, oy + SCALE, oz)
    # ground + pool drawn and solid; pane drawn only; fence solid only. Each
    # square straddles the split grid's planes but fits whole: 2 triangles
    assert len(lvl.faces) == 2 + 2 + 2
    assert len(lvl.tris) == 2 + 2 + 2
    assert [t.type for t in lvl.triggers] == [TRIGGER_HAZARD]
    pool = [t for t in lvl.tris if t.ground_code is not None]
    assert len(pool) == 2 and all(v[2] == oz + SCALE // 2 for t in pool for v in t.verts)
    assert sum(f.flags == 4 for f in lvl.faces) == 2  # the double-sided pane
    # floors face up: clockwise seen from above, as the disc's
    for t in lvl.tris:
        a, b, c = t.verts
        n = geom_collision._cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])
        assert n[2] < 0
    slot = level.decode(level.encode(lvl.build().slot))
    assert len(slot.bundle.collision.tris) == 6


def test_integer_flags_read_as_booleans() -> None:
    doc = Doc()
    doc.d["materials"] = [{"name": "Glass", "extras": {"indigo_collide": 0, "indigo_render": 1}}]
    doc.node(name="Pane", mesh=floor(doc, 0.5, material=0))
    doc.node(name="spawn")
    lvl = import_gltf(doc.gltf()).level
    assert len(lvl.faces) == 2 and not lvl.tris  # drawn whole: it fits a chunk


def test_import_needs_a_spawn() -> None:
    doc = Doc()
    doc.node(name="Ground", mesh=floor(doc, 1.0), extras={"indigo": "render"})
    with pytest.raises(FormatError, match="spawn"):
        import_gltf(doc.gltf())


def test_import_needs_custom_properties() -> None:
    doc = Doc()
    doc.node(name="Ground", mesh=floor(doc, 1.0))
    doc.node(name="spawn")
    with pytest.raises(NoCustomProperties, match="Custom Properties"):
        import_gltf(doc.gltf())


def test_big_triangles_split_to_collision_limits() -> None:
    tri = ((0, 0, 0), (20 * 4096, 0, 0), (0, 9 * 4096, 3 * 4096))
    pieces = split_tri(tri)
    assert len(pieces) > 1
    for p in pieces:
        geom_collision.make_tri(p)  # within the format's spans
    area = sum(
        math.dist((0, 0, 0), geom_collision._cross(
            [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]))
        for a, b, c in pieces
    )  # fmt: skip
    a, b, c = tri
    whole = math.dist(
        (0, 0, 0),
        geom_collision._cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]),
    )
    assert area == pytest.approx(whole, rel=1e-3)


def test_animated_object_becomes_a_mover() -> None:
    doc = level_doc()
    lift = doc.node(name="Lift", mesh=floor(doc, 0.5), translation=[-2, 0, 0])
    times = doc.acc("SCALAR", [0.0, 1.0, 2.0])
    ys = doc.acc("VEC3", [(-2, 0, 0), (-2, 1, 0), (-2, 0, 0)])
    doc.d["animations"] = [
        {
            "name": "Rise",
            "samplers": [{"input": times, "output": ys}],
            "channels": [{"sampler": 0, "target": {"node": lift, "path": "translation"}}],
        }
    ]
    g = doc.gltf()
    assert key_times(g.animations[0]) == pytest.approx([k * MAX_KEY_GAP for k in range(9)])
    lvl = import_gltf(g).level
    (mv,) = lvl.movers
    assert len(mv.keys) == 9 and len(mv.tris) == 2
    assert mv.keys[4][2][3] == pytest.approx(SCALE)  # 1 s in: 1 m up
    slot = level.decode(level.encode(lvl.build().slot))
    (morph,) = slot.archive.anims["collision_morphs"]
    assert isinstance(morph, archive.CollisionMorph)
    rest, top = morph.keys[0], morph.keys[4]
    assert all(b[2] - a[2] == SCALE for (ta, _), (tb, _) in zip(rest, top, strict=True)
               for a, b in zip(ta, tb, strict=True))  # fmt: skip
    assert morph.steps[-1].next == 0


def test_split_triangles_share_their_cuts() -> None:
    # a big triangle and a small one sharing an edge that crosses a grid plane:
    # both cut it at the same point, so neither has a corner mid-edge of the other
    a, b = (1000, 1000, 0), (3000, 1500, 0)
    big = split_tri((a, b, (1500, 20000, 7000)))
    small = split_tri((b, a, (2000, 500, 0)))

    def on_edge(pieces: list[tuple[Vec3, Vec3, Vec3]]) -> set[Vec3]:
        # within rounding of the line through a and b (y = 1000 + (x - 1000) / 4)
        return {v for p in pieces for v in p if v[2] == 0 and abs(4 * v[1] - v[0] - 3000) <= 4}

    assert on_edge(big) == on_edge(small) and len(on_edge(big)) == 3


def test_split_triangles_carry_their_uvs() -> None:
    tri = ((0, 0, 0), (0x3000, 0, 0), (0, 0x2000, 0))  # too wide for one collision triangle
    pieces = split_uv_tri(tri, ((0.0, 0.0), (3.0, 0.0), (0.0, 2.0)))
    assert len(pieces) > 1 and [p for p, _ in pieces] == split_tri(tri)
    for piece, uvs in pieces:
        for (x, y, _), (u, v) in zip(piece, uvs, strict=True):
            assert (u, v) == pytest.approx((x / 0x1000, y / 0x1000), abs=1e-3)


def _full(verts: list[mesh.ActorVertex]) -> list[mesh.FullVertex]:
    assert all(isinstance(v, mesh.FullVertex) for v in verts)
    return [v for v in verts if isinstance(v, mesh.FullVertex)]


def _frame_verts(m: model.Model, f: model.ActorFrame) -> list[mesh.FullVertex]:
    b = m.blocks[f.verts]
    assert isinstance(b, model.ActorVerts)
    return _full(b.verts)


def _anim(m: model.Model, k: int) -> model.ActorAnim:
    a = m.blocks[m.anims[k] or 0]
    assert isinstance(a, model.ActorAnim)
    return a


def _faces(m: model.Model) -> list[mesh.Face]:
    b = m.blocks[_anim(m, 0).faces]
    assert isinstance(b, model.FaceList)
    return b.faces


def _outward(faces: list[mesh.Face], verts: list[mesh.FullVertex]) -> list[bool]:
    """Per face: whether (v1 - v0) x (v2 - v0) points away from the centre, in
    the model's own (z-down) axes with the reader's quadrupled z."""
    pts = [(v.x, v.y, 4 * v.z) for v in verts]
    centre = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
    out = []
    for f in faces:
        a, b, c = (pts[i] for i in f.verts[:3])
        n = geom_collision._cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])
        mid = [(a[k] + b[k] + c[k]) / 3 - centre[k] for k in range(3)]
        out.append(sum(n[k] * mid[k] for k in range(3)) > 0)
    return out


def test_model_winding_and_axes_match_box_actor() -> None:
    imp = import_gltf(box_doc().gltf())
    m = imp.model("Box", [None])
    verts = _frame_verts(m, _anim(m, 0).frames[0])
    ref = geom_models.box_actor([1], (100, 100, 100), ((1, 1, 1), (2, 2, 2)), 100)
    rverts = _frame_verts(ref, _anim(ref, 0).frames[0])
    # box_actor's quads are in strip order: their first triangle has the quad's
    # winding, and the game winds triangles the other way (as the disc's models do)
    rfaces = [mesh.Face((f.verts[0], f.verts[1], f.verts[2]), (0, 0, 0)) for f in _faces(ref)]
    (quad,) = set(_outward(rfaces, rverts))
    assert _outward(_faces(m), verts) == [not quad] * len(_faces(m))
    # standing on its origin: z (down) from 0 to minus the height
    zs = sorted({v.z for v in verts})
    assert zs[-1] == 0 and zs[0] < 0


def test_model_frames_follow_the_animation() -> None:
    doc = box_doc()
    up = [(0.0, 1.0 if p[1] else 0.0, 0.0) for p in doc.gltf().meshes[0][1][0].positions]
    doc.d["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": doc.acc("VEC3", up)}]
    times = doc.acc("SCALAR", [0.0, 1.0])
    doc.d["animations"] = [
        {
            "name": "Grow",
            "samplers": [
                {"input": times, "output": doc.acc("SCALAR", [0.0, 1.0])},
                {"input": times, "output": doc.acc("VEC3", [(1, 1, 1), (3, 3, 3)])},
            ],
            "channels": [
                {"sampler": 0, "target": {"node": 0, "path": "weights"}},
                {"sampler": 1, "target": {"node": 0, "path": "scale"}},
            ],
        }
    ]
    m = import_gltf(doc.gltf()).model("Box", ["Grow", None], fps=4)
    grow, rest = _anim(m, 0), _anim(m, 1)
    assert len(grow.frames) == 4 and len(rest.frames) == 2

    def height(f: model.ActorFrame) -> int:
        return -min(v.z for v in _frame_verts(m, f)) * 4  # z down, quadrupled

    # the morph target grows the box from 1 m towards 2 m; the object's own
    # (scale) transform is not part of the model
    hs = [height(f) for f in grow.frames]
    assert hs == sorted(hs) and hs[0] == height(rest.frames[0])
    assert hs[2] == pytest.approx(1.5 * hs[0], abs=4)


def test_path_actor_with_scene_model() -> None:
    imp = import_gltf(actor_doc(model="Box", anims=" , ", path=["Walker", "P1"]).gltf())
    lvl = imp.level
    (walker,) = lvl.actors
    ox, oy, oz = ORIGIN
    assert walker.pos == (ox + SCALE, oy, oz)
    assert walker.bytes_["rot_z"] == 64 and walker.bytes_["update_dist"] == 96
    # the walker's state block points at its path: two nodes, Walker then P1
    nodes = struct.unpack_from("<B", lvl.heap, 24)[0]
    assert nodes == 2
    assert struct.unpack_from("<3i", lvl.heap, 24 + 8 + 16) == (ox + 2 * SCALE, oy, oz)
    assert len(lvl.models[114].anims) == 10  # padded to the path enemy's poses


def test_path_actor_errors() -> None:
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(actor_doc().gltf())
    with pytest.raises(FormatError, match="no object named 'Nowhere'"):
        import_gltf(actor_doc(path=["Nowhere"]).gltf())
    with pytest.raises(FormatError, match=r"unknown properties \['speed'\]"):
        import_gltf(actor_doc(path=["P1"], speed=3).gltf())


def test_actor_ignores_addon_property_groups() -> None:
    import_gltf(actor_doc(path=["P1"], poliigon_props={}).gltf())


def test_named_references() -> None:
    imp = import_gltf(actor_doc(path=["P1"]).gltf())
    ox, oy, oz = ORIGIN
    assert imp.coord("Ground.min", 0) == ox - 4 * SCALE
    assert imp.coord("Ground.max", 1) == oy + 4 * SCALE
    assert imp.coord("Ground.top", 2) == oz == imp.coord("Ground.bottom", 2)
    assert imp.coord("P1", 0) == ox + 2 * SCALE and imp.coord(123.4, 0) == 123
    with pytest.raises(FormatError, match="no mesh object"):
        imp.coord("P1.max", 0)


def test_level_overrides_engine_textures(tmp_path: Path) -> None:
    red = [(255, 0, 0)] * 16 * 16
    (tmp_path / "fire.png").write_bytes(png.encode(16, 16, red))
    doc = level_doc()
    doc.d["scenes"][0]["extras"] = {"indigo_tex_flame": "fire.png"}
    imp = import_gltf(doc.gltf(), base=tmp_path)
    assert imp.level.engine_textures == {"flame": tmp_path / "fire.png"}
    plain = import_gltf(level_doc().gltf()).level.build().slot.tim_pages
    assert imp.level.build().slot.tim_pages != plain
    doc.d["scenes"][0]["extras"] = {"indigo_tex_player": "fire.png"}
    with pytest.raises(FormatError, match="shared by every level"):
        import_gltf(doc.gltf(), base=tmp_path)
    doc.d["scenes"][0]["extras"] = {"indigo_tex_shadow": "missing.png"}
    with pytest.raises(FormatError, match="no file"):
        import_gltf(doc.gltf(), base=tmp_path)


def test_key_times_ignore_float32_jitter() -> None:
    # Blender writes key times as float32: 1/30 s steps land a hair off
    anim = gltf.Animation("Rise", [gltf.Channel(0, "translation", [0.0, 1.0000002], [], "LINEAR")])
    assert len(key_times(anim)) == 5


def _textured_box(uv: float = 1.0, images: int = 1) -> Doc:
    """``box_doc`` with UVs and a base-colour image per material (``images``
    materials, the faces split between them)."""
    doc = box_doc()
    prim = doc.d["meshes"][0]["primitives"][0]
    n = doc.d["accessors"][prim["attributes"]["POSITION"]]["count"]
    uvs = [((k % 2) * uv, (k // 2 % 2) * uv) for k in range(n)]
    prim["attributes"]["TEXCOORD_0"] = doc.acc("VEC2", uvs)
    red = png.encode(8, 8, [(200, 30, 30)] * 64)
    doc.d["images"] = []
    doc.d["textures"] = []
    doc.d["materials"] = []
    for k in range(images):
        doc.d["images"].append({"uri": "data:image/png;base64," + base64.b64encode(red).decode()})
        doc.d["textures"].append({"source": k})
        doc.d["materials"].append({"pbrMetallicRoughness": {"baseColorTexture": {"index": k}}})
    prim["material"] = 0
    if images > 1:
        second = dict(prim, material=1)
        doc.d["meshes"][0]["primitives"].append(second)
    return doc


def test_model_faces_take_uv_texels() -> None:
    g = _textured_box().gltf()
    baked = bake(g, g.node("Box"), [None], SCALE)
    assert baked.texture is not None and (baked.texture.w, baked.texture.h) == (8, 8)
    faces = [f for b in baked.model.blocks if isinstance(b, model.FaceList) for f in b.faces]
    assert all(f.flags & mesh.FACE_TEXTURED and f.texture for f in faces)
    texels = {uv for f in faces if f.texture for uv in f.texture.uvs}
    assert texels <= {(0, 0), (7, 0), (0, 7), (7, 7)} and len(texels) == 4


def test_model_texture_errors() -> None:
    g = _textured_box(uv=2.0).gltf()
    with pytest.raises(FormatError, match="outside 0..1"):
        bake(g, g.node("Box"), [None], SCALE)
    g = _textured_box(images=2).gltf()
    with pytest.raises(FormatError, match="one texture per model"):
        bake(g, g.node("Box"), [None], SCALE)


def test_level_packs_model_textures_and_points_faces() -> None:
    g = _textured_box().gltf()
    baked = bake(g, g.node("Box"), [None, None], SCALE)
    assert len(set(baked.model.anims)) == 2  # one header each, even for the same frames
    imp = import_gltf(level_doc().gltf())
    imp.level.add_model(114, baked.model, baked.texture)
    slot = imp.level.build().slot
    m = slot.data_ext.models[1].model
    assert isinstance(m, model.Model)
    faces = [f for b in m.blocks if isinstance(b, model.FaceList) for f in b.faces]
    tex = {(f.texture.clut, f.texture.tpage) for f in faces if f.texture}
    assert len(tex) == 1
    ((clut, tpage),) = tex
    assert tpage & 0xF >= 8  # an absolute VRAM column (x / 64), as the disc's models
    with pytest.raises(FormatError, match="share one animation header"):
        imp.level.add_model(115, model.Model(b"", [None] * 8, [3, 3], 0, []))


def chest_doc(level: int = 11, **chests: dict) -> Doc:
    """A floor, a spawn point and an actor per keyword: its extras."""
    doc = Doc()
    doc.d["scenes"][0]["extras"] = {"indigo_level": level}
    doc.node(name="Ground", mesh=floor(doc, 4.0))
    doc.node(name="Spawn")
    for x, (name, extras) in enumerate(chests.items()):
        doc.node(name=name, translation=[x, 0, 0], extras={"indigo": "actor", **extras})
    return doc


def test_objects_take_their_kinds_models_and_spawns() -> None:
    doc = chest_doc(Key={"type": 173}, Chest={"type": 174}, Life={"type": 421})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    key, chest, life = lvl.actors
    assert imp.actors == {"Key": 0, "Chest": 1, "Life": 2}
    # the locked chest's state starts with its key's index in the actor list
    assert struct.unpack_from("<i", lvl.heap, chest.state)[0] == 0
    assert chest.bytes_["drop_kind"] == 87 and life.bytes_["drop_kind"] == 14
    assert all(a.bytes_["render_list"] == 0x20 for a in (key, chest, life))
    # each chest's model and the models of what it spawns; the key's is resident
    assert set(lvl.models) == {174, 309, 310, 311, 421, 422, 423, 424, 425, 14}
    assert len(lvl.models[421].anims) == 2
    # the life chest's rider has no collision, so hits reach the chest
    assert lvl.models[422].collision == [None] * 8


def test_locked_chest_key_errors() -> None:
    two = chest_doc(KeyA={"type": 173}, KeyB={"type": 173}, Chest={"type": 174})
    with pytest.raises(FormatError, match="2 actors of type 173; name one"):
        import_gltf(two.gltf())
    import_gltf(chest_doc(KeyA={"type": 173}, KeyB={"type": 173},
                          Chest={"type": 174, "key": "KeyB"}).gltf())  # fmt: skip
    wrong = chest_doc(Life={"type": 421}, Chest={"type": 174, "key": "Life"})
    with pytest.raises(FormatError, match="'Life' is type 421, not 173"):
        import_gltf(wrong.gltf())


def test_actor_type_needs_a_host_that_runs_it() -> None:
    with pytest.raises(FormatError, match="level 10's overlay does not run a metal chest"):
        import_gltf(chest_doc(10, Chest={"type": 195}).gltf())


def test_booster_ground_by_name() -> None:
    doc = Doc()
    doc.d["materials"] = [{"name": "Booster.001"}]
    doc.node(name="Ramp", mesh=floor(doc, 0.5, material=0))
    doc.node(name="Start", extras={"indigo": "spawn"})
    lvl = import_gltf(doc.gltf()).level
    assert [(t.type, t.data) for t in lvl.triggers] == [(TRIGGER_CHARGE_HOLD, [])]
    assert all(t.ground_code == 0 for t in lvl.tris)


def test_model_vertex_limit() -> None:
    doc = Doc()
    n = 86  # 258 vertices
    pos = [(i, j, 0) for i in range(n) for j in range(3)]
    tris = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(n)]
    doc.node(name="Big", mesh=doc.mesh(pos, tris))
    g = doc.gltf()
    with pytest.raises(FormatError, match="258 vertices; at most 255"):
        bake(g, g.node("Big"), [None], SCALE)


def test_objects_name_their_vis_zones() -> None:
    doc = level_doc()
    doc.node(name="RoomA", mesh=floor(doc, 0.5), extras={"indigo_zone": 0, "indigo_sees": [0, 1]})
    doc.node(name="RoomB", mesh=floor(doc, 0.5), translation=[4, 0, 0], extras={"indigo_zone": 1})
    lvl = import_gltf(doc.gltf()).level
    assert lvl.zone_sees == {0: [0, 1], 1: [1]}
    assert sorted({t.vis_zone for t in lvl.tris}) == [0, 1]
    _, vis, _ = lvl.split_chunks()
    assert len(vis.zones) == 2 and set(vis.zones[1]) < set(vis.zones[0])


def test_scene_model_beats_a_spawned_default_in_any_order() -> None:
    chest, prize = {"type": 421}, {"type": 14, "model": "Box"}

    def life_doc(prize_first: bool) -> Doc:
        doc = (
            chest_doc(Prize=prize, Chest=chest)
            if prize_first
            else chest_doc(Chest=chest, Prize=prize)
        )
        mesh = doc.mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
        doc.node(name="Box", mesh=mesh, extras={"indigo": "model"})
        return doc

    first = import_gltf(life_doc(True).gltf()).level.models[14]
    second = import_gltf(life_doc(False).gltf()).level.models[14]
    default = import_gltf(chest_doc(Chest={"type": 421}).gltf()).level.models[14]
    assert first == second != default


def test_locked_chest_state_and_key_conflict() -> None:
    doc = chest_doc(Key={"type": 173}, Chest={"type": 174, "key": "Key", "state": "00"})
    with pytest.raises(FormatError, match="state sets the key; drop one"):
        import_gltf(doc.gltf())


def test_cut_triangles_cut_their_neighbours_shared_edges() -> None:
    # a triangle too wide for a chunk, and a small one across an edge that
    # crosses a grid plane: both are cut there, so no corner lands mid-edge
    doc = Doc()
    pos = [(0, 0, 0), (40, 0, 0), (1, 0, 4), (-3, 0, 2)]
    doc.node(name="Ground", mesh=doc.mesh(pos, [(0, 2, 1), (0, 3, 2)]))
    doc.node(name="Spawn", extras={"indigo": "spawn"})
    faces = import_gltf(doc.gltf()).level.faces
    corners = {v for f in faces for v in f.verts}
    for f in faces:
        for a, b in zip(f.verts, [*f.verts[1:], f.verts[0]], strict=True):
            for v in corners - {a, b}:
                cross = geom_collision._cross(
                    [b[k] - a[k] for k in range(3)], [v[k] - a[k] for k in range(3)]
                )
                inside = all(min(a[k], b[k]) <= v[k] <= max(a[k], b[k]) for k in range(3))
                assert not (inside and not any(cross)), f"{v} mid-edge of {a}-{b}"
