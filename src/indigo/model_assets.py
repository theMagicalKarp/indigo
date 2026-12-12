"""Actor model assets: ``assets/models/<name>/`` holds ``model.gltf``
(one mesh object, its actions, its texture) and ``model.toml``:

    anims = ["Walk", "Hit"]   # glTF action per model animation index; "" = rest pose
    hit_radius = 160          # collision sphere (world units); omitted: from the extent; 0: none
    fps = 15                  # baking rate
    mesh = "Walker"           # the mesh object; omitted: the scene's only mesh

A scene's actor names one with ``model = "actors/walker"`` (its ``anims``,
when given, override the TOML's). Baked models are cached by asset and
animation list, so every level and actor naming one shares the work.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from indigo import assets, conventions, gltf
from indigo.binio import FormatError, expect
from indigo.gltf_import import Baked, bake

KEYS = {"anims", "hit_radius", "fps", "mesh"}


@dataclass(frozen=True)
class ModelSpec:
    anims: tuple[str, ...] = ()
    hit_radius: int | None = None
    fps: float = 15.0
    mesh: str | None = None


def asset_dir(name: str) -> Path:
    return assets.root() / "models" / name


@cache
def load(name: str) -> tuple[gltf.Gltf, ModelSpec]:
    d = asset_dir(name)
    expect((d / "model.gltf").is_file(), f"no model asset {name!r} ({d / 'model.gltf'})")
    toml = d / "model.toml"
    try:
        doc = tomllib.loads(toml.read_text()) if toml.is_file() else {}
    except tomllib.TOMLDecodeError as e:
        raise FormatError(f"{toml}: {e}") from e
    unknown = sorted(set(doc) - KEYS)
    expect(not unknown, f"{toml}: unknown keys {unknown}")
    spec = ModelSpec(
        tuple(str(a) for a in doc.get("anims", [])),
        int(doc["hit_radius"]) if "hit_radius" in doc else None,
        float(doc.get("fps", 15.0)),
        str(doc["mesh"]) if "mesh" in doc else None,
    )
    return gltf.load(d / "model.gltf"), spec


def _mesh_node(g: gltf.Gltf, name: str, spec: ModelSpec) -> int:
    if spec.mesh is not None:
        return g.node(spec.mesh)
    meshes = [k for k in g.scene_nodes() if g.nodes[k].mesh is not None]
    expect(len(meshes) == 1, f"model asset {name!r}: {len(meshes)} meshes; name one (mesh = ...)")
    return meshes[0]


@cache
def baked(name: str, anims: tuple[str | None, ...]) -> Baked:
    """Asset ``name`` baked with one model animation per entry of ``anims``."""
    g, spec = load(name)
    scale = float(conventions.SCALE_PROP.get(g.extras))
    return bake(g, _mesh_node(g, name, spec), list(anims), scale, spec.fps, spec.hit_radius)
