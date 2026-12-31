"""gltf_import: the level and model importer, on hand-written documents only."""

import base64
import math
import shutil
import struct
from dataclasses import replace
from pathlib import Path

import pytest

from indigo import archive, game, gltf, gltf_import, level, mesh, model, model_assets, png
from indigo.binio import FormatError
from indigo.builder import PLAYER_RADIUS, TRIGGER_CHARGE_HOLD, TRIGGER_HAZARD
from indigo.conventions import PIT_DEPTH
from indigo.geom import collision as geom_collision
from indigo.geom import models as geom_models
from indigo.gltf_doc_test import Doc, actor_doc, box_doc, floor, level_doc, sphere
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
    (m,) = [s.model for s in slot.data_ext.models if s.mesh_slot == 114]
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
    # the locked chest is tinted: on the secondary list
    assert [a.bytes_["render_list"] for a in (key, chest, life)] == [0x20, 0x90, 0x20]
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


def portal_doc(**extras) -> Doc:
    """A 2 m square portal standing on the ground, facing glTF +X (world +x)."""
    doc = Doc()
    doc.node(name="Ground", mesh=floor(doc, 4.0))
    doc.node(name="Spawn")
    # counter-clockwise seen from +X: y up, -z (world +y) to the left
    pos = [(2, 0, 1), (2, 0, -1), (2, 2, -1), (2, 2, 1)]
    doc.node(name="Gate", mesh=doc.mesh(pos, [(0, 1, 2), (0, 2, 3)]),
             extras={"indigo": "portal", **extras})  # fmt: skip
    return doc


def test_portal_ring_normal_and_guide() -> None:
    imp = import_gltf(portal_doc(level=11, sky=[10, 20, 30]).gltf())
    lvl = imp.level
    ox, oy, oz = ORIGIN
    (portal,) = lvl.portals
    assert portal.level_id == 11 and portal.normal == (4096, 0, 0)
    assert sorted(portal.points) == sorted(
        (ox + 2 * SCALE, oy + y * SCALE, oz + z * SCALE) for y in (-1, 1) for z in (0, 2)
    )
    assert portal.sky.color == 30 << 16 | 20 << 8 | 10
    # the guide flies in from the front (+x) to the back, through the middle
    (guide,) = lvl.actors
    path = lvl.heap[guide.state + 0x1C + 8 :]
    front, back = struct.unpack_from("<3i4x3i", path)[:3], struct.unpack_from("<3i4x3i", path)[3:]
    assert front == (ox + 2 * SCALE + 0x800, oy, oz + SCALE)
    assert back == (ox + 2 * SCALE - 0x800, oy, oz + SCALE)
    # the opening: drawn double-sided, solid both ways, in the portal's region
    code = len(lvl.triggers) - 1
    gate = [t for t in lvl.tris if t.ground_code == code]
    assert len(gate) == 4 and sum(f.flags == 4 for f in lvl.faces) == 2


def test_portal_errors() -> None:
    with pytest.raises(FormatError, match="needs a level"):
        import_gltf(portal_doc().gltf())
    with pytest.raises(FormatError, match="not another level id"):
        import_gltf(portal_doc(level=10).gltf())
    doc = Doc()
    doc.node(name="Ground", mesh=floor(doc, 4.0))
    doc.node(name="Spawn")
    doc.node(name="Gate", mesh=floor(doc, 0.5), extras={"indigo": "portal", "level": 11})
    doc.node(name="Gate2", mesh=floor(doc, 0.5, y=2.0, material=None),
             extras={"indigo": "portal", "level": 12}, translation=[3, 0, 0])  # fmt: skip
    import_gltf(doc.gltf())  # flat ones work too
    box = box_doc()
    box.d["nodes"][0]["extras"] = {"indigo": "portal", "level": 11}
    with pytest.raises(FormatError, match="no outline"):
        import_gltf(box.gltf())


def test_every_level_carries_the_engine_spawned_models() -> None:
    from indigo.actor_kinds import ENGINE_MODELS

    slot = import_gltf(level_doc().gltf()).level.build().slot
    assert set(ENGINE_MODELS) <= {m.mesh_slot for m in slot.data_ext.models}


def test_exit_sits_below_its_empty_and_draws_its_whirl() -> None:
    from indigo.actor_kinds import EXIT_SINK

    imp = import_gltf(chest_doc(Exit={"type": 9}).gltf())
    (exit_,) = imp.level.actors
    assert exit_.pos == (ORIGIN[0], ORIGIN[1], ORIGIN[2] - EXIT_SINK)
    assert exit_.type == 9 and 9 in imp.level.models
    with pytest.raises(FormatError, match="does not run an exit whirlwind"):
        import_gltf(chest_doc(10, Exit={"type": 9}).gltf())


def test_egg_thief_stands_or_flees_round_its_path() -> None:
    from indigo.actor_kinds import THIEF_FLEE, THIEF_STAND, THIEF_STATE

    doc = chest_doc(Stand={"type": 33}, Flee={"type": 33, "path": "Stand, Spawn"})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    stand, flee = lvl.actors
    assert THIEF_STATE == 0x5C  # sizeof(ThiefState), not the loot thief's
    assert struct.unpack_from("<3i", lvl.heap, stand.state) == (0, 0, THIEF_STAND)
    path, egg, mode = struct.unpack_from("<3i", lvl.heap, flee.state)
    assert mode == THIEF_FLEE and egg == 0
    assert path == flee.state + THIEF_STATE  # relocated at load: points at its PathData
    count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, flee.state + THIEF_STATE)
    assert (count, cur, step) == (2, 0, 1)
    assert stand.bytes_["drop_kind"] == 34  # not 255: it carries an egg
    # attach point 0 (the egg) leads every frame's vertices
    m = lvl.models[33]
    assert len(m.anims) == 5


def test_wandering_critters_start_home_facing_their_way() -> None:
    yaw = [0, math.sin(math.pi / 4), 0, math.cos(math.pi / 4)]  # +X turned to world +y
    doc = chest_doc(12, Hopper={"type": 412})
    doc.d["nodes"][-1]["rotation"] = yaw
    lvl = import_gltf(doc.gltf()).level
    (hopper,) = lvl.actors
    home = struct.unpack_from("<2i", lvl.heap, hopper.state)
    assert home == hopper.pos[:2] and lvl.heap[hopper.state + 0x18] == 64
    assert len(lvl.models[412].anims) == 3  # the critter asset's Walk, Rest, Knocked


def test_naming_a_kinds_own_model_keeps_its_anim_order() -> None:
    plain = import_gltf(chest_doc(12, Hopper={"type": 412}).gltf()).level
    named = chest_doc(12, Hopper={"type": 412, "model": "actors/critter"})
    lvl = import_gltf(named.gltf()).level
    assert lvl.models[412] == plain.models[412]  # Walk, Rest, Knocked


def test_model_attach_points_lead_the_vertices() -> None:
    g = box_doc()
    g.node(name="Hold", translation=[0, 2, 0])  # 2 m up: model z is down
    gl = g.gltf()
    baked = bake(gl, gl.node("Box"), [None], SCALE, attach=[gl.node("Hold")])
    plain = bake(gl, gl.node("Box"), [None], SCALE)
    verts = [b for b in baked.model.blocks if isinstance(b, model.ActorVerts)][0].verts
    first = [b for b in plain.model.blocks if isinstance(b, model.ActorVerts)][0].verts
    assert len(verts) == len(first) + 1
    faces = [f for b in baked.model.blocks if isinstance(b, model.FaceList) for f in b.faces]
    assert min(i for f in faces for i in f.verts) == 1  # no face uses the attach point


def test_default_origin_keeps_the_floor_above_the_hosts_death_plane() -> None:
    ox, oy, oz = ORIGIN
    assert import_gltf(chest_doc(11).gltf()).level.spawn.pos == (ox, oy, oz + PLAYER_RADIUS)
    lvl = import_gltf(chest_doc(54).gltf()).level
    assert lvl.spawn.pos[2] - PLAYER_RADIUS == game.death_plane(54) + PIT_DEPTH
    lvl.build()
    # an explicit origin is taken as is, and the builder refuses one too low
    doc = chest_doc(54)
    doc.d["scenes"][0]["extras"]["indigo_origin"] = list(ORIGIN)
    with pytest.raises(FormatError, match="below host level 54's death plane"):
        import_gltf(doc.gltf()).level.build()


@pytest.mark.parametrize("level_id", [9, 16, 65, 70])
def test_an_unknown_host_level_is_refused(level_id: int) -> None:
    with pytest.raises(FormatError, match=f"no level {level_id}"):
        import_gltf(chest_doc(11).gltf(), level_id)


def test_whirlwind_lifts_as_high_and_wide_as_its_properties_say() -> None:
    from indigo.actor_kinds import WHIRL_HEIGHT, WHIRL_RADIUS

    doc = chest_doc(Plain={"type": 300}, Tall={"type": 300, "height": 0x3000, "radius": 0x600})
    lvl = import_gltf(doc.gltf()).level
    plain, tall = lvl.actors
    words = [struct.unpack_from("<5i", lvl.heap, a.state) for a in (plain, tall)]
    assert words == [(WHIRL_HEIGHT, WHIRL_RADIUS, 0, 0, -1), (0x3000, 0x600, 0, 0, -1)]
    # no model: nothing to animate or cull by
    assert 300 not in lvl.models and plain.bytes_["frame_rate"] == 0
    assert plain.pos == (ORIGIN[0], ORIGIN[1], ORIGIN[2])


def test_whirlwind_errors() -> None:
    with pytest.raises(FormatError, match="height 0x800; at least 0xd65"):
        import_gltf(chest_doc(Whirl={"type": 300, "height": 0x800}).gltf())
    with pytest.raises(FormatError, match="state sets the radius"):
        import_gltf(chest_doc(Whirl={"type": 300, "radius": 1, "state": "00"}).gltf())
    with pytest.raises(FormatError, match="does not run a whirlwind"):
        import_gltf(chest_doc(12, Whirl={"type": 300}).gltf())


def _ground_doc(level: int, material: dict) -> Doc:
    doc = chest_doc(level)
    doc.d["materials"] = [material]
    doc.node(name="Wall", mesh=floor(doc, 0.5, y=1.0, material=0))
    return doc


def test_rebound_ground_carries_its_puff() -> None:
    from indigo.builder import TRIGGER_REBOUND

    lvl = import_gltf(_ground_doc(11, {"name": "ReboundStone"}).gltf()).level
    assert [(t.type, t.data) for t in lvl.triggers] == [(TRIGGER_REBOUND, [])]
    assert 234 in lvl.models  # the puff the ground spawns
    with pytest.raises(FormatError, match="rebound ground does not work in level 12"):
        import_gltf(_ground_doc(12, {"name": "ReboundStone"}).gltf())
    with pytest.raises(FormatError, match="takes no data"):
        bad = {"name": "Wall", "extras": {"indigo_ground": "rebound", "indigo_trigger_data": [1]}}
        import_gltf(_ground_doc(11, bad).gltf())


def test_damage_ground_names_a_trigger_slot() -> None:
    from indigo.builder import TRIGGER_DAMAGE

    mat = {"name": "Floor", "extras": {"indigo_ground": "damage", "indigo_trigger_data": [3]}}
    lvl = import_gltf(_ground_doc(40, mat).gltf()).level
    assert [(t.type, t.data) for t in lvl.triggers] == [(TRIGGER_DAMAGE, [3])]
    mat["extras"]["indigo_trigger_data"] = [10]
    with pytest.raises(FormatError, match="slot 0..9"):
        import_gltf(_ground_doc(40, mat).gltf())


def test_every_particle_effect_has_a_whole_texture() -> None:
    from indigo.builder import EMIT_EFFECTS
    from indigo.textures import _pair

    slot = import_gltf(level_doc().gltf()).level.build().slot
    emits = slot.bundle.emit_textures
    assert [e.effect_id for e in emits] == list(range(EMIT_EFFECTS))
    (frame,) = {tuple(e.frames) for e in emits}
    p = _pair(*frame[0])
    assert (p.u1 - p.u0, p.v1 - p.v0) == (31, 31)  # the whole 32 x 32, not a world record's row


def test_damage_ground_is_never_implied_by_a_name() -> None:
    lvl = import_gltf(_ground_doc(40, {"name": "DamagedStone"}).gltf()).level
    assert lvl.triggers == []


def test_breakables_carry_their_models_and_what_they_burst_into() -> None:
    doc = chest_doc(53, Rock={"type": 401}, Boulder={"type": 312}, Wall={"type": 136})
    lvl = import_gltf(doc.gltf()).level
    rock, boulder, wall = lvl.actors
    assert rock.bytes_["drop_kind"] == boulder.bytes_["drop_kind"] == 85  # gem 5
    # the rock's sparkle shards, the boulder's debris, the wall's parts and rubble
    assert set(lvl.models) == {401, 309, 310, 311, 312, 151, 152, 153, 136, 132, 133}
    assert len(lvl.models[136].anims) == len(lvl.models[133].anims) == 2  # plain, armored
    assert lvl.models[136].collision == [None] * 8  # its parts take the hits
    assert lvl.models[132].collision[0] is not None
    # the wall stands above its empty, so its parts' spheres reach the floor
    assert wall.pos[2] == boulder.pos[2] + 0x19A


def test_a_breakable_wall_may_be_armored() -> None:
    doc = chest_doc(53, Plain={"type": 136}, Armored={"type": 136, "armored": 1})
    lvl = import_gltf(doc.gltf()).level
    kinds = [struct.unpack_from("<i", lvl.heap, a.state + 0x10)[0] for a in lvl.actors]
    assert kinds == [0, 1]  # BreakableWallState.kind
    with pytest.raises(FormatError, match="armored 0x2; at most 0x1"):
        import_gltf(chest_doc(53, Wall={"type": 136, "armored": 2}).gltf())


def test_breakables_need_their_host_levels() -> None:
    lvl = import_gltf(chest_doc(20, Urn={"type": 146}, Rock={"type": 401}).gltf()).level
    assert len(lvl.models[146].anims) == 3  # idle, wobble, break
    with pytest.raises(FormatError, match="does not run a breakable prop"):
        import_gltf(chest_doc(53, Urn={"type": 146}).gltf())
    with pytest.raises(FormatError, match="does not run a breakable wall"):
        import_gltf(chest_doc(20, Wall={"type": 136}).gltf())
    with pytest.raises(FormatError, match="does not run a cracking boulder"):
        import_gltf(chest_doc(20, Boulder={"type": 312}).gltf())


def _driven_doc(level: int, seconds: float = 1.0, /, **actors: dict) -> Doc:
    """``chest_doc`` with a gate an animation raises 1 m over ``seconds``, and a
    second, undriven, animation spinning a fan."""
    doc = chest_doc(level, **actors)
    gate = doc.node(name="Gate", mesh=floor(doc, 0.5), translation=[0, 0, -3])
    fan = doc.node(name="Fan", mesh=floor(doc, 0.5), translation=[0, 0, 3])
    times = doc.acc("SCALAR", [0.0, seconds])
    up = doc.acc("VEC3", [(0, 0, -3), (0, 1, -3)])
    over = doc.acc("VEC3", [(0, 0, 3), (1, 0, 3)])
    doc.d["animations"] = [
        {
            "name": name,
            "samplers": [{"input": times, "output": out}],
            "channels": [{"sampler": 0, "target": {"node": node, "path": "translation"}}],
        }
        for name, node, out in (("Slide", fan, over), ("Raise", gate, up))
    ]
    return doc


def _mover(lvl, tag: int):
    (mv,) = [m for m in lvl.movers if m.tag == tag]
    return mv


def test_a_flame_trigger_starts_the_animation_it_drives_once() -> None:
    doc = _driven_doc(12, Torch={"type": 157, "drives": "Gate"}, Pole={"type": 129})
    lvl = import_gltf(doc.gltf()).level
    torch, pole = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, torch.state)[0] == 2  # Raise: 1 + its index
    assert {129, 157} <= set(lvl.models) and len(lvl.models[157].anims) == 3
    gate, fan = _mover(lvl, 2), _mover(lvl, 1)
    assert fan.halts == frozenset() and fan.head().flags == 0  # undriven: loops
    assert gate.head().flags == 2  # halted at its first pose
    steps = gate.steps()
    halted = [k for k, s in enumerate(steps) if s.ctl & 2]
    assert halted == [0, len(steps) - 1]  # then halts at its last
    assert steps[-1].key_a == steps[-1].key_b == len(gate.keys) - 1
    slot = level.decode(level.encode(lvl.build().slot))
    heads = {a.head.tag: a.head.flags for a in slot.archive.anims["collision_morphs"]}
    assert heads == {1: 0, 2: 2}


def test_a_flame_switch_plays_its_animation_there_and_back() -> None:
    doc = _driven_doc(62, Lever={"type": 171, "drives": "Gate"})
    lvl = import_gltf(doc.gltf()).level
    gate = _mover(lvl, 0)  # FCSWITCH_CHUNK, whatever the animation's index
    steps = gate.steps()
    halted = [k for k, s in enumerate(steps) if s.ctl & 2]
    assert len(halted) == 2 and steps[halted[1]].key_a == len(gate.keys) - 1
    assert steps[-1].key_a == 1 and steps[-1].key_b == 0  # back towards the first key


def test_driving_needs_an_animated_object() -> None:
    with pytest.raises(FormatError, match="name an animated object"):
        import_gltf(_driven_doc(12, Torch={"type": 157}).gltf())
    with pytest.raises(FormatError, match="no animation moves 'Ground'"):
        import_gltf(_driven_doc(12, Torch={"type": 157, "drives": "Ground"}).gltf())
    with pytest.raises(FormatError, match="does not run a flame switch"):
        import_gltf(_driven_doc(12, Lever={"type": 171, "drives": "Gate"}).gltf())


def test_pressure_switches_cue_their_sequenced_prop() -> None:
    pads = {f"Pad{k}": {"type": 18} for k in range(5)}
    prop = {"type": 350, "drives": "Gate"}
    doc = _driven_doc(10, 2.0, Door=prop, **pads)
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    door, *switches = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, door.state)[0] == 2
    cues = [struct.unpack_from("<2i", lvl.heap, a.state) for a in switches]
    assert cues == [(bit, imp.actors["Door"]) for bit in range(5)]  # (shift, idx)
    assert 350 not in lvl.models and 18 in lvl.models
    # with the hub's flight visited the code sets step 0x77: the next is the far end's halt
    gate = _mover(lvl, 2)
    steps = gate.steps()
    assert [k for k, s in enumerate(steps) if s.ctl & 2] == [0, 0x78] and steps[0x77].next == 0x78
    assert steps[0x78].key_a == steps[0x78].key_b == len(gate.keys) - 1
    with pytest.raises(FormatError, match="wants it there in 119 steps"):
        import_gltf(_driven_doc(10, Door=prop).gltf())  # 1 s is too short
    del pads["Pad4"]
    with pytest.raises(FormatError, match="4 pressure switches cue 'Door'"):
        import_gltf(_driven_doc(10, 2.0, Door=prop, **pads).gltf())


def test_a_war_drum_sets_its_slot_and_holds_the_animation_it_drives() -> None:
    drum = {"type": 461, "drives": "Gate", "slot": 3, "wait": 90, "reload": 200}
    lvl = import_gltf(_driven_doc(41, Drum=drum).gltf()).level
    (actor,) = lvl.actors
    st = struct.unpack_from("<10i", lvl.heap, actor.state)  # WarDrumState
    assert (st[0], st[1], st[8]) == (3, 90, 200)  # chunkAnim (= slot), wait, reload
    assert len(lvl.models[461].anims) == 4
    gate = _mover(lvl, 3)  # the slot is its id
    steps = gate.steps()
    assert gate.head().flags == 2 and [k for k, s in enumerate(steps) if s.ctl & 2] == [0]
    (hold,) = [k for k, s in enumerate(steps) if s.next == k]  # loops until branched
    assert steps[hold].key_a == steps[hold].key_b == len(gate.keys) - 1
    assert steps[hold].alt == hold + 1
    assert all(s.alt == s.next for k, s in enumerate(steps) if k != hold)
    assert steps[-1].key_b == 0 and steps[-1].next == 0  # back down, then halted


def _glow_doc(node: str, **extras) -> Doc:
    doc = _driven_doc(12, Torch={"type": 157, "drives": "Gate"})
    (n,) = [n for n in doc.d["nodes"] if n["name"] == node]
    n["extras"] = {"indigo_glow": [250, 100, 0], **extras}
    return doc


def _colour_keys(lvl) -> dict[str, list]:
    anims = level.decode(level.encode(lvl.build().slot)).archive.anims
    return {k: [a for a in anims[k] if a.head.tag == 2] for k in ("detail_colors", "lod_colors")}


def test_a_moving_mesh_glows_the_farther_it_is_from_its_first_key() -> None:
    lvl = import_gltf(_glow_doc("Gate").gltf()).level
    gate = _mover(lvl, 2)
    weights = gate.weights()
    assert weights[0] == 0 and weights[-1] == 1 and weights == sorted(weights)
    keys = [(kind, a) for kind, anims in _colour_keys(lvl).items() for a in anims]
    assert {kind for kind, _ in keys} == {"detail_colors", "lod_colors"}
    for kind, a in keys:
        assert a.steps == gate.steps() and a.head.flags == 2, kind  # halted with the gate
        stride = 2 if kind == "detail_colors" else 1  # near and far colours, in pairs
        first, last = a.keys[0][::stride], a.keys[-1][::stride]
        assert [c[3] for c in first] == [0] + [1] * (len(first) - 1)  # steps between colours
        assert len({c[:3] for c in last}) == 1 and last[0][:3] != first[0][:3]
        if kind == "detail_colors":
            assert last[0][:3] == (250, 100, 0)
            assert all(c[3] == 0 for c in a.keys[0][1::2])
    assert gate.tris  # it still moves


@pytest.mark.parametrize(("node", "source"), [("Ground", "Gate"), ("Gate", "Gate")])
def test_a_mesh_that_only_glows_stays_put(node: str, source: str) -> None:
    lvl = import_gltf(_glow_doc(node, indigo_glow_with=source).gltf()).level
    (mv,) = [m for m in lvl.movers if m.still]
    assert mv.tag == 2 and mv.weights()[-1] == 1 and not mv.tris
    assert all(_colour_keys(lvl).values())
    anims = lvl.build().slot.archive.anims
    moved = [a for a in anims["detail_verts"] if a.head.tag == 2]
    assert bool(moved) == (node != source)  # the gate moves only when it is another's source


def test_a_glow_needs_an_animation() -> None:
    with pytest.raises(FormatError, match="it does not move: name the moving object"):
        import_gltf(_glow_doc("Ground").gltf())
    with pytest.raises(FormatError, match="no animation moves 'Ground'"):
        import_gltf(_glow_doc("Ground", indigo_glow_with="Ground").gltf())
    with pytest.raises(FormatError, match="an animation moves it: name itself"):
        import_gltf(_glow_doc("Gate", indigo_glow_with="Fan").gltf())
    with pytest.raises(FormatError, match=r"indigo_glow \[300, 0, 0\]"):
        import_gltf(_glow_doc("Gate", indigo_glow=[300, 0, 0]).gltf())
    doc = _glow_doc("Ground", indigo_glow_with="Gate")
    (n,) = [n for n in doc.d["nodes"] if n["name"] == "Ground"]
    del n["extras"]["indigo_glow"]
    with pytest.raises(FormatError, match="needs an indigo_glow colour"):
        import_gltf(doc.gltf())


def test_a_war_drums_slot_must_be_free() -> None:
    drum = {"type": 461, "drives": "Gate", "slot": 1}  # Slide's id: 1 + its index
    with pytest.raises(FormatError, match=r"id 1 is animation 'Slide'.*free: \[0, 2, 3, 4"):
        import_gltf(_driven_doc(41, Drum=drum).gltf())
    with pytest.raises(FormatError, match="slot 0xa; at most 0x9"):
        import_gltf(_driven_doc(41, Drum={**drum, "slot": 10}).gltf())
    with pytest.raises(FormatError, match="does not run a war drum"):
        import_gltf(_driven_doc(42, Drum={**drum, "slot": 3}).gltf())


def test_a_superflame_giver_floats_home_where_it_is_placed() -> None:
    doc = chest_doc(53, Wall={"type": 136}, Giver={"type": 241, "superflame": 2})
    lvl = import_gltf(doc.gltf()).level
    giver = lvl.actors[1]
    st = lvl.heap[giver.state : giver.state + 0x3C]
    assert struct.unpack_from("<3i", st, 0) == giver.pos  # home
    assert struct.unpack_from("<i", st, 0x20)[0] == 2  # SFKIND_SHORT
    assert struct.unpack_from("<2i", st, 0x34) == (-1, -1)  # no partner, heading unset
    assert len(lvl.models[241].anims) == 2  # idle, cast (the ALT's has no circle)
    default = import_gltf(chest_doc(53, Giver={"type": 142}).gltf()).level
    b = default.actors[0]
    assert struct.unpack_from("<i", default.heap, b.state + 0x20)[0] == 0  # SFKIND_TIMED
    assert len(default.models[142].anims) == 3  # idle, cast, circle
    with pytest.raises(FormatError, match="superflame 0x4; at most 0x3"):
        import_gltf(chest_doc(53, Giver={"type": 142, "superflame": 4}).gltf())
    with pytest.raises(FormatError, match="state sets the superflame"):
        import_gltf(chest_doc(53, Giver={"type": 142, "superflame": 1, "state": "00"}).gltf())


def test_superflame_givers_need_their_host_levels() -> None:
    lvl = import_gltf(chest_doc(32, Giver={"type": 227}).gltf()).level
    assert len(lvl.models[227].anims) == 2
    with pytest.raises(FormatError, match="does not run a superflame giver"):
        import_gltf(chest_doc(53, Giver={"type": 227}).gltf())
    with pytest.raises(FormatError, match="does not run a superflame giver"):
        import_gltf(chest_doc(32, Giver={"type": 241}).gltf())


def test_each_world_runs_its_own_checkpoint_type() -> None:
    for host, type_ in ((11, 331), (23, 332), (34, 333), (62, 331)):
        lvl = import_gltf(chest_doc(host, Point={"type": type_}).gltf()).level
        (cp,) = lvl.actors
        assert cp.type == type_ and cp.bytes_["render_list"] == 0x20
        assert cp.bytes_.get("mode", 0) == 0  # CHECKPT_REARM: armed once the player is away
        assert len(lvl.models[type_].anims) == 2  # rest, flash
    with pytest.raises(FormatError, match="does not run a checkpoint"):
        import_gltf(chest_doc(21, Point={"type": 331}).gltf())
    with pytest.raises(FormatError, match="does not run a checkpoint"):
        import_gltf(chest_doc(11, Point={"type": 333}).gltf())


def test_flight_targets_stand_in_their_planes_and_take_classes() -> None:
    doc = chest_doc(
        25,
        Target={"type": 353},
        Lamp={"type": 397, "bonus": 1},
        Ring={"type": 340},
        Ring2={"type": 340, "bonus": 3},
        Chest={"type": 299},
    )
    doc.d["scenes"][0]["extras"]["indigo_flight_time"] = 25
    lvl = import_gltf(doc.gltf()).level
    target, lamp, ring, ring2, chest = lvl.actors
    # the default origin is world 2's flight bounds' centre; the player starts flying there
    cx, cy, _ = game.FLIGHT_BOUNDS[25]
    assert lvl.spawn.pos[:2] == (cx, cy) and lvl.flight_time == 25
    nx, ny, nz, w, helper, bonus, _ = struct.unpack_from("<7i", lvl.heap, ring.state)
    assert (nx, ny, nz, helper, bonus) == (0x400, 0, 0, 0, 1)  # faces +X; 1 s
    assert w == -((nx * ring.pos[0]) >> 10)  # its plane passes through its empty
    assert struct.unpack_from("<i", lvl.heap, ring2.state + 0x14)[0] == 3
    assert struct.unpack_from("<i", lvl.heap, target.state + 0x14)[0] == 3
    assert struct.unpack_from("<3i", lvl.heap, lamp.state) == (0, 1, -1)
    assert struct.unpack_from("<2i", lvl.heap, chest.state) == (3, 0)
    assert {387, 388, 389, 491} - set(lvl.models)  # the HUD's simple models come at build
    assert {353, 340, 299, 397, 399, 374, 386, 478, 480} <= set(lvl.models)
    actors, heap, simple = lvl._flight()
    # classes in KINDS' order: ring 0, target 1, chest 2, flame target 3
    cls = {a.type: struct.unpack_from("<i", heap, a.state + k)[0]
           for a, k in ((ring, 0x18), (target, 0x18), (chest, 4), (lamp, 0))}  # fmt: skip
    assert cls == {340: 0, 353: 1, 299: 2, 397: 3}
    hud = actors[-1]
    assert hud.type == 358 and hud.bytes_["cull_radius"] == 0  # drawn with no model
    assert struct.unpack_from("<i", heap, hud.state)[0] == 25 * 60
    assert struct.unpack_from("<4i", heap, hud.state + 0x74) == (387, 388, 389, 491)
    assert set(simple) == {387, 388, 389, 491, 345, 346, 347, 321}
    assert all(isinstance(m, model.SimpleModel) for m in simple.values())


def test_flight_target_limits() -> None:
    with pytest.raises(FormatError, match="does not run a flight ring"):
        import_gltf(chest_doc(15, Ring={"type": 340}).gltf())
    with pytest.raises(FormatError, match="bonus 0x4; at most 0x3"):
        import_gltf(chest_doc(25, Ring={"type": 340, "bonus": 4}).gltf())
    nine = chest_doc(25, **{f"Ring{k}": {"type": 340} for k in range(9)})
    with pytest.raises(FormatError, match="9 flight targets of type 340"):
        import_gltf(nine.gltf()).level._flight()
    late = chest_doc(11)
    late.d["scenes"][0]["extras"]["indigo_flight_time"] = 20
    with pytest.raises(FormatError, match="level 11 is no flight level"):
        import_gltf(late.gltf())


def test_a_flight_level_keeps_to_its_flight_bounds() -> None:
    lvl = import_gltf(chest_doc(25, Ring={"type": 340}).gltf()).level
    lvl._check_flight_bounds()
    x, y, z = lvl.actors[0].pos
    lvl.actors[0].pos = (x + 80000, y, z)
    with pytest.raises(FormatError, match="actor 0 .type 340. at .* is steered back past 73000"):
        lvl._check_flight_bounds()


def test_path_walker_paces_its_path_turning_back_or_round_a_ring() -> None:
    ring = {"type": 36, "path": "Pacer, Spawn, Ring", "loop": 1}
    doc = chest_doc(31, Pacer={"type": 36, "path": "Pacer, Spawn"}, Ring=ring)
    lvl = import_gltf(doc.gltf()).level
    pacer, ring = lvl.actors
    home, path, loops = struct.unpack_from("<12s2i", lvl.heap, pacer.state)
    assert struct.unpack("<3i", home) == pacer.pos  # its first node
    assert path == pacer.state + 0x14 and loops == 0  # relocated at load: its PathData
    count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, path)
    assert (count, cur, step) == (2, 0, -1)
    assert struct.unpack_from("<i", lvl.heap, ring.state + 0x10)[0] == 1
    assert len(lvl.models[36].anims) == 3  # wait, pace, dying
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(31, Pacer={"type": 36}).gltf())
    with pytest.raises(FormatError, match="does not run a path walker"):
        import_gltf(chest_doc(11, Pacer={"type": 36, "path": "Pacer, Spawn"}).gltf())


def test_roaming_ram_wanders_its_waypoints_and_a_slot_traps_it() -> None:
    from indigo.actor_kinds import RAM_BOX, RAM_SLOT, RAM_STATE

    trapped = {"type": 466, "path": "Free, Spawn", "slot": 2, "trap": "Ground"}
    doc = chest_doc(40, Free={"type": 466, "path": "Free, Spawn"}, Trapped=trapped)
    lvl = import_gltf(doc.gltf()).level
    free, held = lvl.actors
    path = struct.unpack_from("<i", lvl.heap, free.state + 0x0C)[0]
    kind, partner, target, slot = struct.unpack_from("<4i", lvl.heap, free.state + 0x1C)
    assert path == free.state + RAM_STATE  # relocated at load: its PathData
    assert (kind, partner, target) == (0, -1, -1) and slot == -1  # wanders, untrapped
    count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, path)
    assert (count, cur, step) == (2, 0, -1)
    assert struct.unpack_from("<i", lvl.heap, held.state + RAM_SLOT)[0] == 2
    # the trap: the ground's bounds across (4 m square round the origin), no turn
    box = struct.unpack_from("<6i", lvl.heap, held.state + RAM_BOX)
    assert box[:2] == ORIGIN[:2] and box[3:] == (4096, 4096, 0)
    assert len(lvl.models[466].anims) == 5
    with pytest.raises(FormatError, match="a slot needs a trap"):
        import_gltf(chest_doc(40, Ram={"type": 466, "path": "Ram, Spawn", "slot": 1}).gltf())
    with pytest.raises(FormatError, match="a trap needs a slot"):
        import_gltf(chest_doc(40, Ram={"type": 466, "path": "Ram, Spawn", "trap": "Ground"}).gltf())
    with pytest.raises(FormatError, match="is no mesh object"):
        bad = {"type": 466, "path": "Ram, Spawn", "slot": 1, "trap": "Spawn"}
        import_gltf(chest_doc(40, Ram=bad).gltf())


def test_bomb_lobber_carries_its_bombs_model() -> None:
    from indigo.actor_kinds import LOBBER_RELOAD

    lvl = import_gltf(
        chest_doc(51, Lobber={"type": 52}, Fast={"type": 52, "reload": 30}).gltf()
    ).level
    lobber, fast = lvl.actors
    assert struct.unpack_from("<4i", lvl.heap, lobber.state) == (0, 0, 0, LOBBER_RELOAD)
    assert struct.unpack_from("<i", lvl.heap, fast.state + 0x0C)[0] == 30
    assert set(lvl.models) >= {52, 55}  # it and its bomb
    assert len(lvl.models[52].anims) == 3 and len(lvl.models[55].anims) == 1
    with pytest.raises(FormatError, match="does not run a bomb lobber"):
        import_gltf(chest_doc(50, Lobber={"type": 52}).gltf())


def test_shepherd_keeps_its_post_at_home() -> None:
    from indigo.actor_kinds import SHEPHERD_POST, SHEPHERD_STATE

    doc = chest_doc(30, Guard={"type": 271}, Watch={"type": 271, "post": 9})
    lvl = import_gltf(doc.gltf()).level
    guard, watch = lvl.actors
    path, *home, heading, post = struct.unpack_from("<6i", lvl.heap, guard.state)
    assert path == 0 and tuple(home) == guard.pos and heading == -1 and post == 0
    assert struct.unpack_from("<2i", lvl.heap, guard.state + 0x24) == (-1, -1)  # no partners
    assert struct.unpack_from("<i", lvl.heap, watch.state + SHEPHERD_POST)[0] == 9
    assert len(lvl.heap) >= watch.state + SHEPHERD_STATE
    assert guard.bytes_["drop_kind"] == 85 and len(lvl.models[271].anims) == 17
    with pytest.raises(FormatError, match="post 1 needs a `path`"):
        import_gltf(chest_doc(30, Runner={"type": 271, "post": 1}).gltf())
    with pytest.raises(FormatError, match="does not run a shepherd"):
        import_gltf(chest_doc(32, Guard={"type": 271}).gltf())


def test_path_patrollers_flee_round_their_own_copies_of_a_path() -> None:
    hen = {"type": 10, "path": "Hen, Spawn", "group": 0}
    lvl = import_gltf(chest_doc(11, Hen=hen, Chick=hen).gltf()).level
    for a in lvl.actors:
        home, path = struct.unpack_from("<12si", lvl.heap, a.state)
        assert path == a.state + 0x34  # its PathData after the whole PathState
        assert lvl.heap[a.state + 0x10 : a.state + 0x34] == bytes(0x24)  # speed, timers: 0
        count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, path)
        assert (count, cur, step) == (2, 0, -1)
        assert a.bytes_["group"] == 0
    assert struct.unpack("<3i", home) == lvl.actors[0].pos  # its first node
    assert len(lvl.models[10].anims) == 4  # idle, run, (unused), knocked
    with pytest.raises(FormatError, match="does not run a path patroller"):
        import_gltf(chest_doc(31, Hen=hen).gltf())


def test_path_guards_ring_with_their_partners() -> None:
    from indigo.actor_kinds import PATHGUARD_STATE

    doc = chest_doc(
        30,
        Lone={"type": 283, "path": "Spawn"},
        A={"type": 283, "path": "Ground, Lone", "partner": "B"},
        B={"type": 283, "path": "Ground, A", "partner": "A"},
    )
    lvl = import_gltf(doc.gltf()).level
    lone, a, b = lvl.actors
    for g, flags, node, partner in ((lone, 0, 0, -1), (a, 1, 1, 2), (b, 1, 1, 1)):
        path, *words = struct.unpack_from("<10i", lvl.heap, g.state)
        assert path == g.state + PATHGUARD_STATE  # its own PathData right after
        # flags (ring), dist, angle, timer, hold node, partner, the rest zero
        assert words == [flags, 0, 0x20, 0, node, partner, 0, 0, 0]
        count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, path)
        assert (count, cur, step) == (node + 1, 0, -1)
    assert set(lvl.models) >= {283, 38}  # it and its split shot
    assert len(lvl.models[283].anims) == 3 and len(lvl.models[38].anims) == 4
    with pytest.raises(FormatError, match=r"its partner 'B' must name it back \(partner = 'A'\)"):
        one_sided = {"type": 283, "path": "Spawn"}
        import_gltf(chest_doc(30, A={**one_sided, "partner": "B"}, B=one_sided).gltf())
    with pytest.raises(FormatError, match="must name it back"):
        import_gltf(chest_doc(30, A={"type": 283, "path": "Spawn", "partner": "A"}).gltf())
    with pytest.raises(FormatError, match="does not run a path guard"):
        import_gltf(chest_doc(31, Guard={"type": 283, "path": "Spawn"}).gltf())


def test_swoopers_share_one_alert() -> None:
    from indigo.actor_kinds import SWOOP_ALERT, SWOOP_DEFAULT_RANGE, SWOOP_STATE

    doc = chest_doc(22, A={"type": 230}, B={"type": 230, "range": 24, "dive": 2}, C={"type": 230})
    lvl = import_gltf(doc.gltf()).level
    a, b, c = lvl.actors
    alert = a.state + SWOOP_STATE  # after the first one's state, zero
    assert struct.unpack_from("<i", lvl.heap, alert)[0] == 0
    params = ((SWOOP_DEFAULT_RANGE, -1), (24, 2), (SWOOP_DEFAULT_RANGE, -1))
    for s, (range_, kind) in zip(lvl.actors, params, strict=True):
        # speed, heading (its own), home where it is, range, timer .. side, kind, alert, count
        words = struct.unpack_from("<14i", lvl.heap, s.state)
        assert words[:2] == (0, -1) and words[2:5] == s.pos
        assert (words[5], words[11], words[12], words[13]) == (range_, kind, alert, 0)
        assert (s.state + SWOOP_ALERT, lvl.actors.index(s)) in lvl.pointers
    assert c.state == b.state + SWOOP_STATE  # the rest carry no alert of their own
    assert set(lvl.models) >= {230, 288, 289}  # it and its feathers
    assert len(lvl.models[230].anims) == 5 and len(lvl.models[289].anims) == 2
    with pytest.raises(FormatError, match="dive 3; one of -1, 0, 1, 2"):
        import_gltf(chest_doc(21, A={"type": 230, "dive": 3}).gltf())
    with pytest.raises(FormatError, match="does not run a swooper"):
        import_gltf(chest_doc(20, A={"type": 230}).gltf())


def test_a_singing_path_walker_walks_its_path_and_drives_an_animation_there_and_back() -> None:
    from indigo.actor_kinds import SINGER_DEFAULT_SING, SINGER_STATE

    singer = {"type": 126, "path": "Singer, Spawn", "drives": "Gate"}
    doc = _driven_doc(54, Singer=singer, Loud={**singer, "sing": 300})
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    # init, role (plain), path, next, prevLeg, legStep .. chunkAnim, period .. partner
    words = struct.unpack_from("<26i", lvl.heap, a.state)
    assert words[:2] == (0, 0) and words[2] == a.state + SINGER_STATE  # relocated at load
    assert (words[12], words[13], words[17]) == (2, SINGER_DEFAULT_SING, -1)  # Raise: 1 + index
    assert struct.unpack_from("<i", lvl.heap, b.state + 0x34)[0] == 300
    count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, a.state + SINGER_STATE)
    assert (count, cur, step) == (2, 0, -1)
    steps = _mover(lvl, 2).steps()
    assert len([s for s in steps if s.ctl & 2]) == 2  # halts at its last key, then back
    assert steps[-1].key_b == 0
    assert len(lvl.models[126].anims) == 13  # a pose per mode
    with pytest.raises(FormatError, match="name an animated object"):
        import_gltf(_driven_doc(54, Singer={"type": 126, "path": "Spawn"}).gltf())
    with pytest.raises(FormatError, match="does not run a singing path walker"):
        import_gltf(_driven_doc(53, Singer=singer).gltf())


def test_charging_guards_keep_their_stance_and_share_one_charge_lock() -> None:
    from indigo.actor_kinds import CHARGER_DEFAULT_RANGE, CHARGER_LOCK, CHARGER_STATE

    doc = chest_doc(
        40,
        Stand={"type": 137},
        Patrol={"type": 137, "path": "Patrol, Spawn", "stance": 1, "range": 8},
        Post={"type": 137, "path": "Spawn, Ground, Patrol", "stance": 2},
    )
    lvl = import_gltf(doc.gltf()).level
    stand, patrol, post = lvl.actors
    lock = stand.state + CHARGER_STATE  # after the first one's state (it has no path), zero
    assert struct.unpack_from("<i", lvl.heap, lock)[0] == 0
    for g, stance, range_, points in ((stand, 0, CHARGER_DEFAULT_RANGE, 0), (patrol, 1, 8, 2),
                                      (post, 2, CHARGER_DEFAULT_RANGE, 3)):  # fmt: skip
        # stance, home (where it stands), timer, range, path .. lock, radius, target, the rest
        words = struct.unpack_from("<24i", lvl.heap, g.state)
        assert words[0] == stance and words[1:4] == g.pos and words[5] == range_
        assert words[16] == lock and words[18] == -1 and set(words[19:]) == {0}
        assert (g.state + CHARGER_LOCK, lvl.actors.index(g)) in lvl.pointers
        if points:
            assert words[6] == g.state + CHARGER_STATE  # relocated at load: its PathData
            count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, words[6])
            assert (count, cur, step) == (points, 0, -1)
        else:
            assert words[6] == 0  # standing, it never reads a path
    assert len(lvl.models[137].anims) == 5
    tuned = {"type": 137, "tramples": 403, "speed": 0x1C0, "lurk": 1}
    one = import_gltf(chest_doc(42, G=tuned).gltf()).level
    (g,) = one.actors
    assert struct.unpack_from("<i", one.heap, g.state + 0x4C)[0] == 403  # filter
    assert struct.unpack_from("<2i", one.heap, g.state + 0x58) == (1, 0x1C0)  # lurk, speed
    with pytest.raises(FormatError, match="stance 1 needs a path of 2 or more points; it has 1"):
        import_gltf(chest_doc(42, G={"type": 137, "path": "Spawn", "stance": 1}).gltf())
    with pytest.raises(FormatError, match="stance 2 needs a path of 3 or more points; it has 0"):
        import_gltf(chest_doc(42, G={"type": 137, "stance": 2}).gltf())
    with pytest.raises(FormatError, match="stance 3; one of 0, 1, 2"):
        import_gltf(chest_doc(42, G={"type": 137, "stance": 3}).gltf())
    with pytest.raises(FormatError, match="does not run a charging guard"):
        import_gltf(chest_doc(41, G={"type": 137}).gltf())


def test_a_cycling_flight_target_flies_its_routes_in_turn() -> None:
    from indigo.actor_kinds import CYCLER_FIRST_STEP, CYCLER_STATE

    doc = chest_doc(
        45,
        Four={"type": 162, "path": "Spawn, Ground; Ground; Spawn; Ground, Spawn, Ground"},
        Two={"type": 162, "path": [["Ground", "Spawn"], ["Spawn"]], "bonus": 1},
        Target={"type": 353},
    )
    lvl = import_gltf(doc.gltf()).level
    four, two, target = lvl.actors
    for a, routes, bonus in ((four, [2, 1, 1, 3], 3), (two, [2, 1, 2, 1], 1)):
        # path, paths[4], pathIdx, reward, tally .. legStep
        words = struct.unpack_from("<17i", lvl.heap, a.state)
        assert words[0] == words[1] == a.state + CYCLER_STATE  # it starts on its first route
        assert words[5:8] == (0, bonus, 0) and words[16] == CYCLER_FIRST_STEP
        assert set(words[8:16]) == {0}
        counts = [struct.unpack_from("<BB4xh", lvl.heap, p) for p in words[1:5]]
        assert counts == [(n, 0, -1) for n in routes]
        assert all((a.state + 4 * k, lvl.actors.index(a)) in lvl.pointers for k in range(5))
    # two routes repeat in turn: paths 0, 1, 0, 1
    words = struct.unpack_from("<5i", lvl.heap, two.state)
    assert words[3] == words[1] and words[4] == words[2] != words[1]
    # the first route's points, as the scene places them
    first = struct.unpack_from("<3i", lvl.heap, four.state + CYCLER_STATE + 8)
    assert first == lvl.spawn.pos[:2] + (first[2],)
    assert {162, 359, 360, 361, 400} <= set(lvl.models) and len(lvl.models[162].anims) == 3
    # cycling targets are the HUD's class after the flight targets', with their icon
    actors, heap, simple = lvl._flight()
    assert struct.unpack_from("<i", heap, four.state + 0x1C)[0] == 1
    assert struct.unpack_from("<i", heap, target.state + 0x18)[0] == 0
    assert struct.unpack_from("<2i", heap, actors[-1].state + 0x74) == (388, 396)
    assert 396 in simple


def test_a_cycling_flight_target_starts_where_a_route_names_it() -> None:
    from indigo.actor_kinds import CYCLER_STATE

    path = "Spawn, Ground; Ground, Spawn, C"
    lvl = import_gltf(chest_doc(45, A={"type": 353}, C={"type": 162, "path": path}).gltf()).level
    a = lvl.actors[1]
    words = struct.unpack_from("<6i", lvl.heap, a.state)
    second = a.state + CYCLER_STATE + 8 + 2 * 0x10  # past the first route
    assert words[0] == words[2] == words[4] == second and words[5] == 1  # path, paths, pathIdx
    assert struct.unpack_from("<BB", lvl.heap, second) == (3, 2)  # at its third point
    assert struct.unpack_from("<BB", lvl.heap, words[1]) == (2, 0)
    assert struct.unpack_from("<3i", lvl.heap, second + 8 + 2 * 0x10) == a.pos


def test_cycling_flight_target_errors() -> None:
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(45, C={"type": 162}).gltf())
    with pytest.raises(FormatError, match="5 routes in its path; 1 to 4"):
        import_gltf(chest_doc(45, C={"type": 162, "path": "; ".join(["Spawn"] * 5)}).gltf())
    with pytest.raises(FormatError, match="route 2 of its path names no points"):
        import_gltf(chest_doc(45, C={"type": 162, "path": "Spawn;  ; Ground"}).gltf())
    with pytest.raises(FormatError, match="does not run a cycling flight target"):
        import_gltf(chest_doc(35, C={"type": 162, "path": "Spawn"}).gltf())


def test_a_bobbing_flight_target_bobs_from_where_it_stands() -> None:
    from indigo.actor_kinds import BOBBER_STATE

    two = {"type": 163, "bonus": 1, "phase": 0xF0}
    doc = chest_doc(55, Bob={"type": 163}, Two=two, Flame={"type": 397})
    lvl = import_gltf(doc.gltf()).level
    bob, two, flame = lvl.actors
    for a, bonus, phase in ((bob, 3, 0), (two, 1, 0xF0)):
        # reward, tally, phase, its home point (where it stands), then the knock's
        words = struct.unpack_from(f"<{BOBBER_STATE // 4}i", lvl.heap, a.state)
        assert words[:3] == (bonus, 0, phase) and words[3:6] == a.pos and set(words[6:]) == {0}
    assert {163, 232, 400} <= set(lvl.models) and len(lvl.models[163].anims) == 3
    # bobbing targets are the HUD's class after the flame targets', with their icon
    actors, heap, simple = lvl._flight()
    assert struct.unpack_from("<i", heap, bob.state + 4)[0] == 1
    assert struct.unpack_from("<i", heap, flame.state)[0] == 0
    assert struct.unpack_from("<2i", heap, actors[-1].state + 0x74) == (491, 394)
    assert 394 in simple
    with pytest.raises(FormatError, match="does not run a bobbing flight target"):
        import_gltf(chest_doc(45, B={"type": 163}).gltf())
    with pytest.raises(FormatError, match="phase"):
        import_gltf(chest_doc(55, B={"type": 163, "phase": 0x1E0}).gltf())


def test_a_banking_flight_target_flies_its_path() -> None:
    from indigo.actor_kinds import BANKER_FIRST_STEP, BANKER_STATE

    for host in (15, 35, 45):
        doc = chest_doc(
            host,
            Bank={"type": 308, "path": "Spawn, Ground, Spawn"},
            Two={"type": 308, "path": "Ground", "bonus": 1},
            Cycle={"type": 353},
        )
        lvl = import_gltf(doc.gltf()).level
        bank, two, target = lvl.actors
        for a, count, bonus in ((bank, 3, 3), (two, 1, 1)):
            # path, reward, tally, roll .. legVec, legStep, ready
            words = struct.unpack_from(f"<{BANKER_STATE // 4}i", lvl.heap, a.state)
            assert words[:3] == (a.state + BANKER_STATE, bonus, 0)
            assert words[11] == BANKER_FIRST_STEP and set(words[3:11] + words[12:]) == {0}
            head = struct.unpack_from("<BB4xh", lvl.heap, a.state + BANKER_STATE)
            assert head == (count, 0, -1) and (a.state, lvl.actors.index(a)) in lvl.pointers
        first = struct.unpack_from("<3i", lvl.heap, bank.state + BANKER_STATE + 8)
        assert first[:2] == lvl.spawn.pos[:2]
        assert {308, 481, 482, 483, 400} <= set(lvl.models) and len(lvl.models[308].anims) == 3
        # banking targets are the HUD's class after the flight targets', with their icon
        actors, heap, simple = lvl._flight()
        assert struct.unpack_from("<i", heap, bank.state + 8)[0] == 1
        assert struct.unpack_from("<i", heap, target.state + 0x18)[0] == 0
        assert struct.unpack_from("<2i", heap, actors[-1].state + 0x74) == (388, 393)
        assert 393 in simple
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(15, B={"type": 308}).gltf())
    with pytest.raises(FormatError, match="does not run a banking flight target"):
        import_gltf(chest_doc(25, B={"type": 308, "path": "Spawn"}).gltf())


def test_a_floor_marker_starts_off_its_floor() -> None:
    lvl = import_gltf(chest_doc(30, M={"type": 328}).gltf()).level
    (marker,) = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, marker.state)[0] == -1
    assert 328 not in lvl.models and marker.bytes_["update_dist"] == 16
    with pytest.raises(FormatError, match="does not run a floor marker"):
        import_gltf(chest_doc(33, M={"type": 328}).gltf())


def test_a_patch_rider_starts_off_its_triangle() -> None:
    lvl = import_gltf(chest_doc(10, P={"type": 391}).gltf()).level
    (rider,) = lvl.actors
    assert struct.unpack_from("<4i", lvl.heap, rider.state) == (-1, 0, 0, 0)
    assert 391 not in lvl.models and rider.bytes_["update_dist"] == 32


def test_a_flying_train_flies_its_path_with_targets_aboard() -> None:
    from indigo.actor_kinds import SMOKER_LEG_FRAMES, SMOKER_STATE

    for host in (15, 55):
        doc = chest_doc(
            host,
            Engine={"type": 407, "path": "Spawn, Ground"},
            Car={"type": 408, "path": "Ground, Spawn"},
            Rider={"type": 78, "car": "Car", "bonus": 2},
        )
        lvl = import_gltf(doc.gltf()).level
        engine, car, rider = lvl.actors
        for a in (engine, car):
            words = struct.unpack_from(f"<{SMOKER_STATE // 4}i", lvl.heap, a.state)
            assert words == (a.state + SMOKER_STATE, SMOKER_LEG_FRAMES, 0, 0, 0, 0)
            head = struct.unpack_from("<BB4xh", lvl.heap, a.state + SMOKER_STATE)
            assert head == (2, 0, -1) and (a.state, lvl.actors.index(a)) in lvl.pointers
        # reward, class, its car's index, timer
        assert struct.unpack_from("<4i", lvl.heap, rider.state) == (2, 0, 1, 0)
        assert {407, 408, 78, 359, 362, 481, 482} <= set(lvl.models)
        assert len(lvl.models[407].anims) == 1
        _, _, simple = lvl._flight()
        assert 490 in simple
    with pytest.raises(FormatError, match=r"'T' is type 353, not \(408, 407\)"):
        import_gltf(chest_doc(15, T={"type": 353}, R={"type": 78, "car": "T"}).gltf())


def test_a_floating_barrel_floats_unheld_and_bursts_into_staves() -> None:
    from indigo.actor_kinds import BARREL_LINK, BARREL_STATE

    doc = chest_doc(61, Barrel={"type": 202}, Boulder={"type": 312})
    lvl = import_gltf(doc.gltf()).level
    barrel, boulder = lvl.actors
    # FloatingBarrelState: no fuse, no rider, sinking -0xC, held by no one (-1)
    assert lvl.heap[barrel.state : barrel.state + len(BARREL_STATE)] == BARREL_STATE
    assert struct.unpack_from("<i", lvl.heap, barrel.state + BARREL_LINK)[0] == -1
    assert barrel.ground_code == -0x80000000  # settled onto the ground or water below
    assert len(lvl.models[202].anims) == 2  # float, fuse
    # a hittable sphere round its centre, as the originals'
    m = lvl.models[202]
    assert isinstance(m, model.Model) and (ref := m.collision[0]) is not None
    coll = m.blocks[ref.block]
    assert isinstance(coll, mesh.CollisionModel)
    shape = coll.shapes[0]
    assert (shape.kind, shape.radius) == (mesh.SHAPE_SPHERE, 512)
    # its staves and splinters (debris types a boulder shares: the first actor's win)
    assert {202, 151, 152, 153, 312} <= set(lvl.models)
    with pytest.raises(FormatError, match="does not run a floating barrel"):
        import_gltf(chest_doc(53, Barrel={"type": 202}).gltf())


def sky_doc(**sky) -> Doc:
    """Ground, a spawn, a sky sphere 100 m round and a cloud nearer, over +X."""
    doc = Doc()
    doc.node(name="Ground", mesh=floor(doc, 4.0))
    doc.node(name="Spawn")
    doc.node(name="Cloud", mesh=doc.mesh([(50, 10, 0), (50, 12, 2), (50, 12, -2)], [(0, 1, 2)]),
             extras={"indigo": "sky"})  # fmt: skip
    doc.node(name="Sky", mesh=sphere(doc, 100.0, **sky), extras={"indigo": "sky"})
    return doc


def test_sky_meshes_are_the_sky() -> None:
    lvl = import_gltf(sky_doc().gltf()).level
    # not world geometry; the farther mesh drawn first, the cloud over it
    # (the 8 m floor is cut in four)
    assert len(lvl.faces) == 8 and [m.name for m in lvl.sky_meshes] == ["Sky", "Cloud"]
    assert lvl.has_sky_chunks and not lvl.sky_dome
    sky_, cloud = lvl.sky_meshes
    # game axes (+z up), colours at full strength: white on top, blue below
    tops = [c for t in sky_.tris for v, c in zip(t.corners, t.colors, strict=True) if v[2] > 99]
    bottoms = [c for t in sky_.tris for v, c in zip(t.corners, t.colors, strict=True) if v[2] < -99]
    assert set(tops) == {(255, 255, 255)} and set(bottoms) == {(0, 0, 255)}
    assert cloud.tris[0].corners[0] == pytest.approx((50, 0, 10))  # glTF -z is world +y
    b = lvl.build().slot.bundle
    assert sum(len(c.faces) for c in b.sky.chunks) == sum(len(m.tris) for m in lvl.sky_meshes)
    assert b.sky.chunks[-1].colors == [(255, 255, 255)]  # the cloud, last
    # a coarse sphere's triangles are too wide for sky chunks: each is cut to fit
    lvl = import_gltf(sky_doc(rings=2, segs=4).gltf()).level
    b = lvl.build().slot.bundle
    assert sum(len(c.faces) for c in b.sky.chunks) > 4 * sum(len(m.tris) for m in lvl.sky_meshes)


def test_sky_errors() -> None:
    doc = sky_doc()
    doc.d["materials"] = [
        {"name": "Tex", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}
    ]
    doc.d["meshes"][-1]["primitives"][0]["material"] = 0
    doc.d["textures"], doc.d["images"] = [{"source": 0}], [{"uri": "data:image/png;base64,"}]
    with pytest.raises(FormatError, match="'Tex' has a texture; a sky draws its vertex colours"):
        import_gltf(doc.gltf())
    doc = sky_doc()
    doc.node(name="Empty", extras={"indigo": "sky"})
    with pytest.raises(FormatError, match="sky 'Empty' is not a mesh"):
        import_gltf(doc.gltf())


def test_a_balloonist_flies_off_in_his_balloon_and_its_hub_is_placed_by_its_spawn() -> None:
    from indigo.game import BALLOON_ARRIVAL, BALLOON_DESCENT, BALLOON_LANDING

    doc = chest_doc(60, Balloonist={"type": 192}, Balloon={"type": 416})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    talker, balloon = lvl.actors
    # the balloonist's state is his balloon's index in the actor list
    assert struct.unpack_from("<i", lvl.heap, talker.state)[0] == 1
    assert lvl.heap[balloon.state : balloon.state + 0x10] == bytes(0x10)
    # a hub with a balloon: its spawn stands where a flight to it sets the player down
    # (on the collision's grid)
    land = (*BALLOON_LANDING[60], BALLOON_ARRIVAL[60][2] - BALLOON_DESCENT)
    assert all(abs(a - b) <= 8 for a, b in zip(lvl.spawn.pos, land, strict=True))
    assert all(v % 16 == 0 for v in imp.origin)
    x, y, _ = lvl.spawn.pos
    assert imp.points["Balloon"][:2] == (x + 1024, y)
    # the cutscene moves the balloon's model into a 16 KB bank, rebasing its first frame
    m = lvl.models[416]
    assert isinstance(m, model.Model)
    anims = [b for b in m.blocks if isinstance(b, model.ActorAnim)]
    assert [len(a.frames) for a in anims] == [1]
    assert len(model.encode_model(m)) <= 0x4000
    assert len(lvl.models[192].anims) == 1
    # without a balloon a hub keeps the default origin
    alone = import_gltf(chest_doc(60, Chest={"type": 194}).gltf()).level
    assert alone.spawn.pos[:2] == (0x10000, 0x10000)


def test_balloon_errors() -> None:
    with pytest.raises(FormatError, match="does not run a balloonist"):
        import_gltf(chest_doc(20, Balloonist={"type": 192}, Balloon={"type": 416}).gltf())
    with pytest.raises(FormatError, match="0 actors of type 416"):
        import_gltf(chest_doc(60, Balloonist={"type": 192}).gltf())
    two = chest_doc(60, Balloonist={"type": 192}, A={"type": 416}, B={"type": 416})
    with pytest.raises(FormatError, match="2 actors of type 416; name one"):
        import_gltf(two.gltf())
    import_gltf(chest_doc(60, Balloonist={"type": 192, "balloon": "B"}, A={"type": 416},
                          B={"type": 416}).gltf())  # fmt: skip
    placed = chest_doc(60, Balloon={"type": 416})
    placed.d["scenes"][0]["extras"]["indigo_origin"] = [0x10000, 0x10000, 0x2000]
    with pytest.raises(FormatError, match="placed by its spawn"):
        import_gltf(placed.gltf())


def test_sinking_blocks_free_a_formation_that_gates_its_whirlwind() -> None:
    from indigo.actor_kinds import ESCORT_STATE, WHIRL_GATED

    escort = {"type": 88, "path": "Spawn, Whirl"}
    doc = chest_doc(
        52,
        Whirl={"type": 300},
        Lead=escort,
        WingA={**escort, "partner": "Lead"},
        WingB={**escort, "partner": "Lead"},
        CageA={"type": 61, "frees": "Lead"},
        CageB={"type": 61, "frees": "WingA"},
        CageC={"type": 61, "frees": "WingB"},
    )
    lvl = import_gltf(doc.gltf()).level
    whirl, lead, wing_a, wing_b, *cages = lvl.actors
    # the whirlwind waits on the formation's lead (index 1), which no gate check knows
    assert struct.unpack_from("<3i", lvl.heap, whirl.state + 8) == (WHIRL_GATED, 0, 1)
    for e, partner, slot in ((lead, -1, 0), (wing_a, 1, 1), (wing_b, 1, 2)):
        leader, part, path, *_, timer, slot_, speed = struct.unpack_from("<9i", lvl.heap, e.state)
        assert (leader, part, path, timer, slot_, speed) == (
            0, partner, e.state + ESCORT_STATE, 0xFF, slot, 0
        )  # fmt: skip
        assert e.bytes_["drop_kind"] == 0  # caged until freed
        assert (e.bytes_["group"], e.bytes_["update_dist"]) == (0, 16)  # they move as one
    assert [struct.unpack_from("<2i", lvl.heap, c.state) for c in cages] == [(1, 0), (2, 0), (3, 0)]
    assert len(lvl.models[61].anims) == 2 and len(lvl.models[88].anims) == 1
    m = lvl.models[88]
    assert isinstance(m, model.Model) and not any(m.collision)  # nothing hits it

    for n in doc.d["nodes"]:
        if n["name"] == "Whirl":
            n["extras"]["group"] = 0  # taken: the formation numbers on
    assert [a.bytes_.get("group") for a in import_gltf(doc.gltf()).level.actors[:4]] == [0, 1, 1, 1]
    for n in doc.d["nodes"]:
        if n["name"] == "WingA":
            n["extras"]["group"] = 0xFF  # set by hand: left alone
    assert [a.bytes_["group"] for a in import_gltf(doc.gltf()).level.actors[1:4]] == [0xFF] * 3

    def fails(match: str, **actors: dict) -> None:
        with pytest.raises(FormatError, match=match):
            import_gltf(chest_doc(52, Whirl={"type": 300}, **actors).gltf())

    cage = {"type": 61, "frees": "Lead"}
    fails("1 wings name it as their partner", Lead=escort, Wing={**escort, "partner": "Lead"},
          C1=cage, C2={"type": 61, "frees": "Wing"})  # fmt: skip
    fails("0 sinking blocks free it", Lead=escort)
    fails("2 sinking blocks free it", Lead=escort, C1=cage, C2=cage)
    fails("is a wing", Tip={**escort, "partner": "Wing"}, Wing={**escort, "partner": "Lead"},
          Lead=escort, C1={"type": 61, "frees": "Tip"})  # fmt: skip
    with pytest.raises(FormatError, match="does not run a sinking block"):
        import_gltf(chest_doc(51, Cage={"type": 61}).gltf())


def test_a_chasing_path_guard_patrols_its_path_or_stands_home() -> None:
    from indigo.actor_kinds import CPGUARD_STATE

    doc = chest_doc(52, Sentry={"type": 62}, Patroller={"type": 62, "path": "Ground, Spawn"})
    lvl = import_gltf(doc.gltf()).level
    sentry, patroller = lvl.actors
    for g, on_path in ((sentry, 0), (patroller, 1)):
        home, words = (
            struct.unpack_from("<3i", lvl.heap, g.state),
            struct.unpack_from("<9i", lvl.heap, g.state + 0xC),
        )
        assert home == g.pos  # it walks back here without a path
        timer, _, _, _, path, node, on, _, _ = words
        assert (timer, node, on) == (0xFF, -1, on_path)
        assert path == (g.state + CPGUARD_STATE if on_path else 0)
    count, cur, step = struct.unpack_from("<BB4xh", lvl.heap, patroller.state + CPGUARD_STATE)
    assert (count, cur, step) == (2, 0, -1)
    assert len(lvl.models[62].anims) == 5
    with pytest.raises(FormatError, match="does not run a chasing path guard"):
        import_gltf(chest_doc(51, Guard={"type": 62}).gltf())


def test_charging_rams_graze_or_watch_from_home() -> None:
    from indigo.actor_kinds import CRAM_AWAKE, CRAM_HEAVY, CRAM_HOME, CRAM_STATE

    doc = chest_doc(54, Grazer={"type": 46}, Watcher={"type": 46, "awake": 1}, Big={"type": 45})
    lvl = import_gltf(doc.gltf()).level
    for ram, awake in zip(lvl.actors, (0, 1, 0), strict=True):
        st = lvl.heap[ram.state : ram.state + CRAM_STATE]
        assert struct.unpack_from("<i", st, CRAM_AWAKE)[0] == awake
        assert struct.unpack_from("<3i", st, CRAM_HOME) == ram.pos
        assert struct.unpack_from("<i", st, CRAM_HEAVY)[0] == 1  # always drops
    assert len(lvl.models[46].anims) == 7 and len(lvl.models[45].anims) == 5
    # their horns knock the player back through a butt
    for type_ in (45, 46):
        m = lvl.models[type_]
        assert isinstance(m, model.Model) and m.collision[1] is not None
        coll = m.blocks[m.collision[1].block]
        assert isinstance(coll, mesh.CollisionModel) and coll.shapes[1].events == 0x80
    with pytest.raises(FormatError, match="awake 0x2; at most 0x1"):
        import_gltf(chest_doc(54, Ram={"type": 46, "awake": 2}).gltf())
    with pytest.raises(FormatError, match="does not run a big charging ram"):
        import_gltf(chest_doc(53, Ram={"type": 45}).gltf())


def test_yaks_and_tough_rams_graze_and_pin() -> None:
    from indigo.actor_kinds import TRAM_DROP, TRAM_STATE, YAK_STATE

    doc = chest_doc(23, Yak={"type": 198}, Tough={"type": 231})
    lvl = import_gltf(doc.gltf()).level
    yak, tough = lvl.actors
    assert lvl.heap[yak.state : yak.state + YAK_STATE] == bytes(YAK_STATE)
    # a tough ram's drop falls where it stood if it is staggered off a ledge
    assert struct.unpack_from("<3i", lvl.heap, tough.state + TRAM_DROP) == tough.pos
    assert struct.unpack_from("<i", lvl.heap, tough.state + TRAM_STATE - 4)[0] == 0  # no hits
    for type_ in (198, 231):
        m = lvl.models[type_]
        assert isinstance(m, model.Model) and len(m.anims) == 10
        coll = m.blocks[m.collision[1].block] if m.collision[1] else None
        assert isinstance(coll, mesh.CollisionModel)
        assert (coll.shapes[1].radius, coll.shapes[1].events) == (3200, 0x16)  # pins
        butt = m.blocks[m.anims[4 if type_ == 198 else 3] or 0]
        assert isinstance(butt, model.ActorAnim)
        assert [f.aux for f in butt.frames][:8] == [0] * 7 + [1]  # from frame 7
    with pytest.raises(FormatError, match="does not run a tough ram"):
        import_gltf(chest_doc(22, Ram={"type": 231}).gltf())


def test_lungers_leap_and_share_a_flag() -> None:
    from indigo.actor_kinds import (
        LUNGE_FLAG,
        LUNGE_GUARD,
        LUNGE_HEADING,
        LUNGE_HITS,
        LUNGE_HOME,
        LUNGE_STATE,
    )

    doc = chest_doc(14, A={"type": 335}, B={"type": 335, "hits": 0, "guard": 2})
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    assert [struct.unpack_from("<i", lvl.heap, x.state + LUNGE_GUARD)[0] for x in (a, b)] == [0, 2]
    assert struct.unpack_from("<3i", lvl.heap, a.state + LUNGE_HOME) == a.pos
    assert struct.unpack_from("<i", lvl.heap, a.state + LUNGE_HEADING)[0] == -1
    assert [struct.unpack_from("<i", lvl.heap, x.state + LUNGE_HITS)[0] for x in (a, b)] == [1, 0]
    # both flags point at the word after the first one's state, as the originals'
    for k, x in enumerate((a, b)):
        assert (x.state + LUNGE_FLAG, k) in lvl.pointers
        assert struct.unpack_from("<i", lvl.heap, x.state + LUNGE_FLAG)[0] == a.state + LUNGE_STATE
    assert b.state == a.state + LUNGE_STATE + 4  # after the shared word
    m = lvl.models[335]
    assert isinstance(m, model.Model) and len(m.anims) == 14
    coll = m.blocks[m.collision[1].block] if m.collision[1] else None
    assert isinstance(coll, mesh.CollisionModel)
    assert (coll.shapes[1].radius, coll.shapes[1].events) == (550, 0x13)  # crushes
    for leap in (2, 9):  # each hit set's leap: frames 10..18, as the originals'
        anim = m.blocks[m.anims[leap] or 0]
        assert isinstance(anim, model.ActorAnim)
        assert [f.aux for f in anim.frames] == [0] * 10 + [1] * 9 + [0] * 6
    with pytest.raises(FormatError, match="does not run a lunger"):
        import_gltf(chest_doc(13, L={"type": 335}).gltf())


def test_shooters_doze_or_guard_and_advance_along_their_paths() -> None:
    from indigo.actor_kinds import SHOOTER_PATH, SHOOTER_RANGE, SHOOTER_ROLE, SHOOTER_STATE

    walker = {"type": 186, "range": 12, "path": "Walker, Spawn"}
    doc = chest_doc(21, Dozer={"type": 186}, Guard={"type": 186, "guard": 1}, Walker=walker)
    lvl = import_gltf(doc.gltf()).level
    dozer, guard, walker = lvl.actors
    for a, role, range_ in ((dozer, 0, 0), (guard, 1, 0), (walker, 0, 12)):
        assert struct.unpack_from("<3i", lvl.heap, a.state) == a.pos  # its home
        assert struct.unpack_from("<i", lvl.heap, a.state + SHOOTER_ROLE)[0] == role
        assert struct.unpack_from("<i", lvl.heap, a.state + SHOOTER_RANGE)[0] == range_
    # only the walker has a path, after its state
    assert (walker.state + SHOOTER_PATH, 2) in lvl.pointers
    assert lvl.heap[walker.state + SHOOTER_STATE] == 2
    assert not any(at == dozer.state + SHOOTER_PATH for at, _ in lvl.pointers)
    # it, its shot and what the shot bursts into
    assert set(lvl.models) >= {186, 197, 458, 459}
    assert len(lvl.models[186].anims) == 13
    with pytest.raises(FormatError, match="needs 2 or more points"):
        import_gltf(chest_doc(21, S={"type": 186, "range": 12}).gltf())
    with pytest.raises(FormatError, match="does not run a shooter"):
        import_gltf(chest_doc(22, S={"type": 186}).gltf())


def test_followers_ride_any_parent() -> None:
    from indigo.actor_kinds import FOLLOW_ACTIVE, FOLLOW_PARENT, FOLLOW_POS

    doc = chest_doc(12, Chest={"type": 194}, A={"type": 13, "parent": "Chest"},
                    B={"type": 13, "parent": "Chest", "drop_kind": 87})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    chest, a, b = lvl.actors
    for f in (a, b):
        assert struct.unpack_from("<i", lvl.heap, f.state + FOLLOW_PARENT)[0] == 0
        assert struct.unpack_from("<3i", lvl.heap, f.state + FOLLOW_POS) == f.pos
        assert struct.unpack_from("<i", lvl.heap, f.state + FOLLOW_ACTIVE)[0] == 1
    assert (a.bytes_["drop_kind"], b.bytes_["drop_kind"]) == (85, 87)
    assert 13 not in lvl.models  # unseen
    with pytest.raises(FormatError, match="name its parent"):
        import_gltf(chest_doc(12, Chest={"type": 194}, A={"type": 13}).gltf())
    with pytest.raises(FormatError, match="does not run a follower"):
        import_gltf(chest_doc(13, Chest={"type": 194}, A={"type": 13, "parent": "Chest"}).gltf())


def test_seed_pods_open_on_a_hit() -> None:
    doc = chest_doc(13, Pod={"type": 329}, Big={"type": 329, "drop_kind": 87})
    lvl = import_gltf(doc.gltf()).level
    pod, big = lvl.actors
    assert (pod.bytes_["drop_kind"], big.bytes_["drop_kind"]) == (85, 87)
    assert set(lvl.models) >= {329, 67, 68, 69}
    m = lvl.models[329]
    assert isinstance(m, model.Model) and len(m.anims) == 2
    with pytest.raises(FormatError, match="does not run a seed pod"):
        import_gltf(chest_doc(12, Pod={"type": 329}).gltf())


def test_spin_chests_carry_their_lids() -> None:
    lvl = import_gltf(chest_doc(21, Chest={"type": 390}).gltf()).level
    (chest,) = lvl.actors
    assert chest.bytes_["drop_kind"] == 86
    assert set(lvl.models) >= {390, 392, 309, 310, 311}
    lid = lvl.models[392]
    assert isinstance(lid, model.Model) and lid.collision == [None] * 8  # hits reach the chest
    with pytest.raises(FormatError, match="does not run a spin chest"):
        import_gltf(chest_doc(22, Chest={"type": 390}).gltf())


def test_save_hosts_name_their_statue_and_checkpoint() -> None:
    from indigo.actor_kinds import SAVE_ANCHOR, SAVE_ARMER, STATUE_PARTNER

    doc = chest_doc(11, Point={"type": 331},
                    Statue={"type": 250, "cutscene": False, "checkpoint": "Point"},
                    Host={"type": 110})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    point, statue, host = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, statue.state + STATUE_PARTNER)[0] == 0
    assert struct.unpack_from("<2i", lvl.heap, host.state + SAVE_ARMER) == (1, 0)
    assert SAVE_ANCHOR == SAVE_ARMER + 4
    assert host.bytes_["cull_radius"] == 0  # hidden until it pops in
    m = lvl.models[110]
    assert isinstance(m, model.Model) and m.collision == [None] * 8
    # a statue without a checkpoint names none
    lone = import_gltf(chest_doc(11, Statue={"type": 250, "cutscene": False}).gltf()).level
    assert struct.unpack_from("<i", lone.heap, lone.actors[0].state + STATUE_PARTNER)[0] == -1
    wrong = chest_doc(11, Chest={"type": 194}, Statue={"type": 250, "checkpoint": "Chest"})
    with pytest.raises(FormatError, match="'Chest' is type 194"):
        import_gltf(wrong.gltf())


def test_respawners_bring_a_type_back_home() -> None:
    from indigo.actor_kinds import RESPAWN_PERIOD, RESPAWN_TYPE

    doc = chest_doc(12, Hop={"type": 412}, Back={"type": 323, "respawns": 412, "period": 30})
    lvl = import_gltf(doc.gltf()).level
    hop, back = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, hop.state) == hop.pos  # its home
    assert struct.unpack_from("<i", lvl.heap, back.state + RESPAWN_TYPE)[0] == 412
    assert struct.unpack_from("<i", lvl.heap, back.state + RESPAWN_PERIOD)[0] == 30
    assert 323 not in lvl.models
    with pytest.raises(FormatError, match="respawns` is one of"):
        import_gltf(chest_doc(12, Back={"type": 323}).gltf())
    with pytest.raises(FormatError, match="respawns` is one of"):
        import_gltf(chest_doc(12, Back={"type": 323, "respawns": 194}).gltf())


def test_circling_birds_perch_at_home_and_stop_nothing() -> None:
    lvl = import_gltf(chest_doc(23, Bird={"type": 213}).gltf()).level
    (bird,) = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, bird.state) == bird.pos
    assert bird.bytes_["drop_kind"] == 16  # a butterfly
    m = lvl.models[213]
    assert isinstance(m, model.Model) and len(m.anims) == 5
    coll = m.blocks[m.collision[0].block] if m.collision[0] else None
    assert isinstance(coll, mesh.CollisionModel)
    assert coll.shapes[0].flags & mesh.SHAPE_PASS_THROUGH  # its model.toml's solid = false
    with pytest.raises(FormatError, match="does not run a circling bird"):
        import_gltf(chest_doc(22, Bird={"type": 213}).gltf())


def test_bolt_guards_watch_or_run_their_path() -> None:
    from indigo.actor_kinds import BGUARD_CUE, BGUARD_LINK, BGUARD_PATH, BGUARD_RANGE, BGUARD_STATE

    doc = chest_doc(41, Guard={"type": 35}, Runner={"type": 35, "path": "A, B", "range": 9})
    doc.node(name="A", translation=[3, 0, 0])
    doc.node(name="B", translation=[5, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    guard, runner = lvl.actors
    word = lambda a, at: struct.unpack_from("<i", lvl.heap, a.state + at)[0]  # noqa: E731
    assert (word(guard, BGUARD_CUE), word(guard, BGUARD_LINK)) == (0, -1)
    assert (word(runner, BGUARD_CUE), word(runner, BGUARD_RANGE)) == (1, 9)
    assert (runner.state + BGUARD_PATH, 1) in lvl.pointers  # its path, after its state
    assert word(runner, BGUARD_PATH) == runner.state + BGUARD_STATE
    m = lvl.models[35]
    assert isinstance(m, model.Model) and len(m.anims) == 7
    assert {494, 93} <= set(lvl.models)
    with pytest.raises(FormatError, match="does not run a bolt guard"):
        import_gltf(chest_doc(40, Guard={"type": 35}).gltf())


def test_spinners_shove_with_their_model() -> None:
    lvl = import_gltf(chest_doc(14, Beetle={"type": 349}).gltf()).level
    m = lvl.models[349]
    assert isinstance(m, model.Model) and len(m.anims) == 11
    coll = m.blocks[m.collision[1].block] if m.collision[1] else None
    assert isinstance(coll, mesh.CollisionModel)
    assert coll.shapes[1].radius == 640  # its shove knocks the player back, as the originals'
    shove = m.blocks[m.anims[5] or 0]
    assert isinstance(shove, model.ActorAnim)
    assert [f.aux for f in shove.frames] == [0] * 12 + [1] * 4 + [0] * 9
    with pytest.raises(FormatError, match="does not run a spinner"):
        import_gltf(chest_doc(11, Beetle={"type": 349}).gltf())


def test_sentries_share_an_alert_word() -> None:
    from indigo.actor_kinds import SENTRY_ALERT, SENTRY_STATE

    lvl = import_gltf(chest_doc(11, A={"type": 121}, B={"type": 121}).gltf()).level
    a, b = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, a.state) == a.pos  # its home
    for x in (a, b):
        assert (
            struct.unpack_from("<i", lvl.heap, x.state + SENTRY_ALERT)[0] == a.state + SENTRY_STATE
        )
    assert len(lvl.models[121].anims) == 5
    with pytest.raises(FormatError, match="does not run a sentry"):
        import_gltf(chest_doc(12, A={"type": 121}).gltf())


def test_patrol_wards_guard_patrol_or_ring() -> None:
    from indigo.actor_kinds import WARD_LINK, WARD_PATH, WARD_RADIUS, WARD_ROLE, WARD_STATE

    ring = {"type": 23, "path": "A, B", "link": "Chest"}
    doc = chest_doc(13, Guard={"type": 23}, Patrol={"type": 23, "path": "A, B"}, Ring=ring,
                    Chest={"type": 194})  # fmt: skip
    doc.node(name="A", translation=[3, 0, 0])
    doc.node(name="B", translation=[5, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    guard, patrol, ring, _ = lvl.actors
    word = lambda a, at: struct.unpack_from("<i", lvl.heap, a.state + at)[0]  # noqa: E731
    assert (word(guard, WARD_ROLE), word(guard, WARD_LINK)) == (0, -1)
    assert struct.unpack_from("<3i", lvl.heap, guard.state) == guard.pos  # its home
    assert (word(patrol, WARD_ROLE), word(patrol, WARD_RADIUS)) == (1, 2048)
    assert word(patrol, WARD_PATH) == patrol.state + WARD_STATE
    assert (word(ring, WARD_ROLE), word(ring, WARD_LINK)) == (2, 3)
    assert len(lvl.models[23].anims) == 10
    with pytest.raises(FormatError, match="give it a path"):
        import_gltf(chest_doc(13, Ring={"type": 23, "link": "Chest"}, Chest={"type": 194}).gltf())


def test_quiet_roaming_rams_run_in_level_43() -> None:
    doc = chest_doc(43, Ram={"type": 453, "path": "Ram, End"})
    doc.node(name="End", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    (ram,) = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, ram.state) == ram.pos  # its first waypoint
    assert len(lvl.models[453].anims) == 5
    with pytest.raises(FormatError, match="does not run a quiet roaming ram"):
        import_gltf(chest_doc(40, Ram={"type": 453, "path": "Ram"}).gltf())


def test_tethered_guards_stand_free_or_bound() -> None:
    from indigo.actor_kinds import TGUARD_CMD, TGUARD_OWNER

    doc = chest_doc(33, G={"type": 66}, C={"type": 194}, B={"type": 66, "owner": "C"})
    lvl = import_gltf(doc.gltf()).level
    g, _, b = lvl.actors
    assert struct.unpack_from("<7i", lvl.heap, g.state) == (0, 0, 0, -1, 0, 0, 0)
    assert struct.unpack_from("<2i", lvl.heap, b.state + TGUARD_OWNER) == (1, 1)  # bound to C
    assert struct.unpack_from("<i", lvl.heap, g.state + TGUARD_CMD)[0] == 0
    m = lvl.models[66]
    assert isinstance(m, model.Model) and len(m.anims) == 10


def test_soldiers_patrol_guard_and_run_to_their_posts() -> None:
    from indigo.actor_kinds import (
        SOLDIER_HOME,
        SOLDIER_KIND,
        SOLDIER_LINK,
        SOLDIER_PATH,
        SOLDIER_STATE,
        SOLDIER_VOL,
        TRIGGER_BOX,
    )

    doc = chest_doc(
        20,
        P={"type": 214, "path": "P, Spawn"},
        B={"type": 216, "role": 10, "trigger": "Ground"},
        H={"type": 216, "role": 5, "link": "Post"},
        Post={"type": 146},
    )
    lvl = import_gltf(doc.gltf()).level
    p, b, h, _ = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, p.state + SOLDIER_PATH)[0] == p.state + SOLDIER_STATE
    # its wander and chase homes where it stands
    assert struct.unpack_from("<3i", lvl.heap, h.state) == h.pos
    assert struct.unpack_from("<3i", lvl.heap, h.state + SOLDIER_HOME) == h.pos
    assert struct.unpack_from("<2i", lvl.heap, h.state + SOLDIER_LINK) == (3, -1)
    assert struct.unpack_from("<i", lvl.heap, b.state + SOLDIER_KIND)[0] == 10
    box = struct.unpack_from("<6i", lvl.heap, b.state + SOLDIER_VOL)
    assert box[3] > 0 and len(lvl.heap[b.state : b.state + SOLDIER_VOL + TRIGGER_BOX]) == 0x80
    assert len(lvl.models[214].anims) == 0x12
    with pytest.raises(FormatError, match="patrols: give it a `path`"):
        import_gltf(chest_doc(20, S={"type": 214}).gltf())
    with pytest.raises(FormatError, match="role 5 needs its post or cannon"):
        import_gltf(chest_doc(20, S={"type": 214, "role": 5}).gltf())
    with pytest.raises(FormatError, match="role 7; one of"):
        import_gltf(chest_doc(20, S={"type": 214, "role": 7}).gltf())


def test_fireball_cannons_take_their_crews_and_marks() -> None:
    from indigo.actor_kinds import FBCANNON_LINK, FBCANNON_RIVAL, SOLDIER_LINK, SOLDIER_LINK2

    doc = chest_doc(
        20,
        G={"type": 214, "role": 8, "link": "C"},
        C={"type": 225, "link": "G"},
        D={"type": 216, "role": 3, "link": "E", "rival": "G"},
        E={"type": 225, "link": "D"},
    )
    lvl = import_gltf(doc.gltf()).level
    g, c, d, e = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, g.state + SOLDIER_LINK)[0] == 1
    assert struct.unpack_from("<2i", lvl.heap, c.state + FBCANNON_LINK) == (0, -1)
    assert struct.unpack_from("<2i", lvl.heap, d.state + SOLDIER_LINK) == (3, 0)
    assert {237, 458, 459} <= set(lvl.models) and len(lvl.models[225].anims) == 4
    with pytest.raises(FormatError, match="must name it back"):
        import_gltf(chest_doc(20, G={"type": 214, "role": 1}, C={"type": 225, "link": "G"}).gltf())
    with pytest.raises(FormatError, match="needs the soldier it duels"):
        import_gltf(chest_doc(20, G={"type": 214, "role": 3, "link": "C"},
                              C={"type": 225, "link": "G"}).gltf())  # fmt: skip
    rivals = chest_doc(
        20,
        G={"type": 214, "role": 3, "link": "C", "rival": "H"},
        C={"type": 225, "link": "G", "rival": "K"},
        H={"type": 214, "role": 3, "link": "K", "rival": "G"},
        K={"type": 225, "link": "H", "rival": "C"},
    )
    lvl = import_gltf(rivals.gltf()).level
    assert struct.unpack_from("<i", lvl.heap, lvl.actors[1].state + FBCANNON_RIVAL)[0] == 3
    assert struct.unpack_from("<i", lvl.heap, lvl.actors[0].state + SOLDIER_LINK2)[0] == 2


def test_guard_captains_keep_their_posts() -> None:
    from indigo.actor_kinds import GCAPTAIN_PARTNER, GCAPTAIN_PATH, GCAPTAIN_POST, GCAPTAIN_STATE

    doc = chest_doc(
        31,
        F={"type": 253},
        L={"type": 253, "post": 1, "path": "L, Spawn", "group": 0},
        S={"type": 253, "post": 0, "partner": "H"},
        H={"type": 271},
    )
    lvl = import_gltf(doc.gltf()).level
    f, look, s, _ = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, f.state) == f.pos
    assert struct.unpack_from("<i", lvl.heap, f.state + GCAPTAIN_POST)[0] == 3
    assert struct.unpack_from("<i", lvl.heap, look.state + GCAPTAIN_PATH)[0] == (
        look.state + GCAPTAIN_STATE
    )
    assert struct.unpack_from("<i", lvl.heap, s.state + GCAPTAIN_PARTNER)[0] == 3
    with pytest.raises(FormatError, match="needs a `path`"):
        import_gltf(chest_doc(31, L={"type": 253, "post": 1}).gltf())
    with pytest.raises(FormatError, match="walks between 4 `path` points"):
        import_gltf(chest_doc(31, P={"type": 253, "post": 4, "path": "P, Spawn"}).gltf())
    with pytest.raises(FormatError, match="needs its shepherd or villager"):
        import_gltf(chest_doc(31, S={"type": 253, "post": 0}).gltf())


def test_villagers_talk_and_run() -> None:
    from indigo.actor_kinds import VIL_ANIM, VIL_FLEE, VIL_FRIEND, VIL_LINK, VIL_PATH

    a = {"type": 270, "role": 2, "partner": "B", "path": "A, Spawn", "drives": "Gate"}
    b = {"type": 270, "role": 2, "partner": "A", "path": "B, Spawn", "friend": "A",
         "flee": 5, "drives": "Gate"}  # fmt: skip
    lvl = import_gltf(_driven_doc(30, A=a, B=b).gltf()).level
    va, vb = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, va.state + VIL_PATH)[0] == va.state + 0x58
    assert struct.unpack_from("<2i", lvl.heap, vb.state + VIL_FRIEND) == (0, 0)
    assert struct.unpack_from("<i", lvl.heap, va.state + VIL_LINK)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, vb.state + VIL_FLEE)[0] == 5
    assert struct.unpack_from("<i", lvl.heap, va.state + VIL_ANIM)[0] == 2  # 1 + its index
    with pytest.raises(FormatError, match="runs off between its `path`'s points"):
        import_gltf(_driven_doc(30, A={"type": 270, "role": 1, "drives": "Gate"}).gltf())
    with pytest.raises(FormatError, match="talks in turn with its `partner`"):
        lone = {k: v for k, v in a.items() if k != "partner"}
        import_gltf(_driven_doc(30, A=lone).gltf())


def test_post_grabbers_share_their_groups_slot() -> None:
    from indigo.actor_kinds import ASENTRY_LINK, PGRAB_LINK, PGRAB_SLOT, PGRAB_STATE

    doc = chest_doc(
        51,
        L={"type": 122},
        A={"type": 50, "link": "L", "group": 0},
        B={"type": 50, "link": "L", "group": 0},
        C={"type": 50},
        S={"type": 53, "link": "L"},
    )
    lvl = import_gltf(doc.gltf()).level
    _, a, b, c, s = lvl.actors
    slot = struct.unpack_from("<i", lvl.heap, a.state + PGRAB_SLOT)[0]
    assert slot == a.state + PGRAB_STATE
    assert struct.unpack_from("<i", lvl.heap, b.state + PGRAB_SLOT)[0] == slot
    assert struct.unpack_from("<i", lvl.heap, c.state + PGRAB_SLOT)[0] == c.state + PGRAB_STATE
    assert struct.unpack_from("<i", lvl.heap, a.state + PGRAB_LINK)[0] == 0
    assert struct.unpack_from("<i", lvl.heap, c.state + PGRAB_LINK)[0] == -1
    assert struct.unpack_from("<i", lvl.heap, s.state + ASENTRY_LINK)[0] == 0
    assert {51, 54, 155} <= set(lvl.models)


def test_boulder_throwers_and_gatekeepers_rouse_their_groups() -> None:
    from indigo.actor_kinds import (
        BTHROW_ALERT,
        BTHROW_BOX,
        BTHROW_FLAGS,
        BTHROW_HOME,
        BTHROW_PATH,
        BTHROW_RELEASE,
        BTHROW_STATE,
        BTHROW_WAKE,
        GKEEP_RELEASE,
        GKEEP_STATE,
    )

    doc = chest_doc(
        43,
        K={"type": 101, "wake": 1, "alert": 1, "group": 0},
        T={"type": 100, "group": 0},
        W={"type": 100, "advance": 1, "path": "W, Spawn", "trigger": "Ground"},
    )
    lvl = import_gltf(doc.gltf()).level
    k, t, w = lvl.actors
    assert struct.unpack_from("<2i", lvl.heap, k.state + BTHROW_ALERT) == (1, -1)
    assert struct.unpack_from("<i", lvl.heap, k.state + BTHROW_WAKE)[0] == 1
    # a group shares its release word: the first one's, after its state
    shared = struct.unpack_from("<i", lvl.heap, k.state + GKEEP_RELEASE)[0]
    assert shared == k.state + GKEEP_STATE
    assert struct.unpack_from("<i", lvl.heap, t.state + BTHROW_RELEASE)[0] == shared
    assert struct.unpack_from("<3i", lvl.heap, t.state + BTHROW_HOME) == t.pos
    assert struct.unpack_from("<i", lvl.heap, w.state + BTHROW_FLAGS)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, w.state + BTHROW_PATH)[0] == w.state + BTHROW_STATE
    assert struct.unpack_from("<i", lvl.heap, w.state + BTHROW_BOX + 0xC)[0] > 0
    assert 57 in lvl.models
    with pytest.raises(FormatError, match="walks its `path`: give it one"):
        import_gltf(chest_doc(43, W={"type": 100, "advance": 1}).gltf())


def test_lunging_guards_lunge_big_or_small() -> None:
    from indigo.actor_kinds import (
        BLGUARD_FOLLOW,
        BLGUARD_STATE,
        LGUARD_FLAGS,
        LGUARD_KIND,
        LGUARD_PATH,
        LGUARD_STATE,
    )

    doc = chest_doc(
        50,
        A={"type": 92},
        B={"type": 130, "big": 0, "advance": 1, "path": "B, Spawn"},
    )
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, a.state + LGUARD_KIND)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, b.state + LGUARD_KIND)[0] == 0
    assert struct.unpack_from("<i", lvl.heap, b.state + LGUARD_FLAGS)[0] == 2
    assert struct.unpack_from("<i", lvl.heap, b.state + LGUARD_PATH)[0] == b.state + BLGUARD_STATE
    assert struct.unpack_from("<2i", lvl.heap, b.state + BLGUARD_FOLLOW) == (-1, -1)
    assert len(lvl.heap[a.state :]) >= LGUARD_STATE
    # the big strike and the small lunge carry hurt spheres of their own
    m = lvl.models[92]
    assert m.collision[1] is not None and m.collision[2] is not None
    with pytest.raises(FormatError, match="walks its `path`: give it one"):
        import_gltf(chest_doc(50, A={"type": 92, "advance": 1}).gltf())
    with pytest.raises(FormatError, match="cues its comet cannon"):
        import_gltf(chest_doc(50, A={"type": 92, "reach": 0x2000}).gltf())


def test_comet_cannons_answer_their_guards() -> None:
    from indigo.actor_kinds import CCANNON_LINK, CCANNON_STATE, LGUARD_CUE

    doc = chest_doc(
        50, G={"type": 92, "reach": 0x2000, "partner": "C"}, C={"type": 91, "link": "G"}
    )
    lvl = import_gltf(doc.gltf()).level
    g, c = lvl.actors
    assert struct.unpack_from("<2i", lvl.heap, g.state + LGUARD_CUE) == (0x2000, 1)
    assert struct.unpack_from("<i", lvl.heap, c.state + CCANNON_LINK)[0] == 0
    assert len(lvl.heap) >= c.state + CCANNON_STATE
    assert {77, 104} <= set(lvl.models)


def test_barrel_holders_and_hatches() -> None:
    from indigo.actor_kinds import BARREL_LINK, HATCH_KIND, HOLDER_LINK

    doc = chest_doc(
        61,
        M={"type": 199, "link": "B"},
        B={"type": 202, "link": "M"},
        T={"type": 201, "link": "N"},
        N={"type": 207, "link": "T"},
        H={"type": 154, "armored": 1},
        C={"type": 200, "link": "H"},
    )
    lvl = import_gltf(doc.gltf()).level
    m, b, t, n, h, c = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, m.state + HOLDER_LINK)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, b.state + BARREL_LINK)[0] == 0
    assert struct.unpack_from("<i", lvl.heap, t.state + HOLDER_LINK)[0] == 3
    assert struct.unpack_from("<i", lvl.heap, n.state + BARREL_LINK)[0] == 2
    assert struct.unpack_from("<i", lvl.heap, h.state + HATCH_KIND)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, c.state + HOLDER_LINK)[0] == 4
    assert {202, 207, 310} <= set(lvl.models)
    with pytest.raises(FormatError, match="must name it back"):
        import_gltf(chest_doc(61, M={"type": 199, "link": "B"}, B={"type": 202}).gltf())


def test_fleeing_walkers_take_four_routes() -> None:
    from indigo.actor_kinds import FWALK_MODE, FWALK_RANGE, FWALK_STATE

    doc = chest_doc(32, W={"type": 305, "path": "W, Spawn; Spawn, W", "range": 0x800, "phase": 2})
    lvl = import_gltf(doc.gltf()).level
    (w,) = lvl.actors
    paths = struct.unpack_from("<4i", lvl.heap, w.state)
    # the last route repeats, a copy each
    assert paths[0] == w.state + FWALK_STATE and paths[2] - paths[1] == paths[3] - paths[2]
    assert struct.unpack_from("<i", lvl.heap, w.state + FWALK_MODE)[0] == 2
    assert struct.unpack_from("<i", lvl.heap, w.state + FWALK_RANGE)[0] == 0x800


def test_portal_names_hold_a_level_index() -> None:
    lvl = import_gltf(chest_doc(20, S={"type": 1, "names": 23}).gltf()).level
    (sign,) = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, sign.state)[0] == 9  # level 23's index
    assert sign.bytes_["cull_radius"] == 0
    with pytest.raises(FormatError, match="names 17; one of"):
        import_gltf(chest_doc(20, S={"type": 1, "names": 17}).gltf())


def test_alarm_post_guards_walk_between_posts() -> None:
    from indigo.actor_kinds import APGUARD_PARTNER, APGUARD_STATE

    route = "G, Spawn, M; G, Spawn, M"
    doc = chest_doc(14, G={"type": 314, "path": route, "partner": "M"},
                    M={"type": 314, "path": route})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    g, _ = lvl.actors
    walk, posts = struct.unpack_from("<2i", lvl.heap, g.state)
    assert walk == g.state + APGUARD_STATE and lvl.heap[posts] == 3
    # the walk nodes nearest posts 1 and 2 (Spawn stands where G does: the first wins)
    assert struct.unpack_from("<2i", lvl.heap, g.state + 8) == (0, 2)
    assert struct.unpack_from("<i", lvl.heap, g.state + APGUARD_PARTNER)[0] == 1


def test_path_runners_hold_their_run_and_way_home() -> None:
    from indigo.actor_kinds import PRUNNER_MODE, PRUNNER_STATE, PRUNNER_TARGET

    route = "G, Spawn, G; Spawn, B"
    doc = chest_doc(43, G={"type": 293, "path": route, "partner": "B", "trigger": "Ground"},
                    B={"type": 100})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    g = lvl.actors[0]
    run, home = struct.unpack_from("<2i", lvl.heap, g.state + 4)
    assert run == g.state + PRUNNER_STATE and (lvl.heap[run], lvl.heap[home]) == (3, 2)
    assert struct.unpack_from("<i", lvl.heap, g.state + PRUNNER_TARGET)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, g.state + PRUNNER_MODE)[0] == 1  # waits for its box


def test_chunk_operators_drive_a_paced_animation() -> None:
    from indigo.actor_kinds import CHUNKOP_ANCHOR, CHUNKOP_FAR_STEP, CHUNKOP_SPARK, CHUNKOP_STATE
    from indigo.builder import STEP_HALT
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/chunk_operators/level.gltf"))
    lvl = imp.level
    op = lvl.actors[imp.actors["Operator"]]
    tag, rides, anchor = struct.unpack_from("<3i", lvl.heap, op.state)
    assert (rides, anchor) == (0, op.state + CHUNKOP_STATE) and CHUNKOP_ANCHOR == 8
    spark = struct.unpack_from("<i", lvl.heap, op.state + CHUNKOP_SPARK)[0]
    assert spark == imp.actors["GateMark2"]
    # halted at its first key and, at the step the operator looks for, its last
    (mover,) = [m for m in lvl.movers if m.tag == tag]
    halts = [k for k, s in enumerate(mover.steps()) if s.ctl & STEP_HALT]
    assert halts == [0, CHUNKOP_FAR_STEP]


def test_runner_spawners_hold_their_runners_path() -> None:
    from indigo.actor_kinds import RSPAWNER_STATE

    doc = chest_doc(32, G={"type": 303, "path": "G, Spawn"}, B={"type": 303, "path": "B, G",
                    "target": "G"})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    path, *_, target = struct.unpack_from("<5i", lvl.heap, lvl.actors[0].state)
    assert (path, target) == (lvl.actors[0].state + RSPAWNER_STATE, -1)
    assert struct.unpack_from("<5i", lvl.heap, lvl.actors[1].state)[4] == 0
    assert 304 in lvl.models


def test_carriers_lead_along_paths_or_escort() -> None:
    from indigo.actor_kinds import CARRIER_HOME, CARRIER_LEAD, CARRIER_PATH0, CARRIER_STATE

    doc = chest_doc(32, G={"type": 109, "path": "G, Spawn; Spawn, B, G"},
                    B={"type": 109, "escorts": 2, "leader": "G"})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    lead, escort = lvl.actors
    ways = struct.unpack_from("<4i", lvl.heap, lead.state + 4)
    assert [lvl.heap[w] for w in ways] == [3, 0, 0, 2]  # the ways home, then the way out
    assert ways[3] == lead.state + CARRIER_STATE and CARRIER_PATH0 == 0x10
    assert struct.unpack_from("<3i", lvl.heap, lead.state + CARRIER_HOME) == lead.pos
    assert struct.unpack_from("<i", lvl.heap, escort.state)[0] == 2
    assert struct.unpack_from("<i", lvl.heap, escort.state + CARRIER_LEAD)[0] == 0
    with pytest.raises(FormatError, match="needs a `path`"):
        import_gltf(chest_doc(32, G={"type": 109}).gltf())
    with pytest.raises(FormatError, match="needs the `leader`"):
        import_gltf(chest_doc(32, G={"type": 109, "escorts": 1}).gltf())


def test_exit_gated_props_await_an_actor() -> None:
    from indigo.actor_kinds import EXITPROP_FAR_STEP
    from indigo.builder import STEP_HALT
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/gated_hall/level.gltf"))
    lvl = imp.level
    prop = lvl.actors[imp.actors["Opener"]]
    tag, started, awaits = struct.unpack_from("<3i", lvl.heap, prop.state)
    (mover,) = [m for m in lvl.movers if m.tag == tag]
    assert (started, awaits) == (0, imp.actors["Gem"])
    halts = [k for k, s in enumerate(mover.steps()) if s.ctl & STEP_HALT]
    assert halts == [0, EXITPROP_FAR_STEP]


def test_ambient_sounds_pick_a_sound() -> None:
    from indigo.actor_kinds import AMBIENT_STATE

    doc = chest_doc(11, G={"type": 286, "sound": 2, "range": 16, "path": "G, Spawn"},
                    B={"type": 286})  # fmt: skip
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, a.state) == (2, 16, a.state + AMBIENT_STATE)
    assert struct.unpack_from("<3i", lvl.heap, b.state) == (0, 8, 0)
    with pytest.raises(FormatError, match="travels its `path`"):
        import_gltf(chest_doc(11, G={"type": 286, "sound": 2}).gltf())
    with pytest.raises(FormatError, match="sound 5"):
        import_gltf(chest_doc(11, G={"type": 286, "sound": 5}).gltf())


def test_static_props_draw_with_their_own_models() -> None:
    from indigo.actor_kinds import KINDS, STATIC_PROPS

    types = [t for ts in STATIC_PROPS.values() for t in ts]
    assert len(types) == len(set(types)) == 27 and all(t in KINDS for t in types)
    imp = import_gltf(
        chest_doc(43, G={"type": 354}, B={"type": 486, "model": "actors/bush"}).gltf()
    )
    assert {354, 486} <= set(imp.level.models)


def test_vault_keys_open_their_lock() -> None:
    from indigo.actor_kinds import VAULTKEY_ANIM, VAULTKEY_BOX, VAULTKEY_HOLDER
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/vault/level.gltf"))
    lvl = imp.level
    key = lvl.actors[imp.actors["Key"]]
    (tag,) = struct.unpack_from("<i", lvl.heap, key.state + VAULTKEY_ANIM)
    assert [m.tag for m in lvl.movers] == [tag]
    holder, lock, seen = struct.unpack_from("<3i", lvl.heap, key.state + VAULTKEY_HOLDER)
    assert (holder, lock, seen) == (imp.actors["Critter"], imp.actors["Lock"], 0)
    assert struct.unpack_from("<2i", lvl.heap, key.state + VAULTKEY_BOX + 0xC) == (1433, 1843)


def test_hub_path_gates_open_the_path_chosen() -> None:
    from indigo.actor_kinds import PATHGATE_FAR_STEP
    from indigo.builder import STEP_HALT
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/nexus/level.gltf"))
    movers = sorted(imp.level.movers, key=lambda m: m.tag)
    assert [m.tag for m in movers] == [0, 1]
    for m in movers:
        halts = [k for k, s in enumerate(m.steps()) if s.ctl & STEP_HALT]
        assert halts[-1] == PATHGATE_FAR_STEP


def test_loot_thieves_fly_two_routes_or_four() -> None:
    from indigo.actor_kinds import (
        THIEF_ANIM,
        THIEF_CUR,
        THIEF_ON_RING,
        THIEF_RING,
        loot_thief_state,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/heist/level.gltf"))
    lvl = imp.level
    fan = min(m.tag for m in lvl.movers)  # undriven: it turns from the start
    for name, ring, points in (("Sneak", 1, 3), ("Flyer", 0, 2)):
        st = lvl.actors[imp.actors[name]].state
        word = lambda at, st=st: struct.unpack_from("<i", lvl.heap, st + at)[0]  # noqa: E731
        assert (word(THIEF_ON_RING), word(THIEF_ANIM)) == (ring, fan)
        assert lvl.heap[word(THIEF_RING)] == points
        count, cur = lvl.heap[word(THIEF_CUR)], lvl.heap[word(THIEF_CUR) + 1]
        assert (count, cur) == (2, 1) if ring else (count > 12 and cur == 0)
    with pytest.raises(FormatError, match="two routes"):
        loot_thief_state([[(0, 0, 0), (0, 0x400, 0)]])


def test_masked_healer_lays_out_his_rounds() -> None:
    from indigo.actor_kinds import (
        HEALER_CAM,
        HEALER_CHAIN,
        HEALER_NODE,
        HEALER_PATH,
        masked_healer_state,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/clinic/level.gltf"))
    lvl = imp.level
    st = lvl.actors[imp.actors["Healer"]].state
    assert struct.unpack_from("<3i", lvl.heap, st + HEALER_NODE) == (0, 1, 2)
    path, cam = struct.unpack_from("<2i", lvl.heap, st + HEALER_PATH)
    assert HEALER_CAM == HEALER_PATH + 4 and (lvl.heap[path], lvl.heap[cam]) == (4, 2)
    assert struct.unpack_from("<i", lvl.heap, st + HEALER_CHAIN) == (imp.actors["Purse1"],)
    assert sorted(m.tag for m in lvl.movers) == [0, 1, 2]  # a gate a round
    with pytest.raises(FormatError, match="four routes"):
        masked_healer_state([[(0, 0, 0)]])


def test_storm_wizard_lays_out_his_rounds() -> None:
    from indigo.actor_kinds import (
        STORM_WIZARD_ANIM,
        STORM_WIZARD_CHAIN,
        STORM_WIZARD_PATHS,
        storm_wizard_state,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/storm/level.gltf"))
    lvl = imp.level
    st = lvl.actors[imp.actors["Wizard"]].state
    word = lambda at: struct.unpack_from("<i", lvl.heap, st + at)[0]  # noqa: E731
    assert [lvl.heap[word(STORM_WIZARD_PATHS + 4 * k)] for k in range(1, 5)] == [1, 1, 2, 2]
    assert (word(STORM_WIZARD_ANIM), word(STORM_WIZARD_CHAIN)) == (0, imp.actors["Purse1"])
    assert [m.tag for m in lvl.movers] == [0]
    assert {37, 39} <= set(lvl.models)
    assert struct.unpack_from(
        "<i", storm_wizard_state([[(0, 0, 0)]] * 4)[0], STORM_WIZARD_ANIM
    ) == (-1,)
    with pytest.raises(FormatError, match="four routes"):
        storm_wizard_state([[(0, 0, 0)]])


def test_jester_rests_on_the_nodes_his_code_names() -> None:
    from indigo.actor_kinds import JESTER_LEGS, jester_state

    ends = [(0x1000 * k, 0, 0) for k in range(1, 8)]
    data, pointers = jester_state([[p] for p in ends])
    at = pointers[0]
    nodes = [struct.unpack_from("<3i", data, at + 8 + 16 * k) for k in range(data[at])]
    assert [nodes[k] for k in (2, 5, 6, 9, 10, 12, len(nodes) - 1)] == ends
    assert nodes[3:5] == [(0x1555, 0, 0), (0x1AAA, 0, 0)]  # hops filled in evenly
    with pytest.raises(FormatError, match="takes 7 routes"):
        jester_state([ends])
    with pytest.raises(FormatError, match="route 3 takes 1 points at most"):
        jester_state(
            [[p] * (n + 1) if n == 1 else [p] for p, n in zip(ends, JESTER_LEGS, strict=True)]
        )


def test_gatekeepers_call_the_throwers_circling_them() -> None:
    from indigo.actor_kinds import (
        BTHROW_COMMAND,
        BTHROW_PARTNER,
        GKEEP_BOX,
        GKEEP_COMMAND,
        GKEEP_COUNT,
        GKEEP_KEYS,
        GKEEP_MODE,
        GKEEP_RANGE,
        THROWER_ANIM,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/callers/level.gltf"))
    lvl, at = imp.level, imp.actors
    words = lambda who, off, n=1: struct.unpack_from(  # noqa: E731
        f"<{n}i", lvl.heap, lvl.actors[at[who]].state + off
    )
    assert set(words("Caller", GKEEP_KEYS, 2)) == {at["Left"], at["Right"]}
    assert (*words("Caller", GKEEP_COUNT), *words("Caller", GKEEP_COMMAND)) == (2, 1)
    assert words("Caller", GKEEP_RANGE, 2) == (16, 16)
    assert (*words("Left", BTHROW_PARTNER), *words("Left", BTHROW_COMMAND)) == (at["Caller"], 1)
    assert words("Hopper", GKEEP_MODE) == (2,)
    near, far = (words("Hopper", GKEEP_BOX + 0x18 * k)[0] for k in range(2))
    assert near < far  # the first box is the nearer mesh's

    imp = import_level(Path("assets/levels/boulder_throwers/level.gltf"))
    keeper, thrower = (imp.level.actors[imp.actors[n]].state for n in ("Keeper", "Thrower"))
    anims = [
        struct.unpack_from("<i", imp.level.heap, s + THROWER_ANIM)[0] for s in (keeper, thrower)
    ]
    assert anims == [1, -1]

    keeper = {"type": 170}
    with pytest.raises(FormatError, match="2 at most"):
        rocks = {n: {"type": 102, "circles": "K"} for n in "ABC"}
        import_gltf(chest_doc(44, K=keeper, **rocks).gltf())
    with pytest.raises(FormatError, match="host levels \\[43\\]"):
        import_gltf(chest_doc(44, K={"type": 101}).gltf())
    with pytest.raises(FormatError, match="its `path`'s two points"):
        import_gltf(chest_doc(44, K={**keeper, "hops": "Ground, Ground"}).gltf())


def test_automaton_pods_share_their_groups_count() -> None:
    from indigo.actor_kinds import (
        AUTOMATON_STATE,
        BTHROW_CATCHER,
        BTHROW_COMMAND,
        BTHROW_PARTNER,
        GKEEP_COMMAND,
        POD_COUNT,
        POD_COUNTER,
        POD_PARTNER,
        automaton_check,
        automaton_state,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/foundry/level.gltf"))
    lvl = imp.level
    word = lambda who, at: struct.unpack_from(  # noqa: E731
        "<i", lvl.heap, lvl.actors[imp.actors[who]].state + at
    )[0]
    boss = imp.actors["Automaton"]
    counters = [word(f"Pod{c}", POD_COUNTER) for c in "ABCD"]
    assert counters[0] == counters[1] != counters[2] == counters[3]
    assert {(word(f"Pod{c}", POD_COUNT), word(f"Pod{c}", POD_PARTNER)) for c in "ABCD"} == {
        (2, boss)
    }
    assert (word("Thrower1", BTHROW_CATCHER), word("Thrower1", GKEEP_COMMAND)) == (boss, 2)
    assert (word("Thrower2", BTHROW_CATCHER), word("Thrower2", BTHROW_COMMAND)) == (boss, 2)
    assert word("Thrower1", BTHROW_PARTNER) == imp.actors["Thrower2"]
    assert sorted(m.tag for m in lvl.movers) == [4, 5]
    assert {48, 65, 70, 82, 93, 210} <= set(lvl.models)
    short = automaton_state([(0, 0, 0), (0x2000, 0, 0)])[0]
    assert len(short) > AUTOMATON_STATE and "staggers" in (automaton_check(short) or "")
    assert automaton_check(automaton_state([(0, 0, 0), (0x3000, 0, 0)])[0]) is None


def _rect(w: int, h: int, uv: tuple[float, float] | None, z: int = 0) -> list:
    """A w x h rectangle's two triangles, its image running ``uv`` over it."""
    from indigo.gltf_import import _Drawn

    at = [(0, 0, z), (w, 0, z), (w, h, z), (0, h, z)]
    u, v = uv or (0.0, 0.0)
    uvs = [(0.0, 0.0), (u, 0.0), (u, v), (0.0, v)]
    grey = (128, 128, 128)
    return [
        _Drawn(
            (at[a], at[b], at[c]),
            (uvs[a], uvs[b], uvs[c]),
            dict.fromkeys((at[a], at[b], at[c]), grey),
            0,
            0,
            None if uv is None else 0,
        )
        for a, b, c in ((0, 1, 2), (0, 2, 3))
    ]


def _area(tri: tuple) -> float:
    (ax, ay, _), (bx, by, _), (cx, cy, _) = tri
    return ((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2


def test_big_rectangles_are_cut_so_none_vanishes_underfoot() -> None:
    from indigo.gltf_import import _tiled

    out = _tiled(_rect(0x4000, 0x2800, None))
    assert len(out) == 2 * 4 * 3
    # all of it covered, still facing the same way
    assert sum(_area(d.tri) for d in out) == 0x4000 * 0x2800
    assert all(_area(d.tri) > 0 and math.dist(d.tri[0], d.tri[2]) < 0x1800 for d in out)
    small = _rect(0x1400, 0x1000, None)
    assert _tiled(small) == small


def test_a_mapped_rectangle_is_cut_where_its_image_repeats() -> None:
    from indigo.geom.uvbake import _norm
    from indigo.gltf_import import _tiled

    # an image every 2 m: cells of two repeats, all alike, and a last half one
    out = _tiled(_rect(0x4800, 0x1000, (9.0, 2.0)))
    assert len(out) == 2 * 5
    assert len({_norm(d.uvs) for d in out}) == 4
    # an image that does not repeat within a cell: whole
    once = _rect(0x4000, 0x4000, (1.0, 1.0))
    assert _tiled(once) == once


def test_a_rectangle_is_not_cut_where_a_neighbour_cannot_follow() -> None:
    from indigo.gltf_import import _tiled

    # a triangle leaning on its long side: corners along it would show as cracks
    rect = _rect(0x4000, 0x1000, None)
    lean = _rect(0x4000, 0x1000, None)[0]
    ends = ((0x4000, 0, 0), (0, 0, 0), (0x2000, -0x2000, 0))
    lean = replace(lean, tri=ends, color=dict.fromkeys(ends, (128, 128, 128)))
    assert _tiled([*rect, lean]) == [*rect, lean]


def test_a_vault_timer_counts_a_lift_and_stays_hidden() -> None:
    lvl = import_gltf(chest_doc(64, A={"type": 217}, B={"type": 217, "delay": 20}).gltf()).level
    assert [struct.unpack_from("<i", lvl.heap, a.state)[0] for a in lvl.actors] == [0x3C, 20]
    assert [a.bytes_["cull_radius"] for a in lvl.actors] == [0, 0]


def test_warlords_paths_reach_the_nodes_his_code_reads() -> None:
    from indigo.actor_kinds import (
        FOLLOW_FACER,
        WARLORD_DOOR_BOX,
        WARLORD_DROPS,
        WARLORD_GIVES,
        WARLORD_HOME,
        WARLORD_KEY,
        warlord_prizes,
        warlord_state,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/warlord_hall/level.gltf"))
    lvl = imp.level
    boss = lvl.actors[imp.actors["Warlord"]]
    word = lambda at: struct.unpack_from("<i", lvl.heap, boss.state + at)[0]  # noqa: E731
    node = lambda at, k: struct.unpack_from("<3i", lvl.heap, at + 8 + 16 * k)  # noqa: E731
    run, escape, film = word(0), word(4), word(8)
    assert [lvl.heap[p] for p in (run, escape, film)] == [13, 9, 1]
    assert node(run, 0) == imp.ref("R1") and node(run, 1) == imp.ref("R2")
    assert node(run, 12) == imp.ref("R3") and node(film, 0) == node(run, 11)
    assert node(escape, 6) == imp.ref("E2") and node(escape, 8) == imp.ref("F2")
    assert node(word(WARLORD_HOME), 0) == boss.pos
    assert (word(WARLORD_KEY), word(WARLORD_GIVES)) == (imp.actors["Key"], imp.actors["Warlord"])
    prizes = [imp.actors[f"Prize{k}"] for k in (1, 2, 3)]
    assert [word(WARLORD_DROPS + 4 * k) for k in range(3)] == prizes
    st = bytearray(0x4F00)
    struct.pack_into("<i", st, WARLORD_GIVES, 7)
    st = warlord_prizes(bytes(st), [6, 7])
    assert struct.unpack_from("<i", st, WARLORD_DROPS) == (6,)  # not the one he gives
    with pytest.raises(FormatError, match="at most 3"):
        warlord_prizes(bytes(0x4F00), [1, 2, 3, 4])
    assert word(WARLORD_DOOR_BOX + 0xC) == 3 * 1024  # half his doorway's width
    assert sorted(m.tag for m in lvl.movers if m.tag < 2) == [0, 1]
    assert FOLLOW_FACER in {m.mesh_slot for m in lvl.build().slot.data_ext.models}
    with pytest.raises(FormatError, match="three routes"):
        warlord_state([[(0, 0, 0)]])


def test_lanterns_and_flame_targets_may_drive_an_animation() -> None:
    from indigo.actor_kinds import LANTERN_CHUNK

    lamps = {"L": {"type": 122, "drives": "Gate"}, "M": {"type": 122}}
    lvl = import_gltf(_driven_doc(51, **lamps).gltf()).level
    lit, plain = (
        struct.unpack_from("<i", lvl.heap, a.state + LANTERN_CHUNK)[0] for a in lvl.actors
    )
    assert (lit, plain) == (2, -1)  # Raise: 1 + its index; none
    assert _mover(lvl, 2).head().flags == 2  # halted at its first pose
    lvl = import_gltf(_driven_doc(25, B={"type": 397, "drives": "Gate"}).gltf()).level
    assert struct.unpack_from("<3i", lvl.heap, lvl.actors[0].state) == (0, 2, 2)


def test_path_points_carry_their_pace_and_leap() -> None:
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/path_runners/level.gltf"))
    lvl = imp.level
    path = struct.unpack_from("<i", lvl.heap, lvl.actors[imp.actors["Runner"]].state + 4)[0]
    flags = [struct.unpack_from("<i", lvl.heap, path + 0x14 + 16 * k)[0] for k in range(3)]
    assert flags == [0, 1, 0xE0]  # RunMid a low jump, RunEnd a speed

    def runner(type_: int, **point: object) -> object:
        doc = chest_doc(43, R={"type": type_, "path": "A, B; B, C"})
        for k, name in enumerate("ABC"):
            doc.node(name=name, translation=[k, 0, 0], extras=point if name == "B" else {})
        return import_gltf(doc.gltf())

    runner(294, pace=0x40, leap="high")
    with pytest.raises(FormatError, match="leap 'up'; one of low, mid, high"):
        runner(294, leap="up")
    with pytest.raises(FormatError, match="a multiple of 4"):
        runner(294, pace=0x41)


def test_bog_gunners_patrol_and_rams_rouse_their_lookouts() -> None:
    from indigo.actor_kinds import (
        BOGGUN_PARTNER,
        BOGGUN_ROLE,
        CHARGER_STANCE,
        CHARGER_TARGET,
        RAM_KIND,
        RAM_PARTNER,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/bog_watch/level.gltf"))
    lvl, at = imp.level, imp.actors
    word = lambda who, off: struct.unpack_from(  # noqa: E731
        "<i", lvl.heap, lvl.actors[at[who]].state + off
    )[0]
    assert (word("Ram", RAM_KIND), word("Ram", RAM_PARTNER)) == (1, at["Lookout"])
    assert (word("Marcher", BOGGUN_ROLE), word("Marcher", BOGGUN_PARTNER)) == (1, at["Guard"])
    assert lvl.heap[word("Marcher", 0)] == 4  # its path's points
    assert (word("Guard", CHARGER_STANCE), word("Guard", CHARGER_TARGET)) == (3, at["Marcher"])
    with pytest.raises(FormatError, match="needs a path and its partner"):
        import_gltf(chest_doc(42, G={"type": 28, "role": 1}).gltf())
    with pytest.raises(FormatError, match="with a `leader` it needs a path of 2"):
        import_gltf(chest_doc(42, G={"type": 28}, C={"type": 137, "leader": "G"}).gltf())


def test_bolt_guards_shoot_the_rams_naming_them() -> None:
    from indigo.actor_kinds import BGUARD_CUE, BGUARD_LINK, RAM_KIND
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/ram_shoot/level.gltf"))
    lvl, at = imp.level, imp.actors
    state = lambda who: lvl.actors[at[who]].state  # noqa: E731
    hunter = state("Hunter")
    assert struct.unpack_from("<i", lvl.heap, hunter + BGUARD_CUE)[0] == 2
    assert struct.unpack_from("<i", lvl.heap, hunter + BGUARD_LINK)[0] == at["Ram1"]
    rams = [struct.unpack_from("<3i", lvl.heap, state(f"Ram{k}") + RAM_KIND) for k in (1, 2, 3)]
    # wanderers, each the next one's, all their guard's
    assert rams == [(0, at["Ram2"], at["Hunter"]), (0, at["Ram3"], at["Hunter"]),
                    (0, -1, at["Hunter"])]  # fmt: skip
    doc = chest_doc(
        41,
        G={"type": 35, "path": "G, Spawn"},
        R={"type": 466, "path": "R", "shot_by": "G"},
    )
    with pytest.raises(FormatError, match="shoots rams or runs a path, not both"):
        import_gltf(doc.gltf())


def test_superflame_givers_wait_for_their_guards() -> None:
    from indigo.actor_kinds import (
        GIVER_ALERT,
        GIVER_LINK,
        GIVER_PATH,
        ROCKTHROW_BOX,
        ROCKTHROW_FLAGS,
        ROCKTHROW_PARTNER,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/escort/level.gltf"))
    lvl, at = imp.level, imp.actors
    word = lambda who, off: struct.unpack_from(  # noqa: E731
        "<i", lvl.heap, lvl.actors[at[who]].state + off
    )[0]
    assert (word("Giver", GIVER_ALERT), word("Giver", GIVER_LINK)) == (1, at["Guard"])
    assert lvl.heap[word("Giver", GIVER_PATH)] == 1
    home = struct.unpack_from("<3i", lvl.heap, lvl.actors[at["Giver"]].state)
    assert home == lvl.actors[at["Giver"]].pos
    # its trigger leaves it an escort
    assert (word("Guard", ROCKTHROW_FLAGS), word("Guard", ROCKTHROW_PARTNER)) == (2, at["Giver"])
    assert word("Guard", ROCKTHROW_BOX + 0xC) > 0
    with pytest.raises(FormatError, match="needs its `link` and a `path`"):
        import_gltf(chest_doc(53, G={"type": 142, "circling": 1}).gltf())


def test_a_sorcerer_and_its_captive_name_each_other() -> None:
    from indigo.actor_kinds import (
        SORCERER_ROLE,
        SORCERER_STATE,
        SORCERER_TARGET,
        VIL_LINK,
        VIL_ROLE,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/captives/level.gltf"))
    lvl, at = imp.level, imp.actors
    word = lambda who, off: struct.unpack_from(  # noqa: E731
        "<i", lvl.heap, lvl.actors[at[who]].state + off
    )[0]
    assert (word("Captor", SORCERER_ROLE), word("Captor", SORCERER_TARGET)) == (1, at["Captive"])
    assert (word("Captive", VIL_ROLE), word("Captive", VIL_LINK)) == (3, at["Captor"])
    path = lvl.actors[at["Captor"]].state + SORCERER_STATE
    assert (lvl.heap[path], struct.unpack_from("<h", lvl.heap, path + 6)[0]) == (9, -1)


def test_armed_gunners_walk_a_route() -> None:
    from indigo.actor_kinds import (
        BURSTGUN_RESTARTS,
        LOBGUN_BOX,
        LOBGUN_PATH,
        LOBGUN_STATE,
        LOBGUN_TARGETS,
    )
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/gunner_posts/level.gltf"))
    lvl = imp.level
    lob, burst = (lvl.actors[imp.actors[n]].state for n in ("Lobber", "Burster"))
    word = lambda at: struct.unpack_from("<i", lvl.heap, at)[0]  # noqa: E731
    assert (word(lob), word(burst)) == (1, 1)
    assert word(lob + LOBGUN_TARGETS) == lob + LOBGUN_STATE
    assert word(lob + LOBGUN_PATH) == lob + LOBGUN_STATE + 8 + 2 * 0x10
    assert word(lob + LOBGUN_BOX + 0xC) > 0
    # the first of its restart boxes is over the mesh, the second empty
    assert word(burst + BURSTGUN_RESTARTS + 0xC) > 0
    assert word(burst + BURSTGUN_RESTARTS + 0x18 + 0xC) == 0


def test_shepherds_and_captains_name_each_other() -> None:
    from indigo.actor_kinds import (
        GCAPTAIN_PARTNER,
        SHEPHERD_DONE,
        SHEPHERD_PARTNER,
        SHEPHERD_PARTNER2,
        SHEPHERD_PATH,
        VIL_LINK,
    )
    from indigo.gltf_import import import_level

    def level(name: str) -> tuple:
        imp = import_level(Path(f"assets/levels/{name}/level.gltf"))
        lvl, at = imp.level, imp.actors
        return at, lambda who, off: struct.unpack_from(
            "<i", lvl.heap, lvl.actors[at[who]].state + off
        )[0]

    at, word = level("shepherd_flocks")
    # a group shares its done flag; every other shepherd has its own
    assert word("RunA", SHEPHERD_DONE) == word("RunB", SHEPHERD_DONE)
    assert len({word(n, SHEPHERD_DONE) for n in ("RunA", "PairA", "Walker")}) == 3
    assert (word("PairA", SHEPHERD_PARTNER), word("PairB", SHEPHERD_PARTNER)) == (
        at["PairB"],
        at["PairA"],
    )
    assert word("Walker", SHEPHERD_PATH) != 0
    at, word = level("crooks")
    assert (word("Cover", SHEPHERD_PARTNER), word("Cover", SHEPHERD_PARTNER2)) == (
        at["GuardA"],
        at["GuardB"],
    )
    at, word = level("lookouts")
    assert (word("Teller", VIL_LINK), word("Dozer", GCAPTAIN_PARTNER)) == (
        at["Dozer"],
        at["Teller"],
    )
    for props, why in (
        ({"post": 7}, "needs a `path`"),
        ({"post": 4}, "needs its `partner`"),
    ):
        with pytest.raises(FormatError, match=why):
            import_gltf(chest_doc(31, G={"type": 271, **props}).gltf())


def test_paired_singers_share_an_animation_halting_half_way() -> None:
    from indigo.actor_kinds import SINGER_CHUNK, SINGER_PARTNER, SINGER_REWIND_BELOW, SINGER_ROLE
    from indigo.gltf_import import import_level

    def level(name: str) -> tuple:
        imp = import_level(Path(f"assets/levels/{name}/level.gltf"))
        lvl = imp.level
        return imp, lambda who, off: struct.unpack_from(
            "<i", lvl.heap, lvl.actors[imp.actors[who]].state + off
        )[0]

    imp, word = level("choir")
    assert (word("Alto", SINGER_ROLE), word("Alto", SINGER_PARTNER)) == (2, imp.actors["Bass"])
    gate = next(m for m in imp.level.movers if m.tag == word("Alto", SINGER_CHUNK))
    assert word("Bass", SINGER_CHUNK) == gate.tag
    steps = [0]
    for n in gate.counts:
        steps.append(steps[-1] + n)
    halts = [steps[k] for k in sorted(gate.halts)]
    assert halts == [0, 10, 20] and halts[1] < SINGER_REWIND_BELOW <= halts[2]
    imp, word = level("duet")
    assert {m.tag for m in imp.level.movers} == {1, 2} and word("First", SINGER_ROLE) == 4
    assert all(len(m.halts) == 2 for m in imp.level.movers)


def test_sheen_faces_draw_in_a_map_at_a_page_corner() -> None:
    from indigo import model_assets
    from indigo.builder import SHEEN_SIZE
    from indigo.geom import textures
    from indigo.gltf_import import import_level

    m = model_assets.default("actors/tough_ram").model
    faces = [f for b in m.blocks if isinstance(b, model.FaceList) for f in b.faces]
    shiny = [f for f in faces if f.flags & mesh.FACE_SHEEN]
    assert 0 < len(shiny) < len(faces)
    assert all(f.flags & mesh.FACE_TEXTURED and f.texture for f in shiny)

    def words(name: str) -> tuple[int, int]:
        lvl = import_level(Path(f"assets/levels/{name}/level.gltf")).level
        return lvl.build().slot.archive.tex.secondary_actors

    clut, page = words("yaks")
    # its UVs are absolute: none in the words; drawn as the originals' (additive page bits)
    assert clut & 0xFFFF == 0 and page & 0xFFFF == 0 and page >> 21 & 3 == 1
    assert words("choir")[0] & 0xFFFF or words("choir")[1] & 0xFFFF  # no such model: no map
    filler = textures.checker((0, 0, 0), (255, 255, 255))
    w, h = SHEEN_SIZE
    sheen = textures.Image(w, h, [(k % 256, 0, 0) for k in range(w * h)], corner=True)
    packed = textures.pack([filler], [sheen], lead=1)
    assert (packed.big[0].u0, packed.big[0].v0) == (0, 0)
    assert packed.big[0].tpage & 0x1F  # the first page's corner was taken


def test_tinted_faces_are_untextured_on_a_tinted_actor() -> None:
    from indigo import actor_kinds, model_assets
    from indigo.builder import _has_sheen

    for kind in actor_kinds.KINDS.values():
        if kind.model is None or not model_assets.asset_dir(kind.model).is_dir():
            continue
        m = model_assets.default(kind.model).model
        faces = [f for b in m.blocks if isinstance(b, model.FaceList) for f in b.faces]
        tinted = [f for f in faces if f.flags & mesh.FACE_SHEEN]
        if not tinted:
            continue
        # only the secondary list draws them; a tint mode wants the texture words
        assert kind.fields["render_list"] >= 0x80, kind.name
        mode = kind.fields.get("tint_mode", 0)
        assert all(bool(f.flags & mesh.FACE_TEXTURED) == bool(mode) for f in tinted), kind.name
        if not mode:
            assert not _has_sheen(m), kind.name  # so no level loads the map for it
            word = [kind.fields.get(f"tint{k}", 0) for k in (2, 1, 0)]
            # ACTOR_TINT_NEUTRAL; a flight target sets its own every update
            want = [0xA0, 0, 0] if kind.name == "flight target" else [0xA1, 0x86, 0x18]
            assert word == want, kind.name


def test_a_calling_villager_drives_animation_0() -> None:
    from indigo.actor_kinds import VIL_ANIM, VIL_FRIEND
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/gossips/level.gltf"))
    lvl = imp.level

    def word(who: str, off: int) -> int:
        return struct.unpack_from("<i", lvl.heap, lvl.actors[imp.actors[who]].state + off)[0]

    assert word("Facer", VIL_ANIM) == 0 and word("Facer", VIL_FRIEND) == imp.actors["Chatter"]
    assert word("Chatter", VIL_ANIM) > 0
    assert {m.tag for m in lvl.movers} == {0, word("Chatter", VIL_ANIM)}


def test_only_a_level_31_villager_with_a_friend_calls(tmp_path: Path) -> None:
    from indigo.gltf_import import import_level

    text = Path("assets/levels/gossips/level.gltf").read_text()
    for a, b, why in (
        ('"indigo_level":31', '"indigo_level":30', "only in levels"),
        ('"friend":"Chatter",', "", "at its `friend`"),
    ):
        assert a in text
        shutil.copytree("assets/levels/gossips", tmp_path, dirs_exist_ok=True)
        (tmp_path / "level.gltf").write_text(text.replace(a, b))
        with pytest.raises(FormatError, match=why):
            import_level(tmp_path / "level.gltf")


def test_spawned_debris_has_no_collision() -> None:
    # Its code refreshes it into the contact grid without taking it out first:
    # with collision, two of them in one cell link into a loop and the game hangs
    for name in ("plank", "chip", "petal", "extra_life", "comet"):
        debris = model_assets.default(f"actors/{name}").model
        assert isinstance(debris, model.Model) and not any(debris.collision), name


def test_hit_height_makes_a_capsule() -> None:
    # as the originals' wall part (type 132): 400 wide, 1400 up and down
    part = model_assets.default("actors/wall_part").model
    assert isinstance(part, model.Model) and part.collision[0] is not None
    body = part.blocks[part.collision[0].block]
    span = 1400 << 16 | -1400 & 0xFFFF
    assert isinstance(body, mesh.CollisionModel) and body.radius == 1800
    assert [(s.kind, s.radius, s.params) for s in body.shapes] == [
        (mesh.SHAPE_CAPSULE, 400, [span, span, 400])
    ]


def test_a_hurt_sphere_alone_joins_the_contact_grid() -> None:
    # InsertActorIntoSpatialGrid looks only at collision slot 0
    ball = model_assets.default("actors/fireball").model
    assert isinstance(ball, model.Model)
    assert [c is not None for c in ball.collision[:3]] == [True, True, False]


def test_the_first_of_two_duelists_opens_fire() -> None:
    from indigo.actor_kinds import SOLDIER_VOLLEY
    from indigo.gltf_import import import_level

    imp = import_level(Path("assets/levels/duel/level.gltf"))
    pair = [imp.level.actors[imp.actors[n]] for n in ("SoldierL", "SoldierR")]
    volleys = [struct.unpack_from("<i", imp.level.heap, a.state + SOLDIER_VOLLEY)[0] for a in pair]
    assert volleys == [0x1E, 0]


def test_humming_bells_drive_their_animation() -> None:
    from indigo.actor_kinds import HBELL_ANIM, HBELL_PERIOD, HBELL_TARGET

    bell = {"type": 497, "target": "M", "slot": 5, "period": 7, "drives": "Gate"}
    lvl = import_gltf(_driven_doc(34, B=bell, M={"type": 328}).gltf()).level
    b, _ = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, b.state + HBELL_TARGET)[0] == 1
    assert struct.unpack_from("<i", lvl.heap, b.state + HBELL_ANIM)[0] == 5
    assert struct.unpack_from("<i", lvl.heap, b.state + HBELL_PERIOD)[0] == 7
    assert _mover(lvl, 5).head().flags == 2  # halted at its first pose
    with pytest.raises(FormatError, match="slot 6; one of"):
        import_gltf(_driven_doc(34, B={**bell, "slot": 6}, M={"type": 328}).gltf())
    burst = {"type": 417, "drives": "Gate"}
    lvl = import_gltf(_driven_doc(20, R=burst).gltf()).level
    assert struct.unpack_from("<2i", lvl.heap, lvl.actors[0].state) == (1, 0)
    assert _mover(lvl, 0).head().flags == 2 and 454 in lvl.models
    lvl = import_gltf(_driven_doc(20, R={"type": 417, "burst": 0}).gltf()).level
    assert struct.unpack_from("<2i", lvl.heap, lvl.actors[0].state) == (0, 0)
    with pytest.raises(FormatError, match="drives nothing"):
        import_gltf(_driven_doc(20, R={**burst, "burst": 0}).gltf())


def test_lane_runners_run_their_path_carrying() -> None:
    from indigo.actor_kinds import LANERUN_CARRIES, LANERUN_ENDS, LANERUN_STATE

    doc = chest_doc(
        63, R={"type": 159, "path": "R, Spawn, Ground", "carries": "C"}, C={"type": 173}
    )
    lvl = import_gltf(doc.gltf()).level
    r, _ = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, r.state)[0] == r.state + LANERUN_STATE
    assert struct.unpack_from("<2i", lvl.heap, r.state + LANERUN_ENDS) == (0, 2)
    assert struct.unpack_from("<i", lvl.heap, r.state + LANERUN_CARRIES)[0] == 1
    assert len(lvl.models[159].anims) == 3
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(63, R={"type": 159}).gltf())


def test_fence_captains_wake_their_crews() -> None:
    from indigo.actor_kinds import (
        FCAPTAIN_BOXES,
        FCAPTAIN_LINKS,
        FCAPTAIN_RESET,
        FCAPTAIN_STATE,
        FCAPTAIN_WISPS,
    )

    guard = {"type": 203, "wake": 0, "captain": "C", "trigger": "Ground"}
    doc = chest_doc(53, A=guard, C={"type": 204, "path": "C, Spawn", "trigger": "Ground"}, B=guard)
    lvl = import_gltf(doc.gltf()).level
    _, c, _ = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, c.state + FCAPTAIN_LINKS) == (0, 2, -1)
    assert struct.unpack_from("<i", lvl.heap, c.state)[0] == c.state + FCAPTAIN_STATE
    # each guard's wisp path after its relocation path: three points to the guard
    wisp = struct.unpack_from("<i", lvl.heap, c.state + FCAPTAIN_WISPS + 4)[0]
    assert (
        lvl.heap[wisp] == 3
        and struct.unpack_from("<i", lvl.heap, wisp + 0x28)[0] == lvl.actors[2].pos[0]
    )
    assert struct.unpack_from("<i", lvl.heap, c.state + FCAPTAIN_BOXES + 0x18 + 0xC)[0] > 0
    assert struct.unpack_from("<i", lvl.heap, c.state + FCAPTAIN_RESET + 0xC)[0] > 0
    with pytest.raises(FormatError, match="name the mesh whose bounds wake it"):
        import_gltf(chest_doc(53, A={"type": 203, "captain": "C"},
                              C={"type": 204, "path": "C, Spawn"}).gltf())  # fmt: skip
    with pytest.raises(FormatError, match="leads no crew"):
        import_gltf(chest_doc(53, A={**guard, "captain": "B"}, B={"type": 203}).gltf())
    with pytest.raises(FormatError, match="2 or more"):
        import_gltf(chest_doc(53, C={"type": 204, "path": "C"}).gltf())


def test_fence_guards_wake_and_keep_to_their_fence() -> None:
    from indigo.actor_kinds import (
        FGUARD_LINK,
        FGUARD_ON_PATH,
        FGUARD_PATH,
        FGUARD_STATE,
        FGUARD_WAKE,
    )

    doc = chest_doc(
        53, A={"type": 203}, S={"type": 203, "wake": 0}, F={"type": 203, "path": "F, Spawn"}
    )
    lvl = import_gltf(doc.gltf()).level
    a, sl, f = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(a, FGUARD_WAKE), word(a, FGUARD_ON_PATH), word(a, FGUARD_LINK)) == (1, 0, -1)
    assert word(sl, FGUARD_WAKE) == 0
    assert (word(f, FGUARD_ON_PATH), word(f, FGUARD_PATH)) == (1, f.state + FGUARD_STATE)
    assert {203, 215} <= set(lvl.models) and len(lvl.models[215].anims) == 6
    with pytest.raises(FormatError, match="give it 2 points"):
        import_gltf(chest_doc(53, F={"type": 203, "path": "Spawn"}).gltf())


def test_sentinels_stand_or_patrol() -> None:
    from indigo.actor_kinds import SENTINEL_FLAGS, SENTINEL_PATH, SENTINEL_REACH, SENTINEL_STATE

    doc = chest_doc(33, S={"type": 285, "reach": 0x1800}, P={"type": 285, "path": "P, Spawn"})
    lvl = import_gltf(doc.gltf()).level
    st, pt = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(st, 0x08), word(st, SENTINEL_FLAGS), word(st, SENTINEL_REACH)) == (-1, 0, 0x1800)
    assert (word(pt, SENTINEL_FLAGS), word(pt, SENTINEL_PATH)) == (2, pt.state + SENTINEL_STATE)
    assert {285, 295, 318} <= set(lvl.models) and len(lvl.models[285].anims) == 8


def test_tether_keepers_command_their_guard() -> None:
    from indigo.actor_kinds import KEEPER_CMD, KEEPER_GUARD, KEEPER_POST

    doc = chest_doc(
        33,
        C={"type": 194},
        G={"type": 66, "owner": "C"},
        K={"type": 284, "keeps": "G", "command": 4},
        L={"type": 284},
    )
    lvl = import_gltf(doc.gltf()).level
    _, _, k, lone = lvl.actors
    assert struct.unpack_from("<2i", lvl.heap, k.state + KEEPER_GUARD) == (1, 4)
    assert struct.unpack_from("<3i", lvl.heap, k.state + KEEPER_POST) == k.pos
    assert struct.unpack_from("<2i", lvl.heap, lone.state + KEEPER_GUARD) == (-1, 0)
    assert struct.unpack_from("<i", lvl.heap, k.state + KEEPER_CMD)[0] == 4
    assert len(lvl.models[284].anims) == 8
    with pytest.raises(FormatError, match="command 5 needs the guard it `keeps`"):
        import_gltf(chest_doc(33, K={"type": 284, "command": 5}).gltf())


def test_rock_throwers_throw_or_walk_once_tripped() -> None:
    from indigo.actor_kinds import ROCKTHROW_FLAGS, ROCKTHROW_PATH, ROCKTHROW_REACH, ROCKTHROW_STATE

    doc = chest_doc(
        53,
        T={"type": 134, "reach": 3000},
        W={"type": 134, "path": "W, Spawn", "trigger": "Ground"},
    )
    lvl = import_gltf(doc.gltf()).level
    t, w = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(t, ROCKTHROW_FLAGS), word(t, ROCKTHROW_REACH), word(t, ROCKTHROW_PATH)) == (
        0,
        3000,
        0,
    )
    assert word(w, ROCKTHROW_FLAGS) == 1 and word(w, ROCKTHROW_PATH) == w.state + ROCKTHROW_STATE
    assert {134, 135, 458, 459} <= set(lvl.models) and len(lvl.models[134].anims) == 5
    with pytest.raises(FormatError, match="walks its path: give it a path"):
        import_gltf(chest_doc(53, T={"type": 134, "trigger": "Ground"}).gltf())


def test_bog_gunners_guard_or_keep_a_lookout() -> None:
    from indigo.actor_kinds import BOGGUN_PARTNER, BOGGUN_RANGE, BOGGUN_ROLE

    doc = chest_doc(
        42,
        G={"type": 28, "range": 5},
        P={"type": 487},
        L={"type": 28, "role": 2, "partner": "P"},
    )
    lvl = import_gltf(doc.gltf()).level
    g, _, look = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(g, BOGGUN_ROLE), word(g, BOGGUN_PARTNER), word(g, BOGGUN_RANGE)) == (0, -1, 5)
    lookout = (word(look, BOGGUN_ROLE), word(look, BOGGUN_PARTNER), word(look, BOGGUN_RANGE))
    assert lookout == (2, 1, 3)
    assert len(lvl.models[28].anims) == 10
    with pytest.raises(FormatError, match="needs its partner, a toppling prop"):
        import_gltf(chest_doc(42, L={"type": 28, "role": 2}).gltf())


def test_bobbing_platforms_carry_their_riders() -> None:
    doc = chest_doc(
        52,
        Slab={"type": 296, "rider": "Imp", "big": 0, "phase": 0x80},
        Imp={"type": 298, "platform": "Slab"},
    )
    lvl = import_gltf(doc.gltf()).level
    slab, imp = lvl.actors
    words = struct.unpack_from("<6i", lvl.heap, slab.state)
    assert words[:2] == (1, 0x80) and words[2:5] == slab.pos and words[5] == 0
    assert struct.unpack_from("<4i", lvl.heap, imp.state) == (0, 0, 0, 0)
    assert len(lvl.models[296].anims) == 2 and len(lvl.models[298].anims) == 4
    with pytest.raises(FormatError, match="0 actors of type 298"):
        import_gltf(chest_doc(52, Slab={"type": 296}).gltf())


def test_gem_tossers_hold_a_scene_gem() -> None:
    doc = chest_doc(23, Empty={"type": 205}, Tosser={"type": 205, "gem": "Prize"})
    doc.node(name="Prize", translation=[4, 0, 0], extras={"indigo": "gem", "value": 5})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    held = [struct.unpack_from("<i", lvl.heap, lvl.actors[imp.actors[n]].state)[0]
            for n in ("Empty", "Tosser")]  # fmt: skip
    assert held == [-1, imp.actors["Prize"]] and lvl.actors[imp.actors["Prize"]].type == 85
    assert len(lvl.models[205].anims) == 2
    with pytest.raises(FormatError, match="does not run a gem tosser"):
        import_gltf(chest_doc(22, T={"type": 205}).gltf())


def test_post_guards_keep_their_stance() -> None:
    from indigo.actor_kinds import POSTG_PARTNER, POSTG_ROLE, POSTG_STATE

    doc = chest_doc(
        12,
        P={"type": 165, "path": "Spawn, Ground"},
        W={"type": 165, "stance": 2},
        A={"type": 165, "stance": 3, "partner": "B", "path": "A, Spawn"},
        B={"type": 165, "stance": 3, "partner": "A", "path": "B, Spawn"},
    )
    lvl = import_gltf(doc.gltf()).level
    p, w, a, b = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert word(p, 0) == p.state + POSTG_STATE  # its posts
    assert (word(p, POSTG_ROLE), word(p, POSTG_PARTNER)) == (0, -1)
    assert (word(w, 0), word(w, POSTG_ROLE)) == (0, 2)
    assert (word(a, POSTG_PARTNER), word(b, POSTG_PARTNER)) == (3, 2)
    assert len(lvl.models[165].anims) == 8
    with pytest.raises(FormatError, match="stance 0 needs a path of 2 or more points; it has 0"):
        import_gltf(chest_doc(12, P={"type": 165}).gltf())
    with pytest.raises(FormatError, match="needs a path and a partner"):
        import_gltf(chest_doc(12, P={"type": 165, "stance": 3, "path": "Spawn"}).gltf())
    with pytest.raises(FormatError, match="does not run a post guard"):
        import_gltf(chest_doc(13, P={"type": 165, "stance": 2}).gltf())


def test_a_flock_leader_sheds_its_gem_holder_chains() -> None:
    from indigo.actor_kinds import FLOCK_CHAIN_A, FLOCK_CHAIN_B, FLOCK_STATE

    doc = chest_doc(
        10,
        F={"type": 339, "path": "Spawn, Ground", "holders": "A", "hoard": "C"},
        A={"type": 351, "next": "B"},
        B={"type": 351},
        C={"type": 351, "drop_kind": 85},
    )
    lvl = import_gltf(doc.gltf()).level
    leader, a, b, c = lvl.actors
    word = lambda at: struct.unpack_from("<i", lvl.heap, leader.state + at)[0]  # noqa: E731
    assert word(0x08) == leader.state + FLOCK_STATE
    assert (word(0x0C), word(FLOCK_CHAIN_A), word(FLOCK_CHAIN_B)) == (3, 1, 3)
    nexts = [struct.unpack_from("<i", lvl.heap, h.state)[0] for h in (a, b, c)]
    assert nexts == [2, -1, -1] and c.bytes_["drop_kind"] == 85 and a.bytes_["drop_kind"] == 83
    assert struct.unpack_from("<3i", lvl.heap, a.state + 4) == a.pos
    assert len(lvl.models[339].anims) == 6 and 351 not in lvl.models
    alone = import_gltf(chest_doc(10, F={"type": 339, "path": "Spawn"}).gltf()).level
    (f,) = alone.actors
    assert struct.unpack_from("<2i", alone.heap, f.state + FLOCK_CHAIN_A) == (-1, -1)


def test_loot_critters_circle_home_or_run_their_path() -> None:
    from indigo.actor_kinds import CRITTER_CARRIES, CRITTER_HOME, CRITTER_STATE

    doc = chest_doc(
        64,
        Home={"type": 179, "path": "Spawn", "carries": "G"},
        G={"type": 15},
        Run={"type": 179, "path": "Spawn, Ground"},
    )
    lvl = import_gltf(doc.gltf()).level
    home, _, run = lvl.actors
    for a, count, at_home, carried, dir_ in ((home, 1, 1, 1, 1), (run, 2, 0, 0, -1)):
        word = lambda at, a=a: struct.unpack_from("<i", lvl.heap, a.state + at)[0]  # noqa: E731
        assert word(0) == a.state + CRITTER_STATE and word(CRITTER_HOME) == at_home
        assert word(CRITTER_CARRIES) == carried
        head = struct.unpack_from("<BB4xh", lvl.heap, a.state + CRITTER_STATE)
        assert head == (count, 0, dir_)
    assert len(lvl.models[179].anims) == 3
    with pytest.raises(FormatError, match="does not run a loot critter"):
        import_gltf(chest_doc(63, C={"type": 179, "path": "Spawn"}).gltf())


def test_a_squire_follows_its_ward_round_the_ring() -> None:
    from indigo.actor_kinds import SQUIRE_HOME, SQUIRE_LINK, SQUIRE_RADIUS, SQUIRE_STATE

    doc = chest_doc(
        13,
        W={"type": 23, "path": "Spawn, Ground", "link": "S"},
        S={"type": 395, "path": "Spawn, Ground", "ward": "W"},
    )
    lvl = import_gltf(doc.gltf()).level
    _, squire = lvl.actors
    word = lambda at: struct.unpack_from("<i", lvl.heap, squire.state + at)[0]  # noqa: E731
    assert word(0) == squire.state + SQUIRE_STATE and word(SQUIRE_LINK) == 0
    assert word(SQUIRE_RADIUS) == 0  # Ground and Spawn share the origin
    assert struct.unpack_from("<3i", lvl.heap, squire.state + SQUIRE_HOME) == squire.pos
    assert struct.unpack_from("<h", lvl.heap, squire.state + 8)[0] == 1
    assert len(lvl.models[395].anims) == 10 and squire.bytes_["render_list"] == 0x10
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(13, W={"type": 23}, S={"type": 395}).gltf())


def test_path_chargers_pace_their_path_forward() -> None:
    from indigo.actor_kinds import PCHARGER_STATE

    doc = chest_doc(12, Boar={"type": 166, "path": "Boar, End"})
    doc.node(name="End", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    (boar,) = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, boar.state)[0] == boar.state + PCHARGER_STATE
    count, _, step = struct.unpack_from("<BB4xh", lvl.heap, boar.state + PCHARGER_STATE)
    assert (count, step) == (2, 1)  # forward first, as the originals'
    assert len(lvl.models[166].anims) == 8
    with pytest.raises(FormatError, match="two points or more"):
        import_gltf(chest_doc(12, Boar={"type": 166, "path": "Boar"}).gltf())
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(12, Boar={"type": 166}).gltf())


def test_snowball_throwers_circle_their_post() -> None:
    from indigo.actor_kinds import SNOWTHROW_STATE, SNOWTHROW_WAKE

    doc = chest_doc(23, A={"type": 211, "path": "Post"}, B={"type": 212, "path": "Post", "wake": 9})
    doc.node(name="Post", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert word(a, 0) == a.state + SNOWTHROW_STATE  # its post, after its state
    assert (word(a, 0x14), word(b, 0x14)) == (0x50, 0xB4)  # each type's steering speed
    assert (word(a, SNOWTHROW_WAKE), word(b, SNOWTHROW_WAKE)) == (0, 9)
    assert {209, 211, 212} <= set(lvl.models)
    for t, throw in ((211, 45), (212, 61)):  # their own throws (frames 0x17 / 0x13)
        m = lvl.models[t]
        assert isinstance(m, model.Model) and len(m.anims) == 4
        anim = m.blocks[m.anims[2] or 0]
        assert isinstance(anim, model.ActorAnim) and len(anim.frames) == throw
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(23, A={"type": 211}).gltf())


def test_bells_ring_in_levels_21_and_22() -> None:
    lvl = import_gltf(chest_doc(22, A={"type": 206}, B={"type": 239}, C={"type": 242}).gltf()).level
    for t in (206, 239, 242):
        m = lvl.models[t]
        assert isinstance(m, model.Model) and len(m.anims) == 5
    assert 493 in lvl.models  # the ripple
    with pytest.raises(FormatError, match="does not run a bell"):
        import_gltf(chest_doc(23, A={"type": 206}).gltf())


def test_small_props_take_their_models() -> None:
    lvl = import_gltf(chest_doc(40, Post={"type": 475}).gltf()).level
    assert len(lvl.models[475].anims) == 5
    lvl = import_gltf(chest_doc(10, Fern={"type": 336}, Fern2={"type": 342},
                                Motes={"type": 11}).gltf()).level  # fmt: skip
    m = lvl.models[336]
    assert isinstance(m, model.Model) and len(m.anims) == 3
    coll = m.blocks[m.collision[0].block] if m.collision[0] else None
    assert isinstance(coll, mesh.CollisionModel) and coll.shapes[0].flags & mesh.SHAPE_PASS_THROUGH
    assert 11 not in lvl.models  # unseen
    lvl = import_gltf(chest_doc(11, Stone={"type": 222}, Stone3={"type": 224}).gltf()).level
    assert {222, 224} <= set(lvl.models)
    with pytest.raises(FormatError, match="does not run a ground-tilted prop"):
        import_gltf(chest_doc(12, Stone={"type": 223}).gltf())


def test_lanterns_toggle_unless_steady() -> None:
    lvl = import_gltf(chest_doc(51, A={"type": 122}, B={"type": 122, "steady": 1}).gltf()).level
    a, b = lvl.actors
    held = [struct.unpack_from("<i", lvl.heap, x.state)[0] for x in (a, b)]
    assert held == [0, 1]
    assert struct.unpack_from("<i", lvl.heap, a.state + 0x18)[0] == -1  # no world animation
    assert len(lvl.models[122].anims) == 7 and 124 in lvl.models
    with pytest.raises(FormatError, match="does not run a lantern"):
        import_gltf(chest_doc(50, A={"type": 122}).gltf())


def test_one_shot_props_run_in_level_42() -> None:
    lvl = import_gltf(chest_doc(42, Fence={"type": 487}).gltf()).level
    assert len(lvl.models[487].anims) == 5
    with pytest.raises(FormatError, match="does not run a toppling prop"):
        import_gltf(chest_doc(41, Fence={"type": 487}).gltf())


def test_cannons_fly_their_path_to_a_target() -> None:
    from indigo.actor_kinds import CANNON_LINK, CANNON_PATH, CANNON_STATE

    doc = chest_doc(
        41, Rock={"type": 401}, Cannon={"type": 402, "path": "Cannon, End", "target": "Rock"}
    )
    doc.node(name="End", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    _, cannon = lvl.actors
    word = lambda at: struct.unpack_from("<i", lvl.heap, cannon.state + at)[0]  # noqa: E731
    assert (word(CANNON_LINK), word(CANNON_PATH), word(0x18)) == (0, cannon.state + CANNON_STATE, 1)
    lone = chest_doc(41, Cannon={"type": 402, "path": "Cannon, End"})
    lone.node(name="End", translation=[4, 0, 0])
    lvl = import_gltf(lone.gltf()).level
    assert struct.unpack_from("<i", lvl.heap, lvl.actors[0].state)[0] == -1  # no target
    with pytest.raises(FormatError, match="two points or more"):
        import_gltf(chest_doc(41, Cannon={"type": 402, "path": "Cannon"}).gltf())


def test_catapults_name_a_scene_gem() -> None:
    doc = chest_doc(22, Catapult={"type": 218, "gem": "Prize"})
    doc.node(name="Prize", translation=[4, 0, 0], extras={"indigo": "gem", "value": 10})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    prize = imp.actors["Prize"]
    assert lvl.actors[prize].type == 86
    catapult = lvl.actors[imp.actors["Catapult"]]
    assert struct.unpack_from("<i", lvl.heap, catapult.state + 8)[0] == prize
    alone = import_gltf(chest_doc(22, Catapult={"type": 218}).gltf()).level
    assert struct.unpack_from("<i", alone.heap, alone.actors[0].state + 8)[0] == -1
    wrong = chest_doc(22, Chest={"type": 194}, Catapult={"type": 218, "gem": "Chest"})
    with pytest.raises(FormatError, match="'Chest' is type 194"):
        import_gltf(wrong.gltf())


def test_path_guards_turn_and_delay() -> None:
    from indigo.actor_kinds import PATHGUARD_ANGLE, PATHGUARD_TIMER

    doc = chest_doc(33, A={"type": 283, "path": "P", "partner": "B", "turn": -32, "delay": 20},
                    B={"type": 283, "path": "P", "partner": "A", "turn": -32})  # fmt: skip
    doc.node(name="P", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(a, PATHGUARD_ANGLE), word(a, PATHGUARD_TIMER)) == (-32, 20)
    assert (word(b, PATHGUARD_ANGLE), word(b, PATHGUARD_TIMER)) == (-32, 0)
    bad = chest_doc(33, A={"type": 283, "path": "P", "turn": 16})
    bad.node(name="P", translation=[4, 0, 0])
    with pytest.raises(FormatError, match="turn 16; one of 32, -32"):
        import_gltf(bad.gltf())


def test_whirlwinds_wait_on_an_owner() -> None:
    from indigo.actor_kinds import WHIRL_FLAGS, WHIRL_GATED, WHIRL_OWNER

    doc = chest_doc(11, Wind={"type": 300, "owner": "Gem"})
    doc.node(name="Gem", translation=[4, 0, 0], extras={"indigo": "gem", "value": 1})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    wind = lvl.actors[imp.actors["Wind"]]
    flags, owner = (struct.unpack_from("<i", lvl.heap, wind.state + at)[0]
                    for at in (WHIRL_FLAGS, WHIRL_OWNER))  # fmt: skip
    assert (flags, owner) == (WHIRL_GATED, imp.actors["Gem"])
    bad = chest_doc(11, Wind={"type": 300, "owner": "Gem"})
    bad.node(name="Gem", translation=[4, 0, 0], extras={"indigo": "gem", "value": 5})
    with pytest.raises(FormatError, match="'Gem' is type 85"):
        import_gltf(bad.gltf())


def test_whirlwinds_idle_keeps_their_gate() -> None:
    from indigo.actor_kinds import WHIRL_FLAGS, WHIRL_GATED, WHIRL_IDLE

    doc = chest_doc(
        11, Wind={"type": 300, "idle": 1, "owner": "Gem"}, Plain={"type": 300, "idle": 0}
    )
    doc.node(name="Gem", translation=[4, 0, 0], extras={"indigo": "gem", "value": 1})
    imp = import_gltf(doc.gltf())
    lvl = imp.level
    flags = [struct.unpack_from("<i", lvl.heap, lvl.actors[imp.actors[n]].state + WHIRL_FLAGS)[0]
             for n in ("Wind", "Plain")]  # fmt: skip
    assert flags == [WHIRL_GATED | WHIRL_IDLE, 0]


def test_two_path_runners_guard_or_run_two_routes() -> None:
    from indigo.actor_kinds import RUNNER_ARM, RUNNER_NODE, RUNNER_STATE

    doc = chest_doc(22, Guard={"type": 226}, Armed={"type": 226, "path": "A, B, C; A, D"})
    for k, n in enumerate("ABCD"):
        doc.node(name=n, translation=[3 + k, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    guard, armed = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(guard, RUNNER_ARM), word(guard, 0)) == (1, 0)  # a guard only, no paths
    assert (word(armed, RUNNER_ARM), word(armed, RUNNER_NODE)) == (2, 1)  # the shorter's end
    assert word(armed, 0) == armed.state + RUNNER_STATE
    m = lvl.models[226]
    assert isinstance(m, model.Model) and len(m.anims) == 9
    bad = chest_doc(22, R={"type": 226, "path": "A; A; A"})
    bad.node(name="A", translation=[3, 0, 0])
    with pytest.raises(FormatError, match="one route or two"):
        import_gltf(bad.gltf())


def test_sorcerers_watch_a_point() -> None:
    from indigo.actor_kinds import SORCERER_PATH, SORCERER_RANGE, SORCERER_STATE

    doc = chest_doc(31, A={"type": 326, "path": "W"}, B={"type": 326, "path": "W", "watch": 3000})
    doc.node(name="W", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(a, SORCERER_RANGE), word(b, SORCERER_RANGE)) == (0x1D4C, 3000)
    assert word(a, SORCERER_PATH) == a.state + SORCERER_STATE
    assert (word(a, 0x08), word(a, 0x10)) == (-1, 0)  # no target, a sentry
    assert {295, 318} <= set(lvl.models)
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(31, A={"type": 326}).gltf())


def test_bolt_casters_practise_on_a_target() -> None:
    doc = chest_doc(32, Chest={"type": 194}, A={"type": 301, "target": "Chest"}, B={"type": 301})
    lvl = import_gltf(doc.gltf()).level
    _, a, b = lvl.actors
    targets = [struct.unpack_from("<i", lvl.heap, x.state)[0] for x in (a, b)]
    assert targets == [0, -1]
    m = lvl.models[301]
    assert isinstance(m, model.Model) and len(m.anims) == 6
    with pytest.raises(FormatError, match="does not run a bolt caster"):
        import_gltf(chest_doc(31, A={"type": 301}).gltf())


def test_static_props_place_by_type_and_model() -> None:
    lvl = import_gltf(
        chest_doc(40, Pillar={"type": 486, "model": "actors/marker_stone"}).gltf()
    ).level
    (pillar,) = lvl.actors
    assert pillar.type == 486 and 486 in lvl.models


def test_hammer_guards_pin_with_their_model() -> None:
    lvl = import_gltf(chest_doc(12, Brute={"type": 115}).gltf()).level
    (brute,) = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, brute.state + 0x10)[0] == -1  # no partner
    m = lvl.models[115]
    assert isinstance(m, model.Model) and len(m.anims) == 9
    swing = m.blocks[m.anims[4] or 0]
    assert isinstance(swing, model.ActorAnim)
    assert [f.aux for f in swing.frames] == [0] * 9 + [1] * 12 + [0] * 8


def test_brawlers_carry_a_swooper() -> None:
    lvl = import_gltf(chest_doc(21, Brawler={"type": 184}).gltf()).level
    m = lvl.models[184]
    assert isinstance(m, model.Model) and len(m.anims) == 7
    punch = m.blocks[m.anims[4] or 0]
    assert isinstance(punch, model.ActorAnim)
    assert [f.aux for f in punch.frames] == [0] * 5 + [1] * 3 + [0] * 10
    assert {230, 288, 289} <= set(lvl.models)  # the swooper it lets fly, and its feathers
    with pytest.raises(FormatError, match="does not run a brawler"):
        import_gltf(chest_doc(22, Brawler={"type": 184}).gltf())


def test_lurkers_hold_or_roam() -> None:
    doc = chest_doc(42, Hold={"type": 403}, Roam={"type": 403, "path": "Roam, B"})
    doc.node(name="B", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    hold, roam = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(hold, 0), word(hold, 4)) == (1, 0)  # holds, no path
    assert (word(roam, 0), word(roam, 4)) == (0, roam.state + 0x3C)
    assert {31, 400} <= set(lvl.models)  # its tongue, and the splash it may sink in
    with pytest.raises(FormatError, match="does not run a lurker"):
        import_gltf(chest_doc(41, Hold={"type": 403}).gltf())


def test_bolt_sentries_have_their_guards_out_or_summon_them() -> None:
    from indigo.actor_kinds import BSENTRY_GUARDS, BSENTRY_RANGE

    doc = chest_doc(41, A={"type": 467}, B={"type": 467, "guarded": 0, "range": 12})
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(a, BSENTRY_GUARDS), word(a, BSENTRY_RANGE)) == (1, 0)
    assert (word(b, BSENTRY_GUARDS), word(b, BSENTRY_RANGE)) == (0, 12)
    assert {494, 343, 32} <= set(lvl.models)
    assert len(lvl.models[467].anims) == 11
    from indigo.actor_kinds import BSENTRY_CUE, BSENTRY_PATH, BSENTRY_STATE

    cued = chest_doc(41, C={"type": 467, "cue": 1, "path": "C, Spawn"})
    lvl = import_gltf(cued.gltf()).level
    (c,) = lvl.actors
    assert word(c, BSENTRY_CUE) == 1 and word(c, BSENTRY_PATH) == c.state + BSENTRY_STATE
    with pytest.raises(FormatError, match="cue 2 needs a path of 2 or more points"):
        import_gltf(chest_doc(41, C={"type": 467, "cue": 2}).gltf())
    with pytest.raises(FormatError, match="cue 1 needs a path of 2 or more points"):
        import_gltf(chest_doc(41, C={"type": 467, "cue": 1, "path": "Spawn"}).gltf())


def test_grabbers_share_a_held_latch() -> None:
    from indigo.actor_kinds import GRABBER_HELD, GRABBER_HOME, GRABBER_STATE

    lvl = import_gltf(chest_doc(42, A={"type": 476}, B={"type": 476}).gltf()).level
    a, b = lvl.actors
    assert struct.unpack_from("<3i", lvl.heap, a.state + GRABBER_HOME) == a.pos
    for x in (a, b):
        assert (
            struct.unpack_from("<i", lvl.heap, x.state + GRABBER_HELD)[0] == a.state + GRABBER_STATE
        )
    assert len(lvl.models[476].anims) == 11


def test_burst_gunners_reload_between_bursts() -> None:
    from indigo.actor_kinds import BURSTGUN_RELOAD

    lvl = import_gltf(chest_doc(62, A={"type": 145}, B={"type": 145, "reload": 40}).gltf()).level
    a, b = lvl.actors
    reloads = [struct.unpack_from("<i", lvl.heap, x.state + BURSTGUN_RELOAD)[0] for x in (a, b)]
    assert reloads == [0x50, 40]
    assert struct.unpack_from("<i", lvl.heap, a.state)[0] == 0  # not armed
    assert 156 in lvl.models and len(lvl.models[145].anims) == 5


def test_gunners_armed_by_a_trigger_walk_their_path() -> None:
    from indigo.actor_kinds import BURSTGUN_BOX, BURSTGUN_STATE, SWEEPGUN_BOX, SWEEPGUN_STATE

    doc = chest_doc(
        62,
        B={"type": 145, "path": "Spawn, Ground", "trigger": "Ground"},
        S={"type": 147, "path": "Spawn, Ground", "trigger": "Ground"},
        P={"type": 145, "path": "Spawn"},
    )
    lvl = import_gltf(doc.gltf()).level
    b, sw, p = lvl.actors
    for g, size, path_at, box_at in ((b, BURSTGUN_STATE, 0x1C, BURSTGUN_BOX),
                                     (sw, SWEEPGUN_STATE, 0x04, SWEEPGUN_BOX)):  # fmt: skip
        assert struct.unpack_from("<i", lvl.heap, g.state)[0] == 1  # armed
        assert struct.unpack_from("<i", lvl.heap, g.state + path_at)[0] == g.state + size
        box = struct.unpack_from("<6i", lvl.heap, g.state + box_at)
        assert box[:2] == ORIGIN[:2] and box[3:] == (4096, 4096, 0)
    # a path alone: it never walks it
    assert struct.unpack_from("<i", lvl.heap, p.state)[0] == 0
    with pytest.raises(FormatError, match="an armed gunner walks its path"):
        import_gltf(chest_doc(62, G={"type": 145, "trigger": "Ground"}).gltf())
    with pytest.raises(FormatError, match="trigger 'Spawn' is no mesh object"):
        import_gltf(chest_doc(62, G={"type": 147, "path": "Spawn", "trigger": "Spawn"}).gltf())


def test_a_bolt_guard_runs_once_the_player_trips_its_trigger() -> None:
    from indigo.actor_kinds import BGUARD_BOX, BGUARD_CUE

    doc = chest_doc(41, G={"type": 35, "path": "G, Spawn", "trigger": "Ground", "range": 1})
    lvl = import_gltf(doc.gltf()).level
    (g,) = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, g.state + BGUARD_CUE)[0] == 1
    box = struct.unpack_from("<6i", lvl.heap, g.state + BGUARD_BOX)
    assert box[:2] == ORIGIN[:2] and box[3:] == (4096, 4096, 0)
    with pytest.raises(FormatError, match="runs its path: give it a path"):
        import_gltf(chest_doc(41, G={"type": 35, "trigger": "Ground"}).gltf())


def test_sweep_gunners_sweep_at_their_rate() -> None:
    from indigo.actor_kinds import SWEEPGUN_RATE

    lvl = import_gltf(chest_doc(62, A={"type": 147}, B={"type": 147, "sweep": -20}).gltf()).level
    a, b = lvl.actors
    rates = [struct.unpack_from("<i", lvl.heap, x.state + SWEEPGUN_RATE)[0] for x in (a, b)]
    assert rates == [0x14, -20]
    assert struct.unpack_from("<2i", lvl.heap, a.state + 0x1C) == (0xFF, 0xFF)  # no yaw limits
    assert len(lvl.models[147].anims) == 6


def test_lob_gunners_lob_at_the_player_or_their_points() -> None:
    from indigo.actor_kinds import LOBGUN_AIM, LOBGUN_STATE, LOBGUN_TARGETS

    doc = chest_doc(62, A={"type": 148, "path": "A"}, B={"type": 148, "path": "A", "range": 6000})
    lvl = import_gltf(doc.gltf()).level
    a, b = lvl.actors
    word = lambda x, at: struct.unpack_from("<i", lvl.heap, x.state + at)[0]  # noqa: E731
    assert (word(a, LOBGUN_AIM), word(b, LOBGUN_AIM)) == (0x7FFFFFFF, 6000)
    assert word(a, LOBGUN_TARGETS) == a.state + LOBGUN_STATE
    assert {176, 458, 459} <= set(lvl.models)
    m = lvl.models[148]
    assert isinstance(m, model.Model) and len(m.anims) == 6


def test_hooded_guards_brake_toward_their_path() -> None:
    from indigo.actor_kinds import SGUARD_PATH, SGUARD_RANGE, SGUARD_STATE, SGUARD_TARGET

    doc = chest_doc(24, G={"type": 370, "path": "G, P", "range": 11})
    doc.node(name="P", translation=[4, 0, 0])
    lvl = import_gltf(doc.gltf()).level
    (g,) = lvl.actors
    word = lambda at: struct.unpack_from("<i", lvl.heap, g.state + at)[0]  # noqa: E731
    assert (word(SGUARD_RANGE), word(0x28), word(0x2C)) == (11, -1, -1)
    assert word(SGUARD_PATH) == word(SGUARD_TARGET) == g.state + SGUARD_STATE
    with pytest.raises(FormatError, match="needs a path"):
        import_gltf(chest_doc(24, G={"type": 370}).gltf())


def test_horn_lookouts_rouse_their_guard() -> None:
    from indigo.actor_kinds import LOOKOUT_LINK, LOOKOUT_RANGE

    doc = chest_doc(24, G={"type": 370, "path": "G"}, L={"type": 372, "range": 5})
    lvl = import_gltf(doc.gltf()).level
    _, lookout = lvl.actors
    word = lambda at: struct.unpack_from("<i", lvl.heap, lookout.state + at)[0]  # noqa: E731
    assert (word(LOOKOUT_LINK), word(LOOKOUT_RANGE)) == (0, 5)
    assert len(lvl.models[372].anims) == 9
    wrong = chest_doc(24, C={"type": 194}, L={"type": 372, "rouses": "C"})
    with pytest.raises(FormatError, match="'C' is type 194, not 370"):
        import_gltf(wrong.gltf())


def test_guard_lookouts_rouse_nothing() -> None:
    from indigo.actor_kinds import LOOKOUT_LINK, LOOKOUT_RANGE

    lvl = import_gltf(chest_doc(22, L={"type": 229}).gltf()).level
    (lookout,) = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, lookout.state + LOOKOUT_LINK)[0] == -1
    assert struct.unpack_from("<2i", lvl.heap, lookout.state + LOOKOUT_RANGE) == (0xE, 0x30)
    assert len(lvl.models[229].anims) == 9
    # rousing an idle runner (one route: its post)
    from indigo.actor_kinds import RUNNER_ARM, RUNNER_STATE

    doc = chest_doc(22, R={"type": 226, "path": "Spawn"}, L={"type": 229, "rouses": "R"})
    lvl = import_gltf(doc.gltf()).level
    runner, lookout = lvl.actors
    assert struct.unpack_from("<i", lvl.heap, lookout.state + LOOKOUT_LINK)[0] == 0
    assert struct.unpack_from("<i", lvl.heap, runner.state + RUNNER_ARM)[0] == 0  # idle
    assert struct.unpack_from("<i", lvl.heap, runner.state)[0] == runner.state + RUNNER_STATE


@pytest.mark.parametrize(
    ("reach", "shift", "scale"),
    [(512, 0, 0), (513, 0, 1), (1024, 0, 1), (1025, 0, 2), (1025, 1, 1), (4096, 0, 3)],
)
def test_a_models_depth_scale_covers_its_reach(reach: int, shift: int, scale: int) -> None:
    """The disc's: every animation of its levels' models reaches past half of its own."""
    assert gltf_import.depth_scale([[(0, 0, 0)], [(0, 0, -reach)]], shift) == scale


def _many_animations(doc: Doc, before: int) -> None:
    """``before`` more animations of ``_driven_doc``'s fan ahead of its own two."""
    fan = doc.d["animations"][0]
    extra = [{**fan, "name": f"Extra{k}"} for k in range(before)]
    for a in extra:  # of an empty: they move no mesh
        node = doc.node(name=a["name"], translation=[0, 0, 0])
        a["channels"] = [{"sampler": 0, "target": {"node": node, "path": "translation"}}]
    doc.d["animations"][:0] = extra


def test_an_id_a_types_code_names_is_its_animations_alone() -> None:
    from indigo import actor_kinds

    cue = actor_kinds.SORCERER_CUE
    wizard = {"type": 326, "path": "W", "drives": "Gate"}
    doc = _driven_doc(31, A=wizard)
    doc.node(name="W", translation=[4, 0, 0])
    _many_animations(doc, cue - 1)  # the fan's is the ninth: its id would be the cue's
    lvl = import_gltf(doc.gltf()).level
    assert _mover(lvl, cue).halts  # the sorcerer's gate
    (fan,) = [m for m in lvl.movers if not m.halts]
    assert fan.tag not in (0, cue)

    doc = _driven_doc(31, A=wizard, B={**wizard, "drives": "Fan"})
    doc.node(name="W", translation=[4, 0, 0])
    with pytest.raises(FormatError, match="id 9 is animation"):
        import_gltf(doc.gltf())


def test_an_animation_past_the_last_id_takes_a_free_one() -> None:
    doc = _driven_doc(12, Torch={"type": 157, "drives": "Gate"})
    _many_animations(doc, 0x100)
    lvl = import_gltf(doc.gltf()).level
    (torch,) = lvl.actors
    tag = struct.unpack_from("<i", lvl.heap, torch.state)[0]
    assert _mover(lvl, tag).halts and len({m.tag for m in lvl.movers}) == 2
    level.encode(lvl.build().slot)  # an id is a byte


def test_an_actor_names_one_other_for_a_state_word() -> None:
    thrower = {"type": 102, "partner": "B", "circles": "K"}
    doc = chest_doc(44, K={"type": 170}, A=thrower, B={"type": 102})
    with pytest.raises(FormatError, match="takes a partner or a circles, not both"):
        import_gltf(doc.gltf())


def test_depth_scale_measures_the_vertices_as_stored() -> None:
    assert math.hypot(100, 502) < gltf_import.DEPTH_REACH
    assert gltf_import.depth_scale([[(100, 0, 502)]], 0) == 1  # z is stored as 504


@pytest.mark.parametrize("scene", ["foundry", "jester"])
def test_ids_a_types_code_names_for_several_animations_are_theirs(scene: str) -> None:
    base = Path("assets/levels") / scene
    g = gltf.load(base / "level.gltf")
    before = {m.tag for m in import_gltf(g, base=base).level.movers}
    g = gltf.load(base / "level.gltf")
    # twelve more animated meshes, whose ids (1 + their index) run over the code's
    (k, *_) = [k for k in g.scene_nodes() if g.nodes[k].mesh is not None]
    channel = next(c for a in g.animations for c in a.channels if c.path == "translation")
    for n in range(12):
        g.scene.append(len(g.nodes))
        g.nodes.append(replace(g.nodes[k], name=f"Extra{n}", children=[], extras={}))
        moved = replace(channel, node=len(g.nodes) - 1)
        g.animations.insert(n, gltf.Animation(f"Extra{n}", [moved]))
    movers = import_gltf(g, base=base).level.movers
    halting = {m.tag for m in movers if m.halts}
    assert halting <= before and halting
    assert not halting & {m.tag for m in movers if not m.halts}


def test_a_burst_gunners_state_holds_its_sink_timer() -> None:
    from indigo.actor_kinds import BURSTGUN_STATE

    doc = chest_doc(62, A={"type": 145}, B={"type": 145})
    a, b = import_gltf(doc.gltf()).level.actors
    assert b.state - a.state == BURSTGUN_STATE >= 0x74 + 4  # BurstGunnerState.sinkTimer
