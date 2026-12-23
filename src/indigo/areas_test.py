"""Scenes a level includes (``areas``)."""

import json
from pathlib import Path

import pytest

from indigo import actor_kinds, areas, assets
from indigo.binio import FormatError
from indigo.gltf_doc_test import Doc, floor
from indigo.gltf_import import Imported, import_gltf, import_level
from indigo.gltf_import_test import _driven_doc, chest_doc


@pytest.fixture
def scenes(tmp_path: Path, monkeypatch) -> Path:  # noqa: ANN001
    """Where the scenes levels include come from."""
    monkeypatch.setattr(assets, "level_dir", lambda name: tmp_path / name)
    return tmp_path


def _save(scenes: Path, **docs: Doc) -> None:
    import base64

    for name, doc in docs.items():
        uri = "data:application/octet-stream;base64," + base64.b64encode(doc.buf).decode()
        d = {**doc.d, "buffers": [{"byteLength": len(doc.buf), "uri": uri}]}
        (scenes / name).mkdir()
        (scenes / name / "level.gltf").write_text(json.dumps(d))


def _level(level_id: int, **at: tuple) -> Doc:
    """A level including each scene ``at`` a place (glTF's axes)."""
    doc = chest_doc(level_id)
    for name, place in at.items():
        doc.node(name=f"Area {name}", translation=list(place),
                 extras={"indigo": "area", "scene": name})  # fmt: skip
    return doc


def _import(doc: Doc) -> Imported:
    return import_gltf(doc.gltf())


def test_an_areas_objects_stand_where_its_empty_does(scenes: Path) -> None:
    _save(scenes, a=chest_doc(11, Key={"type": 173}, Chest={"type": 174}))
    imp = _import(_level(11, a=(20, 1, -30)))
    alone = import_level(scenes / "a" / "level.gltf")
    assert list(imp.actors) == ["a/Key", "a/Chest"]
    x, y, z = alone.points["Chest"]
    assert imp.points["a/Chest"] == (x + 20 * 1024, y + 30 * 1024, z + 1024)
    # the player starts at the level's spawn; the area's own is kept beside it
    assert imp.level.spawn == alone.level.spawn
    sx, sy, sz = alone.level.spawn.pos
    assert imp.spawn_points["a"].pos == (sx + 20 * 1024, sy + 30 * 1024, sz + 1024)
    # as its own scene has it: its names, and numbers moved with it
    own = imp.area("a")
    assert own.actors == {"Key": 0, "Chest": 1}
    assert own.moved == (20 * 1024, 30 * 1024, 1024)
    assert own.coord("Ground.min", 0) == alone.coord("Ground.min", 0) + 20 * 1024
    assert own.coord(100, 1) == 100 + 30 * 1024


def test_what_an_area_leaves_to_its_type_is_its_own(scenes: Path) -> None:
    """Each locked chest takes the only key of its area, not of the level."""
    doc = chest_doc(11, Key={"type": 173}, Chest={"type": 174})
    _save(scenes, a=doc, b=doc)
    lvl = _import(_level(11, a=(20, 0, 0), b=(40, 0, 0))).level
    keys = [lvl.heap[a.state] for a in lvl.actors if a.type == 174]
    assert keys == [0, 2] and [a.type for a in lvl.actors] == [173, 174, 173, 174]


def test_names_and_groups_are_the_areas(scenes: Path) -> None:
    doc = chest_doc(11, Hen={"type": 10, "path": "A, B", "group": 0, "drop_kind": 85})
    doc.node(name="A", translation=[1, 0, 0])
    doc.node(name="B", translation=[2, 0, 0])
    _save(scenes, a=doc, b=doc)
    imp = _import(_level(11, a=(20, 0, 0), b=(40, 0, 0)))
    assert [a.bytes_["group"] for a in imp.level.actors] == [0, 1]
    hen = next(n for n in imp.gltf.nodes if n.name == "b/Hen")
    assert hen.extras["path"] == "b/A,b/B"
    assert areas._renamed("A, B; C", {"A", "C"}, lambda s: f"a/{s}") == "a/A,B;a/C"
    assert areas._renamed([["A"], "x"], {"A"}, lambda s: f"a/{s}") == [["a/A"], "x"]


def test_a_level_keeps_its_own_way_out_and_sky(scenes: Path) -> None:
    doc = chest_doc(11, Exit={"type": actor_kinds.LEVEL_EXIT}, Key={"type": 173})
    doc.node(name="Dome", mesh=floor(doc, 4.0, y=5.0), extras={"indigo": "sky"})
    door = doc.mesh([(3, 0, -1), (3, 0, 1), (3, 2, 1), (3, 2, -1)], [(0, 1, 2), (0, 2, 3)])
    doc.node(name="Door", mesh=door, extras={"indigo": "portal", "level": 10})
    _save(scenes, a=doc)
    assert len(import_level(scenes / "a" / "level.gltf").level.portals) == 1
    lvl = _import(_level(11, a=(20, 0, 0))).level
    assert [a.type for a in lvl.actors] == [173]
    assert not lvl.portals and not lvl.sky_meshes
    # its door is shut: solid, 23 m along
    x = lvl.spawn.pos[0] + 23 * 1024
    assert any(all(v[0] == x for v in t.verts) for t in lvl.tris)


def test_animation_ids_make_way_for_the_ones_actors_name(scenes: Path) -> None:
    """A war drum's animation has its slot's id, whatever other areas' would have had."""
    plain = _driven_doc(41)  # two animations, 1 and 2
    drum = _driven_doc(41, Drum={"type": 461, "drives": "Gate", "slot": 2})
    drum.d["animations"].reverse()  # Raise, which the drum drives, first
    _save(scenes, a=plain, b=drum)
    lvl = _import(_level(41, a=(20, 0, 0), b=(40, 0, 0))).level
    tags = [m.tag for m in lvl.movers]
    assert len(set(tags)) == 4 and tags.count(2) == 1
    held = next(m for m in lvl.movers if m.tag == 2)
    assert held.holds  # the drum's
    _save(scenes, c=drum)
    with pytest.raises(FormatError, match="'b/Drum' and 'c/Drum' both drive .* id 2"):
        _import(_level(41, b=(20, 0, 0), c=(40, 0, 0)))


def test_a_level_has_one_of_what_runs_it() -> None:
    g = chest_doc(63, A={"type": actor_kinds.WARLORD}, B={"type": actor_kinds.WARLORD})
    with pytest.raises(FormatError, match="one warlord at most: 'A', 'B'"):
        areas._check_once(g.gltf(), {})


def _walled() -> Doc:
    """A floor 8 m square with a wall along its -x and its -y edge (Blender's axes)."""
    doc = chest_doc(11)
    wall = [(-4, 0, 4), (-4, 0, -4), (-4, 1, -4), (-4, 1, 4)]
    doc.node(name="West", mesh=doc.mesh(wall, [(0, 1, 2), (0, 2, 3)]))
    wall = [(4, 0, 4), (-4, 0, 4), (-4, 1, 4), (4, 1, 4)]
    doc.node(name="South", mesh=doc.mesh(wall, [(0, 1, 2), (0, 2, 3)]))
    return doc


@pytest.mark.parametrize(("side", "gone"), [("-x", "West"), ("-y", "South")])
def test_an_area_opens_one_side(scenes: Path, side: str, gone: str) -> None:
    g = areas._opened(_walled().gltf(), {"open_side": side}, "area")
    faces = {n.name: len(g.meshes[n.mesh][1][0].tris) for n in g.nodes if n.mesh is not None}
    assert faces == {"Ground": 2, "West": 2, "South": 2} | {gone: 0}
    # and in the level that includes it
    _save(scenes, a=_walled())
    doc = _level(11, a=(20, 0, 0))
    closed = _import(doc).level.tris
    doc.d["nodes"][-1]["extras"]["open_side"] = side
    assert len(_import(doc).level.tris) < len(closed)


def test_opening_a_side_leaves_what_an_animated_parent_moves() -> None:
    """A door under an animated empty keeps its faces, and is not the scene's edge."""
    doc = _walled()
    door = [(-5, 0, 1), (-5, 0, -1), (-5, 1, -1), (-5, 1, 1)]
    leaf = doc.node(root=False, name="Door", mesh=doc.mesh(door, [(0, 1, 2), (0, 2, 3)]))
    hinge = doc.node(name="Hinge", children=[leaf])
    times, up = doc.acc("SCALAR", [0.0, 1.0]), doc.acc("VEC3", [(0, 0, 0), (0, 1, 0)])
    doc.d["animations"] = [
        {
            "name": "Raise",
            "samplers": [{"input": times, "output": up}],
            "channels": [{"sampler": 0, "target": {"node": hinge, "path": "translation"}}],
        }
    ]
    g = areas._opened(doc.gltf(), {"open_side": "-x"}, "area")
    faces = {n.name: len(g.meshes[n.mesh][1][0].tris) for n in g.nodes if n.mesh is not None}
    assert faces == {"Ground": 2, "West": 0, "South": 2, "Door": 2}


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"extras": {"indigo": "area"}}, "no scene ''"),
        ({"extras": {"indigo": "area", "scene": "b"}}, "no scene 'b'"),
        ({"rotation": [0, 1, 0, 0]}, "clear its rotation and scale"),
        ({"scale": [2, 2, 2]}, "clear its rotation and scale"),
        (
            {"extras": {"indigo": "area", "scene": "a", "open_side": "west"}},
            "open_side 'west', not one of",
        ),
        (
            {"extras": {"indigo": "area", "scene": "a", "open_side": "+x"}},
            "no wall stands along its \\+x",
        ),
    ],
)
def test_an_area_names_a_scene_and_is_only_moved(scenes: Path, change: dict, why: str) -> None:
    _save(scenes, a=chest_doc(11))
    doc = _level(11, a=(20, 0, 0))
    doc.d["nodes"][-1].update(change)
    with pytest.raises(FormatError, match=why):
        _import(doc)


def test_an_area_is_one_scene_of_the_levels_host(scenes: Path) -> None:
    zoned = chest_doc(11)
    zoned.d["nodes"][0]["extras"] = {"indigo_zone": 0}
    _save(scenes, a=chest_doc(11), other=chest_doc(12), zoned=zoned)
    _save(scenes, nest=_level(11, a=(9, 0, 0)))
    with pytest.raises(FormatError, match="hosted by level 12, not 11"):
        _import(_level(11, other=(20, 0, 0)))
    with pytest.raises(FormatError, match="visibility zone"):
        _import(_level(11, zoned=(20, 0, 0)))
    with pytest.raises(FormatError, match="includes an area itself"):
        _import(_level(11, nest=(20, 0, 0)))
    twice = _level(11, a=(20, 0, 0))
    twice.node(name="Again", extras={"indigo": "area", "scene": "a"})
    with pytest.raises(FormatError, match="already includes 'a'"):
        _import(twice)
