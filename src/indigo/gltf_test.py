"""gltf: the reader (scene graph, animation, skins, morph targets)."""

import json
import struct
from pathlib import Path

import pytest

from indigo import gltf
from indigo.gltf_doc_test import UBYTE, Doc, floor


def test_reader_scene_graph_and_animation() -> None:
    doc = Doc()
    mesh_ = floor(doc, 1.0)
    child = doc.node(False, name="Child", mesh=mesh_, translation=[0, 0, 2])
    doc.node(name="Parent", children=[child], translation=[1, 0, 0], scale=[2, 2, 2])
    times = doc.acc("SCALAR", [0.0, 1.0])
    moves = doc.acc("VEC3", [(1, 0, 0), (1, 4, 0)])
    doc.d["animations"] = [
        {
            "name": "Up",
            "samplers": [{"input": times, "output": moves}],
            "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}}],
        }
    ]
    g = doc.gltf()
    world = g.world()
    assert gltf.apply(world[g.node("Child")], (0, 0, 0)) == (1, 0, 4)  # parent scale 2
    up = g.world(g.pose(g.animation("Up"), 0.5))
    assert gltf.apply(up[g.node("Child")], (0, 0, 0)) == pytest.approx((1, 2, 4))
    assert g.animation("Up").duration == 1.0


def test_reader_skin_and_morph_targets() -> None:
    doc = Doc()
    pos = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
    joints = doc.acc("VEC4", [(0, 0, 0, 0), (1, 0, 0, 0), (1, 0, 0, 0)], UBYTE)
    weights = doc.acc("VEC4", [(1, 0, 0, 0)] * 3)
    m = doc.mesh(pos, [(0, 1, 2)], JOINTS_0=joints, WEIGHTS_0=weights)
    target = doc.acc("VEC3", [(0, 0, 1), (0, 0, 0), (0, 0, 0)])
    doc.d["meshes"][m]["primitives"][0]["targets"] = [{"POSITION": target}]
    j0 = doc.node(name="Root")
    j1 = doc.node(name="Tip", translation=[0, 5, 0])
    ibm = [[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]] * 2
    doc.d["skins"] = [{"joints": [j0, j1], "inverseBindMatrices": doc.acc("MAT4", ibm)}]
    skinned = doc.node(name="Skinned", mesh=m, skin=0, weights=[0.5])
    g = doc.gltf()
    pose = g.pose()
    prim = g.meshes[m][1][0]
    got = g.posed_positions(skinned, prim, pose, g.world(pose))
    # vertex 0 follows joint 0 (morphed half way up z); 1 and 2 follow joint 1 (+5 y)
    assert got == [(0, 0, 0.5), (1, 5, 0), (0, 6, 0)]


def test_cubic_and_step_sampling() -> None:
    c = gltf.Channel(0, "translation", [0.0, 1.0], [(0, 0, 0), (2, 0, 0)], "STEP")
    assert gltf._sample(c, 0.9) == (0, 0, 0)
    # cubic: (in tangent, value, out tangent) per key; zero tangents ease in and out
    z = (0.0, 0.0, 0.0)
    c = gltf.Channel(0, "translation", [0.0, 1.0], [z, z, z, z, (2.0, 0, 0), z], "CUBICSPLINE")
    assert gltf._sample(c, 0.5) == pytest.approx((1, 0, 0))
    assert gltf._sample(c, 0.25)[0] < 0.5


def test_glb_container(tmp_path: Path) -> None:
    doc = Doc()
    doc.node(name="Spawn")
    body = json.dumps({**doc.d, "buffers": []}).encode()
    body += b" " * (-len(body) % 4)
    glb = struct.pack("<III", gltf.GLB_MAGIC, 2, 12 + 8 + len(body))
    glb += struct.pack("<II", len(body), 0x4E4F534A) + body
    path = tmp_path / "x.glb"
    path.write_bytes(glb)
    assert gltf.load(path).nodes[0].name == "Spawn"
