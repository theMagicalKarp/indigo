"""player_asset: the player model, baked from glTF."""

import pytest

from indigo import player_asset
from indigo.binio import FormatError
from indigo.gltf_doc_test import Doc


def _player_doc(actions: dict[str, float] | None = None) -> Doc:
    """Three unit-ish cubes (body, head, tail) as the player's parts; each action
    in ``actions`` raises the head by that many metres over a second."""
    doc = Doc()
    pos = [(x, y, z) for y in (0, 0.2) for z in (-0.1, 0.1) for x in (-0.1, 0.1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (1, 5, 7, 3), (3, 7, 6, 2), (2, 6, 4, 0)]
    tris = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
    for name in ("body", "head", "tail"):
        doc.node(name=name, mesh=doc.mesh(pos, tris))
    doc.d["animations"] = []
    times = doc.acc("SCALAR", [0.0, 1.0])
    for name, dy in (actions or {}).items():
        doc.d["animations"].append({
            "name": name,
            "samplers": [{"input": times, "output": doc.acc("VEC3", [(0, 0, 0), (0, dy, 0)])}],
            "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}}],
        })  # fmt: skip
    return doc


def test_player_anim_names() -> None:
    names = player_asset.anim_names()
    assert len(names) == 46 and names[4] == "turn_around" and names[7] == "anim_7"
    assert names[10] == "sidestep_l1"


def test_player_bake_welds_samples_and_shares_frames() -> None:
    counts = [3] * 46
    s = player_asset.bake(_player_doc({"walk": 0.1}).gltf(), counts)
    assert s.part_ends == (8, 16, 24)  # 8 welded corners per cube
    assert len(s.faces) == 36 and all(f.texture for f in s.faces)
    # the rest pose once, walk's three frames (head raised 0, 0.05, 0.1 m)
    assert len(s.poses) == 3 and s.frames[0] == [0, 0, 0] and s.frames[1] == [0, 1, 2]
    rest, top = s.poses[0], s.poses[2]
    assert all(102 <= top[v][2] - rest[v][2] <= 104 for v in range(8, 16))  # 0.1 m, z even
    assert "walk" not in s.missing and "idle" in s.missing
    m = player_asset.resident_model(s, 1, 9, 0, 0)
    assert len(set(m.anims)) == 46  # one header each; frames shared


def test_player_bake_errors() -> None:
    with pytest.raises(FormatError, match=r"\['wlak'\] match no animation id"):
        player_asset.bake(_player_doc({"wlak": 0.1}).gltf(), [3] * 46)
    with pytest.raises(FormatError, match="past the"):
        player_asset.bake(_player_doc({"jump": 2.0}).gltf(), [3] * 46)
    doc = _player_doc()
    doc.d["nodes"][2]["name"] = "Tail"
    with pytest.raises(FormatError, match="named 'tail'"):
        player_asset.bake(doc.gltf(), [3] * 46)
