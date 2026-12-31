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
per vertex (58, 506) get normals from the geometry. A face shaded flat in
Blender (its corners' exported normals agree, or the mesh exports none) is
flat-lit instead, as most of the disc's resident faces: the game lights it by
that one normal and tints it itself (gems by value), ignoring its colours.
``model.toml`` may set ``shadow`` (the drop-shadow size byte, default 16) and
``mesh``. ``load_asset`` reads a simple model a level carries the same way
(``assets/models/flight/...``: the flight HUD's).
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
FACE_NORMAL = 127  # flat-lit face normal length (as the disc's)
FLAT = 1  # SimpleFace flags: flat-lit
GEM_FLAT = 3  # the disc's gems also set bit 1 (meaning unknown)
FLAT_COS = 0.999  # corner normals this close count as one (a flat-shaded face)
GREY = (127, 127, 127)  # the colour flat-lit models carry (unused by their faces)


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
    from indigo.builder import GEM_SLOTS

    return _load(d, normals, GEM_FLAT if slot in GEM_SLOTS else FLAT)


@cache
def load_asset(name: str) -> model.SimpleModel:
    """A simple model a level carries (``assets/models/<name>``, as the
    resident ones: the flight HUD's icons, time bonuses and caret)."""
    d = assets.root() / "models" / name
    expect((d / "model.gltf").is_file(), f"no simple model asset {name!r} ({d / 'model.gltf'})")
    return _load(d, False, FLAT)


def _load(d: Path, normals: bool, flat: int) -> model.SimpleModel:
    toml = d / "model.toml"
    try:
        spec = tomllib.loads(toml.read_text()) if toml.is_file() else {}
    except (OSError, ValueError) as e:  # not TOML, or not text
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
    return bake(g, node, int(spec.get("shadow", 16)), normals, d.name, flat)


def bake(
    g: gltf.Gltf, node: int, shadow: int, normals: bool, name: str, flat: int = FLAT
) -> model.SimpleModel:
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
            n = _face_normal(prim.normals, (a, b, c), [verts[pts[k]] for k in (a, b, c)])
            if n is not None:
                faces.append(model.SimpleFace((pts[a], pts[b], pts[c], pts[c]), flat, normal=n))
                continue
            ci = []
            for k in (a, b, c):
                vc = prim.colors[k] if prim.colors else None
                rgb = tuple(
                    min(255, round(srgb(factor[i] * (vc[i] if vc else 1.0)) * 255))
                    for i in range(3)
                )
                ci.append(colors.setdefault((rgb[0], rgb[1], rgb[2]), len(colors)))
            # z down mirrors the model, flipping the winding, and the game winds
            # simple faces the other way round from glTF (as the disc's gems): the
            # two cancel, as in the actor models
            faces.append(
                model.SimpleFace(
                    (pts[a], pts[b], pts[c], pts[c]), colors=(ci[0], ci[1], ci[2], ci[2])
                )
            )
    if not colors:
        colors[GREY] = 0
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


def _face_normal(
    normals: list[gltf.Vec] | None,
    tri: tuple[int, int, int],
    corners: list[tuple[int, int, int]],
) -> tuple[int, int, int] | None:
    """A flat-shaded face's normal in model axes, FACE_NORMAL long (None: the
    face is shaded smooth). A mesh without normals is flat (as glTF reads it)."""
    if normals is None:
        # the faces wind inward (as the game's), so b and c swap
        a, c, b = corners
        u = [b[k] - a[k] for k in range(3)]
        w = [c[k] - a[k] for k in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
    else:
        units = []
        for k in tri:
            x, y, z = normals[k]
            length = math.sqrt(x * x + y * y + z * z) or 1.0
            units.append((x / length, -z / length, -y / length))  # model axes
        if any(sum(p * q for p, q in zip(units[0], u, strict=True)) < FLAT_COS for u in units):
            return None
        n = tuple(sum(u[k] for u in units) for k in range(3))
    length = math.sqrt(sum(x * x for x in n)) or 1.0
    return (round(n[0] / length * FACE_NORMAL), round(n[1] / length * FACE_NORMAL),
            round(n[2] / length * FACE_NORMAL))  # fmt: skip


def _normals(
    verts: list[tuple[int, int, int]], faces: list[model.SimpleFace]
) -> list[tuple[int, int, int]]:
    """Per-vertex normals: the sum of the faces' (outward) normals, NORMAL long."""
    acc = [[0.0, 0.0, 0.0] for _ in verts]
    for f in faces:
        # the faces wind inward (as the game's), so b and c swap
        a, c, b = (verts[i] for i in f.verts[:3])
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
