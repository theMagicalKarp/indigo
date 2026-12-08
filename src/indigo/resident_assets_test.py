"""resident_assets: resident models (gems, keys, digits ...)."""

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
