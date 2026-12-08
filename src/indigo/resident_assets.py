"""Resident models from glTF: ``assets/models/resident/<name>/model.gltf``.

``pete`` carries a simple model (``model.SimpleModel``) in each of
``builder.RESIDENT_SLOTS``: gems, the dragon egg, keys, HUD icons, digits and
letters. A slot whose asset exists is baked from it; the rest stay generated
octahedra. ``<name>`` is the slot's actor type, lowercased without its
``ACTOR_TYPE_`` prefix (``gem_1``, ``key``, ``hud_gem_icon``; digits are
``digit_0`` .. ``digit_9``, letters ``letter_a`` .. ``letter_z``).

The file holds one mesh (its only mesh, or the one named in ``model.toml``'s
``mesh``), standing on its origin, facing +X. Simple models are small: a
vertex is a signed byte per axis, 4 world units each (1 m = 256), so a model
reaches at most 0.5 m from its origin. Faces are gouraud triangles coloured
per corner (vertex colour x base colour; no textures); slots the game lights
per vertex (58, 506) get normals from the geometry. ``model.toml`` may set
``shadow`` (the drop-shadow size byte, default 16) and ``mesh``.
"""

from __future__ import annotations

import math
import tomllib
from functools import cache
from pathlib import Path

from indigo import assets, game, gltf, model
from indigo.binio import FormatError, expect
from indigo.gltf_import import srgb

UNITS_PER_METRE = 256  # simple-model bytes: 4 world units each
NORMAL = 100  # normal vector length (as the generated octahedra's)


@cache
def names() -> dict[int, str]:
    """Asset directory name per resident slot."""
    from indigo.builder import RESIDENT_SLOTS

    by_id = game.RESIDENT_ACTOR_TYPES
    out = {}
    for s in RESIDENT_SLOTS:
        if 260 <= s <= 269:
            out[s] = f"digit_{s - 260}"
        elif 426 <= s <= 451:
            out[s] = f"letter_{chr(ord('a') + s - 426)}"
        else:
            out[s] = by_id.get(s, f"slot_{s}")
    return out


def asset_dir(slot: int) -> Path:
    return assets.root() / "models/resident" / names()[slot]


@cache
def load(slot: int, normals: bool) -> model.SimpleModel | None:
    """The slot's model from its asset (None: no asset)."""
    d = asset_dir(slot)
    if not (d / "model.gltf").is_file():
        return None
    toml = d / "model.toml"
    try:
        spec = tomllib.loads(toml.read_text()) if toml.is_file() else {}
    except tomllib.TOMLDecodeError as e:
        raise FormatError(f"{toml}: {e}") from e
    unknown = sorted(set(spec) - {"shadow", "mesh"})
    expect(not unknown, f"{toml}: unknown keys {unknown}")
    g = gltf.load(d / "model.gltf")
    if "mesh" in spec:
        node = g.node(str(spec["mesh"]))
    else:
        meshes = [k for k in g.scene_nodes() if g.nodes[k].mesh is not None]
        expect(len(meshes) == 1, f"{d.name}: {len(meshes)} meshes; name one (mesh = ...)")
        node = meshes[0]
    return bake(g, node, int(spec.get("shadow", 16)), normals, d.name)


def bake(g: gltf.Gltf, node: int, shadow: int, normals: bool, name: str) -> model.SimpleModel:
    """A simple model from a mesh node in its rest pose: x forward, y left,
    z down (the model stands on its origin), signed bytes."""
    world = g.world()
    inv = gltf.invert(world[node])
    pose = g.pose()
    verts: list[tuple[int, int, int]] = []
    index: dict[tuple[int, int, int], int] = {}
    colors: dict[tuple[int, int, int], int] = {}
    faces: list[model.SimpleFace] = []
    for prim in g.meshes[g.nodes[node].mesh or 0][1]:
        mat = g.materials[prim.material] if prim.material is not None else None
        factor = mat.color if mat else (1.0, 1.0, 1.0, 1.0)
        pts = []
        for p in g.posed_positions(node, prim, pose, world):
            x, y, z = gltf.apply(inv, p)  # the object's own frame, glTF axes
            v = (round(x * UNITS_PER_METRE), round(-z * UNITS_PER_METRE),
                 round(-y * UNITS_PER_METRE))  # fmt: skip
            expect(
                all(-128 <= c < 128 for c in v),
                f"{name}: vertex {v} past a signed byte (0.5 m from the model's origin)",
            )
            pts.append(index.setdefault(v, len(index)))
            if len(index) > len(verts):
                verts.append(v)
        for a, b, c in prim.tris:
            ci = []
            for k in (a, c, b):
                vc = prim.colors[k] if prim.colors else None
                rgb = tuple(
                    min(255, round(srgb(factor[i] * (vc[i] if vc else 1.0)) * 255))
                    for i in range(3)
                )
                ci.append(colors.setdefault((rgb[0], rgb[1], rgb[2]), len(colors)))
            # z down mirrors the model: the winding flips back, as the actor models'
            faces.append(
                model.SimpleFace(
                    (pts[a], pts[c], pts[b], pts[b]), colors=(ci[0], ci[1], ci[2], ci[2])
                )
            )
    # faces name vertices and colours by 7-bit indices
    expect(len(verts) < 0x80, f"{name}: {len(verts)} vertices, at most 127")
    expect(len(colors) < 0x80, f"{name}: {len(colors)} distinct colours, at most 127")
    expect(len(faces) <= 0xFF, f"{name}: {len(faces)} faces, at most 255")
    return model.SimpleModel(
        shadow,
        verts,
        [(*c, 0) for c in colors],
        faces,
        _normals(verts, faces) if normals else None,
    )


def _normals(
    verts: list[tuple[int, int, int]], faces: list[model.SimpleFace]
) -> list[tuple[int, int, int]]:
    """Per-vertex normals: the sum of the faces' (outward) normals, NORMAL long."""
    acc = [[0.0, 0.0, 0.0] for _ in verts]
    for f in faces:
        a, b, c = (verts[i] for i in f.verts[:3])
        u = [b[k] - a[k] for k in range(3)]
        w = [c[k] - a[k] for k in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        for i in f.verts[:3]:
            for k in range(3):
                acc[i][k] += n[k]
    out = []
    for n in acc:
        length = math.sqrt(sum(x * x for x in n)) or 1.0
        out.append((round(n[0] / length * NORMAL), round(n[1] / length * NORMAL),
                    round(n[2] / length * NORMAL)))  # fmt: skip
    return out
