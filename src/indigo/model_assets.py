"""Actor model assets: ``assets/models/<name>/`` holds ``model.gltf``
(one mesh object, its actions, its texture) and ``model.toml``:

    anims = ["Walk", "Hit"]   # glTF action per model animation index; "" = rest pose
    hit_radius = 160          # collision sphere (world units); omitted: from the extent; 0: none
    hit_height = 1400         # an upright capsule instead: straight this far up and down, or
                              # from [top, bottom] (up from the origin), then the round caps
    solid = false             # the sphere only reports touches, stopping nothing (default true)
    fps = 15                  # baking rate
    mesh = "Walker"           # the mesh object; omitted: the scene's only mesh
    attach = ["Hand"]         # empties the game reads as attach points 0, 1, ...

    [hurt]                    # a sphere that hurts the player through these animations
    at = "Hand"               # its centre: one of the attach empties
    radius = 180              # world units
    anims = ["Attack"]        # the actions whose frames carry it
    event = "hit"             # "hit" (the default), "knockback", "pinned" or "crush"
    start = 0                 # the first frame (baked, at fps) carrying it; default 0
    stop = 9                  # the frame it ends before; default: the animation's end

``[[hurt]]`` tables instead give several spheres (each in a collision slot of
its own, 1, 2, ...), no two sharing an animation. A ``[body]`` table (or
several) gives the body another size through some animations, and
``body_event = "contact"`` has a charge into it bonk:

    [body]
    radius = 600
    anims = ["Shield"]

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
from indigo.gltf_import import HURT_EVENTS, Baked, HurtSphere, bake
from indigo.model import COLLISION_SLOTS

KEYS = {
    "anims",
    "hit_radius",
    "hit_height",
    "solid",
    "fps",
    "mesh",
    "attach",
    "hurt",
    "body",
    "body_event",
}
HURT_KEYS = {"at", "radius", "anims"}
HURT_OPTIONAL = {"event", "start", "stop"}
BODY_KEYS = {"radius", "anims"}
# what touching an actor's body raises on the player: SPYRO_EV_CONTACT (a charge into it
# bonks, whatever the actor does), as the originals' that stand a charge
BODY_EVENTS = {"contact": 0x0004}


@dataclass(frozen=True)
class Hurt:
    at: str | None  # the attach empty it is centred on (None: the body's own sphere)
    radius: int
    anims: tuple[str, ...]
    event: str = "hit"  # a key of HURT_EVENTS
    start: int = 0  # the first frame carrying it
    stop: int | None = None  # the frame it ends before (None: the animation's end)


@dataclass(frozen=True)
class ModelSpec:
    anims: tuple[str, ...] = ()
    hit_radius: int | None = None
    fps: float = 15.0
    mesh: str | None = None
    attach: tuple[str, ...] = ()
    hurt: Hurt | None = None  # its first hurt sphere
    solid: bool = True
    hurts: tuple[Hurt, ...] = ()  # each in a collision slot of its own (1, 2, ...)
    body_event: str | None = None  # a key of BODY_EVENTS
    hit_span: tuple[int, int] | None = None  # a capsule's top and bottom


def asset_dir(name: str) -> Path:
    return assets.root() / "models" / name


@cache
def load(name: str) -> tuple[gltf.Gltf, ModelSpec]:
    d = asset_dir(name)
    expect((d / "model.gltf").is_file(), f"no model asset {name!r} ({d / 'model.gltf'})")
    toml = d / "model.toml"
    try:
        doc = tomllib.loads(toml.read_text()) if toml.is_file() else {}
    except (OSError, ValueError) as e:  # not TOML, or not text
        raise FormatError(f"{toml}: {e}") from e
    unknown = sorted(set(doc) - KEYS)
    expect(not unknown, f"{toml}: unknown keys {unknown}")
    hurts = []
    tables = doc.get("hurt", [])
    expect(isinstance(tables, (dict, list)), f"{toml}: hurt must be a table or list of tables")
    for h in [tables] if isinstance(tables, dict) else tables:
        takes = f"{sorted(HURT_KEYS)}, optionally {sorted(HURT_OPTIONAL)}"
        expect(isinstance(h, dict) and HURT_KEYS <= set(h) <= HURT_KEYS | HURT_OPTIONAL,
               f"{toml}: hurt takes {takes}")  # fmt: skip
        hurt = Hurt(str(h["at"]), int(h["radius"]), tuple(str(a) for a in h["anims"]),
                    str(h.get("event", "hit")), int(h.get("start", 0)),
                    int(h["stop"]) if "stop" in h else None)  # fmt: skip
        expect(hurt.stop is None or hurt.stop > hurt.start,
               f"{toml}: hurt stop {hurt.stop} is not after start {hurt.start}")  # fmt: skip
        expect(hurt.event in HURT_EVENTS,
               f"{toml}: hurt event {hurt.event!r}; one of {sorted(HURT_EVENTS)}")  # fmt: skip
        hurts.append(hurt)
    bodies = doc.get("body", [])
    expect(isinstance(bodies, (dict, list)), f"{toml}: body must be a table or list of tables")
    for b in [bodies] if isinstance(bodies, dict) else bodies:
        expect(
            isinstance(b, dict) and set(b) == BODY_KEYS, f"{toml}: body takes {sorted(BODY_KEYS)}"
        )
        hurts.append(Hurt(None, int(b["radius"]), tuple(str(a) for a in b["anims"])))
    event = doc.get("body_event")
    expect(event is None or event in BODY_EVENTS,
           f"{toml}: body_event {event!r}; one of {sorted(BODY_EVENTS)}")  # fmt: skip
    taken = [a for h in hurts for a in h.anims]
    expect(
        len(taken) == len(set(taken)), f"{toml}: an animation carries two hurt spheres or bodies"
    )
    expect(len(hurts) < COLLISION_SLOTS,
           f"{toml}: {len(hurts)} hurt spheres, bodies; at most {COLLISION_SLOTS - 1}")  # fmt: skip
    height, span = doc.get("hit_height"), None
    if height is not None:
        if isinstance(height, list):
            expect(
                len(height) == 2
                and all(isinstance(v, int) and not isinstance(v, bool) for v in height),
                f"{toml}: hit_height {height}",
            )
            top, bottom = height
        else:
            expect(isinstance(height, int) and not isinstance(height, bool),
                   f"{toml}: hit_height {height}")  # fmt: skip
            top, bottom = height, -height
        span = (top, bottom)
        expect(-0x8000 <= span[1] < span[0] < 0x8000, f"{toml}: hit_height {height}")
        expect(int(doc.get("hit_radius", 0)) > 0, f"{toml}: hit_height needs a hit_radius")
    spec = ModelSpec(
        tuple(str(a) for a in doc.get("anims", [])),
        int(doc["hit_radius"]) if "hit_radius" in doc else None,
        float(doc.get("fps", 15.0)),
        str(doc["mesh"]) if "mesh" in doc else None,
        tuple(str(a) for a in doc.get("attach", [])),
        hurts[0] if hurts else None,
        bool(doc.get("solid", True)),
        tuple(hurts),
        event,
        span,
    )
    for hurt in hurts:
        expect(
            hurt.at is None or hurt.at in spec.attach,
            f"{toml}: hurt at {hurt.at!r} is not an attach empty",
        )
        expect(hurt.radius > 0, f"{toml}: hurt radius {hurt.radius}; at least 1")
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
    attach = [g.node(a) for a in spec.attach]
    hurts = [
        HurtSphere(None if h.at is None else spec.attach.index(h.at), h.radius,
                   frozenset(h.anims), HURT_EVENTS[h.event], h.start, h.stop)
        for h in spec.hurts
    ]  # fmt: skip
    node = _mesh_node(g, name, spec)
    events = BODY_EVENTS[spec.body_event] if spec.body_event else 0
    return bake(g, node, list(anims), scale, spec.fps, spec.hit_radius, attach, hurts, spec.solid,
                events, spec.hit_span)  # fmt: skip


def default(name: str) -> Baked:
    """Asset ``name`` baked with its ``model.toml``'s anims (``""``: the rest pose)."""
    return baked(name, tuple(a or None for a in load(name)[1].anims))
