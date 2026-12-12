"""resident_assets: resident models (gems, keys, digits ...)."""

import math

import pytest

from indigo import resident_assets
from indigo.binio import FormatError
from indigo.gltf_doc_test import Doc, box_doc


def test_resident_names_and_gem_assets() -> None:
    names = resident_assets.names()
    assert names[83] == "gem_1" and names[173] == "key" and names[263] == "digit_3"
    assert names[427] == "letter_b"
    gem = resident_assets.load(87, False)
    assert gem is not None and len(gem.verts) == 14 and gem.normals is None
    assert max(v[2] for v in gem.verts) == 0 and min(v[2] for v in gem.verts) < -50  # z down
    # every face winds inward (right-handed, in model axes), as the disc's gems
    centre = [sum(v[k] for v in gem.verts) / len(gem.verts) for k in range(3)]
    for f in gem.faces:
        a, b, c = (gem.verts[i] for i in f.verts[:3])
        u = [b[k] - a[k] for k in range(3)]
        w = [c[k] - a[k] for k in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        assert sum(n[k] * (a[k] - centre[k]) for k in range(3)) < 0
        # flat-shaded in Blender: flat-lit as the disc's gems, normals outward
        assert f.flags == resident_assets.GEM_FLAT
        assert sum(f.normal[k] * (a[k] - centre[k]) for k in range(3)) > 0
        assert abs(math.sqrt(sum(c * c for c in f.normal)) - 127) < 1.5


def test_resident_bake_normals_and_limits() -> None:
    doc = box_doc()  # 1 m: too big for signed bytes at 256 per metre
    with pytest.raises(FormatError, match="past a signed byte"):
        resident_assets.bake(doc.gltf(), 0, 16, False, "box")
    small = Doc()
    pos = [(x, y, z) for y in (0, 0.2) for z in (-0.1, 0.1) for x in (-0.1, 0.1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (1, 5, 7, 3), (3, 7, 6, 2), (2, 6, 4, 0)]
    tris = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
    small.node(name="Box", mesh=small.mesh(pos, tris))
    m = resident_assets.bake(small.gltf(), 0, 16, True, "box")
    assert m.normals is not None and len(m.normals) == 8
    centre = [sum(v[k] for v in m.verts) / 8 for k in range(3)]
    for v, n in zip(m.verts, m.normals, strict=True):  # outward, as the octahedra's
        assert sum((v[k] - centre[k]) * n[k] for k in range(3)) > 0


def test_resident_bake_limits_vertices_to_face_indices() -> None:
    doc = Doc()  # 12 x 12 vertices: past the 7-bit indices simple faces use
    pos = [(x * 0.05 - 0.275, y * 0.05 - 0.275, 0.0) for y in range(12) for x in range(12)]
    tris = [
        t
        for y in range(11)
        for x in range(11)
        for t in (
            (12 * y + x, 12 * y + x + 1, 12 * y + x + 13),
            (12 * y + x, 12 * y + x + 13, 12 * y + x + 12),
        )
    ]
    doc.node(name="Grid", mesh=doc.mesh(pos, tris))
    with pytest.raises(FormatError, match="grid: 144 vertices, at most 127"):
        resident_assets.bake(doc.gltf(), 0, 16, False, "grid")


def test_resident_bake_shading_follows_blender_normals() -> None:
    doc = Doc()  # two triangles: one shaded flat (+Y up, glTF), one smooth
    pos = [(0.0, 0.0, 0.0), (0.1, 0.0, 0.0), (0.0, 0.0, -0.1), (0.1, 0.0, -0.1)]
    up, tilted = (0.0, 1.0, 0.0), (0.6, 0.8, 0.0)
    doc.node(name="Pair", mesh=doc.mesh(pos, [(0, 1, 2), (1, 3, 2)],
             NORMAL=doc.acc("VEC3", [up, up, up, tilted])))  # fmt: skip
    m = resident_assets.bake(doc.gltf(), 0, 16, False, "pair")
    flat, smooth = m.faces
    assert flat.flags == resident_assets.FLAT and flat.normal == (0, 0, -127)  # z down
    assert smooth.flags == 0 and len(m.colors) == 1
