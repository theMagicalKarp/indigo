"""glTF scenes as levels: a Blender export turned into ``builder.Level`` calls.

    imp = import_level(Path("level.gltf"))
    lvl = imp.level            # a builder.Level: add more, then .build()
    x, y, z = imp.points["Enemy"]

**Frames.** glTF is +Y up in metres; the game is +Z up in world units. A glTF
point (x, y, z) lands at ``origin + scale * (x, -z, y)``: Blender's own X, Y
and Z (the exporter's +Y-up conversion undone), ``scale`` world units per
metre (``SCALE``, 1024: the player is about 0.7 m across) and ``origin`` keeping
everything at positive coordinates. The scene's custom properties override
both (``indigo_scale``, ``indigo_origin`` [x, y, z] world units), and pick the
host level (``indigo_level``), the sky (``indigo_sky`` [r, g, b] 0..255) and
PNGs replacing the engine's flame, shadow and sprite textures in this level
(``indigo_tex_flame`` / ``_shadow`` / ``_sprite``, paths relative to the scene).

**Meshes** become world geometry: every triangle drawn and solid (what is
drawn is what the player stands on). Triangles wider or taller than the collision
format allows are split. A triangle's corners take the primitive's vertex
colours (COLOR_0) times its material's base colour; its texture is the
material's base-colour image. With UVs (TEXCOORD_0) the image is mapped
through them, wrapping (repeat) outside 0..1: each triangle's texture is
baked for the renderer (``geom.uvbake``; matching triangles share one).
Without UVs the image, resampled to 32 x 32 and quantized to 16 colours
(``geom.textures.from_rgba``), covers each face whole.
Untextured materials draw their colours over plain white. A double-sided
material draws both faces.

**Conventions** (an object's or material's custom properties; names as a
fallback, case-insensitive, Blender's ``.001`` suffixes ignored):

    object  indigo = "spawn"     an empty: the player starts standing here, facing
                                its +X axis  (name "spawn...")
            indigo = "gem"       an empty: a gem on the floor here; ``value``
                                1/2/5/10/25 (name "gem...")
            indigo = "actor"     an empty: an actor of ``type`` facing its +X,
                                record fields by name (ACTOR_FIELDS) over the
                                type's (actor_kinds), ``state`` (hex bytes) or
                                ``path`` (named objects), ``model`` (a model
                                mesh in the scene) with ``anims``
            indigo = "point"     an empty: just a named place (``points``)
            indigo = "model"     a mesh used as an actor model (``model``),
                                not world geometry
            indigo = "collision" collision only, not drawn (name "...-col")
            indigo = "render"    drawn, not solid (name "...-nocol")
    material indigo_ground = "hazard" or a trigger type (int), with
                                ``indigo_trigger_data`` (list of ints): its
                                triangles' ground code (name "hazard...")
            indigo_collide / indigo_render = false: as the object roles

Other empties are ``points`` too (by name, world units).

**Animations.** A mesh object an animation moves (its own or an ancestor's
transform) becomes a mover (``Level.moving``): its world chunks and collision
are keyframed, looping over the animation's length. Keys are sampled at the
animation's keyframe times, at most ``MAX_KEY_GAP`` seconds apart (vertex
keys blend linearly, so rotations need close keys). ``model()`` bakes an
animated mesh (node transforms, skinning, morph targets) into an actor
model's vertex frames.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from indigo import actor_kinds, archive, gltf, mesh
from indigo import model as model_codec
from indigo.binio import FormatError, expect
from indigo.builder import (
    LEVEL_TEXTURES,
    TRIGGER_HAZARD,
    Affine,
    Level,
)
from indigo.geom import chunks as geom_chunks
from indigo.geom import collision as geom_collision
from indigo.geom import textures as geom_textures
from indigo.geom import uvbake

Vec3 = tuple[int, int, int]
Rgb = tuple[int, int, int]
FVec = tuple[float, float, float]

SCALE = 1024  # world units per metre
ORIGIN = (0x10000, 0x10000, 0x2000)  # where the glTF origin lands
MAX_KEY_GAP = 0.25  # seconds between a mover's keyframes, at most
TICKS_PER_SECOND = 60  # world-animation ticks (VSyncs)
NEUTRAL = 128  # a vertex colour that leaves the texture as it is
FACE_DOUBLE_SIDED = 0x4  # detail face flag
TRIGGERS = {"hazard": TRIGGER_HAZARD}
ACTOR_FIELDS = (*archive.ACTOR_BYTE_FIELDS, "flags", "ground_code")
ROLES = ("spawn", "gem", "actor", "point", "model", "collision", "render")
WHITE = geom_textures.Image(geom_textures.TEX, geom_textures.TEX, [(255, 255, 255)] * 32 * 32)


def _base_name(name: str) -> str:
    return re.sub(r"\.\d+$", "", name).lower()


def node_role(node: gltf.Node) -> str | None:
    """The object's ``indigo`` property, or the role its name implies."""
    role = node.extras.get("indigo")
    if role is not None:
        expect(role in ROLES, f"node {node.name!r}: unknown indigo role {role!r}")
        return str(role)
    name = _base_name(node.name)
    if node.mesh is None:
        for r in ("spawn", "gem"):
            if name.startswith(r):
                return r
        return "point"
    if name.endswith(("-nocol", "_nocol")):
        return "render"
    if name.endswith(("-col", "_col")):
        return "collision"
    return None


def srgb(c: float) -> float:
    """A linear colour component (glTF factors and vertex colours) as sRGB."""
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def split_tri(tri: tuple[Vec3, Vec3, Vec3]) -> list[tuple[Vec3, Vec3, Vec3]]:
    """``tri`` split at its longest edges until every piece fits the collision
    triangle limits (x/y within MAX_XY_SPAN, z within MAX_Z_SPAN, with margin
    for the 16-unit snap)."""
    zero = (0.0, 0.0)
    return [piece for piece, _ in split_uv_tri(tri, (zero, zero, zero))]


def split_uv_tri(
    tri: tuple[Vec3, Vec3, Vec3], uvs: uvbake.TriUV
) -> list[tuple[tuple[Vec3, Vec3, Vec3], uvbake.TriUV]]:
    """``split_tri``, each piece with its corners' UVs (``uvs`` are ``tri``'s)."""
    lim_xy = geom_collision.MAX_XY_SPAN - geom_collision.UNIT
    lim_z = geom_collision.MAX_Z_SPAN - geom_collision.UNIT
    spans = [max(p[k] for p in tri) - min(p[k] for p in tri) for k in range(3)]
    if spans[0] <= lim_xy and spans[1] <= lim_xy and spans[2] <= lim_z:
        return [(tri, uvs)]
    # (edge start, edge end, opposite), by corner index
    k = max(range(3), key=lambda k: math.dist(tri[k], tri[(k + 1) % 3]))
    i, j, o = k, (k + 1) % 3, (k + 2) % 3
    p, q, r = tri[i], tri[j], tri[o]
    m: Vec3 = ((p[0] + q[0]) // 2, (p[1] + q[1]) // 2, (p[2] + q[2]) // 2)
    um = ((uvs[i][0] + uvs[j][0]) / 2, (uvs[i][1] + uvs[j][1]) / 2)
    return split_uv_tri((p, m, r), (uvs[i], um, uvs[o])) + split_uv_tri(
        (m, q, r), (um, uvs[j], uvs[o])
    )


@dataclass
class Imported:
    level: Level
    gltf: gltf.Gltf
    points: dict[str, Vec3] = field(default_factory=dict)  # every node's origin (world units)
    bounds: dict[str, tuple[Vec3, Vec3]] = field(default_factory=dict)  # mesh nodes, rest pose
    scale: float = SCALE
    origin: Vec3 = ORIGIN
    sources: dict[int, int] = field(default_factory=dict)  # glTF image -> level UV source

    def ref(self, name: str) -> Vec3:
        """A named node's origin (world units)."""
        expect(name in self.points, f"no object named {name!r}")
        return self.points[name]

    def coord(self, ref: str | float, axis: int) -> int:
        """A named reference on one world axis (0 x, 1 y, 2 z): ``<node>.min``
        / ``.max`` (also ``.bottom`` / ``.top``) are its bounds, a bare
        ``<node>`` its origin; a number is taken as is."""
        if not isinstance(ref, str):
            return round(ref)
        name, _, edge = ref.rpartition(".")
        if edge in ("min", "max", "bottom", "top"):
            expect(name in self.bounds, f"{ref!r}: no mesh object named {name!r}")
            lo, hi = self.bounds[name]
            return (lo if edge in ("min", "bottom") else hi)[axis]
        return self.ref(ref)[axis]

    def to_world(self, p: FVec) -> FVec:
        x, y, z = p
        ox, oy, oz = self.origin
        return ox + self.scale * x, oy - self.scale * z, oz + self.scale * y

    def model(self, name: str, anims: list[str | None], fps: float = 15.0) -> model_codec.Model:
        """The mesh object ``name`` as an actor model: one model animation per
        entry of ``anims`` (a glTF animation baked at ``fps``, or None: the
        rest pose), positioned relative to the object's own origin."""
        return bake_model(self.gltf, self.gltf.node(name), anims, self.scale, fps)


def import_level(path: Path, level_id: int | None = None) -> Imported:
    return import_gltf(gltf.load(path), level_id, path.parent)


class NoCustomProperties(FormatError):
    """The scene carries no ``indigo*`` custom property at all: it was exported
    without Blender's "Include -> Custom Properties"."""


def has_indigo_properties(g: gltf.Gltf) -> bool:
    extras = [g.extras] + [n.extras for n in g.nodes] + [m.extras for m in g.materials]
    return any(k == "indigo" or k.startswith("indigo_") for ex in extras for k in ex)


def import_gltf(g: gltf.Gltf, level_id: int | None = None, base: Path = Path(".")) -> Imported:
    if not has_indigo_properties(g):
        raise NoCustomProperties(
            "the scene has no indigo custom properties: export with "
            "Include -> Custom Properties checked"
        )
    ex = g.extras
    lvl = Level()
    if level_id is not None or "indigo_level" in ex:
        lvl.level_id = int(level_id if level_id is not None else ex["indigo_level"])
    if "indigo_sky" in ex:
        r, g_, b = (int(v) for v in ex["indigo_sky"])
        lvl.sky_color = (r, g_, b)
    expect(
        "indigo_tex_player" not in ex,
        "indigo_tex_player: the player's skin is shared by every level "
        "(assets/textures/engine/player.png), not per level",
    )
    for name in LEVEL_TEXTURES:
        if f"indigo_tex_{name}" in ex:
            png_path = base / str(ex[f"indigo_tex_{name}"])
            expect(png_path.is_file(), f"indigo_tex_{name}: no file {png_path}")
            lvl.engine_textures[name] = png_path
    origin = tuple(int(v) for v in ex.get("indigo_origin", ORIGIN))
    imp = Imported(lvl, g, scale=float(ex.get("indigo_scale", SCALE)))
    imp.origin = (origin[0], origin[1], origin[2])
    world = g.world()
    textures: dict[int | None, int] = {}
    triggers: dict[tuple[int, ...], int] = {}
    movers = _movers(g)
    spawned = False
    actors: list[int] = []
    for k in g.scene_nodes():
        node = g.nodes[k]
        role = node_role(node)
        pos = imp.to_world(gltf.apply(world[k], (0.0, 0.0, 0.0)))
        ipos = (round(pos[0]), round(pos[1]), round(pos[2]))
        imp.points[node.name] = ipos
        if node.mesh is not None:
            imp.bounds[node.name] = _bounds(imp, k, world)
        if role in ("spawn", "gem", "actor", "point"):
            if node.mesh is not None and role == "point":
                continue
            if role == "spawn":
                expect(not spawned, "two spawn points")
                lvl.spawn_on(ipos[0], ipos[1], ipos[2], _yaw(imp, world[k]))
                spawned = True
            elif role == "gem":
                lvl.gem(ipos[0], ipos[1], ipos[2], int(node.extras.get("value", 1)))
            elif role == "actor":
                actors.append(k)
            continue
        if node.mesh is None or role == "model":
            continue
        if k in movers:
            anim, ancestor = movers[k]
            keys, segments = _bake_mover(g, imp, anim, ancestor)
            with lvl.moving(keys, segments, tag=1 + g.animations.index(anim)):
                _add_mesh(imp, k, world, role, textures, triggers)
        else:
            _add_mesh(imp, k, world, role, textures, triggers)
    expect(spawned, "no spawn point: add an empty named 'spawn' (or indigo = \"spawn\")")
    models: dict[int, tuple] = {}
    for k in actors:
        _actor(imp, g.nodes[k], world[k], models)
    return imp


def _bounds(imp: Imported, k: int, world: dict[int, gltf.Mat]) -> tuple[Vec3, Vec3]:
    """A mesh node's world-space bounds in its rest pose (world units)."""
    g = imp.gltf
    pose = g.pose()
    pts = [
        imp.to_world(p)
        for prim in g.meshes[g.nodes[k].mesh or 0][1]
        for p in g.posed_positions(k, prim, pose, world)
    ]
    lo = tuple(round(min(p[i] for p in pts)) for i in range(3))
    hi = tuple(round(max(p[i] for p in pts)) for i in range(3))
    return (lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])


def _names(v: object) -> list[str]:
    """A list property: a list, or a comma-separated string (custom-property
    panels edit strings more easily than string arrays)."""
    if isinstance(v, str):
        return [x.strip() for x in v.split(",")]
    if not isinstance(v, list):
        raise FormatError(f"expected a list of names, not {v!r}")
    return [str(x) for x in v]


def _yaw(imp: Imported, m: gltf.Mat) -> int:
    """An object's facing (its +X axis) as an 8-bit world angle."""
    pos = imp.to_world(gltf.apply(m, (0.0, 0.0, 0.0)))
    fwd = imp.to_world(gltf.apply(m, (1.0, 0.0, 0.0)))
    return round(math.atan2(fwd[1] - pos[1], fwd[0] - pos[0]) * 128 / math.pi) & 0xFF


def _actor_model(
    imp: Imported,
    name: str,
    type_: int,
    kind: actor_kinds.Kind | None,
    ex: dict,
    models: dict[int, tuple],
) -> None:
    """Add the model an actor's ``model`` / ``anims`` name, once per type: a
    model mesh in the scene, or an asset (``actors/walker``,
    ``synth.model_assets``) whose ``model.toml`` gives the default anims."""
    from indigo import model_assets

    model = str(ex.pop("model"))
    asset = "/" in model
    if "anims" in ex:
        anims = tuple(_names(ex.pop("anims")))
    else:
        anims = model_assets.load(model)[1].anims if asset else ()
    count = int(ex.pop("anim_count", kind.anims if kind else len(anims)))
    expect(len(anims) <= count, f"actor {name!r}: more anims than its type's {count}")
    key = (model, anims, count)
    if type_ in models:
        expect(models[type_] == key, f"type {type_} actors name different models")
        return
    models[type_] = key
    full = tuple(a or None for a in anims) + (None,) * (count - len(anims))
    if asset:
        baked = model_assets.baked(model, full)
    else:
        baked = bake(imp.gltf, imp.gltf.node(model), list(full), imp.scale)
    imp.level.add_model(type_, baked.model, baked.texture)


def _actor(imp: Imported, node: gltf.Node, m: gltf.Mat, models: dict[int, tuple]) -> None:
    """An ``actor`` empty: ``type``, record fields by name (and ``flags`` /
    ``ground_code``) over the type's defaults (``actor_kinds``), ``rot_z``
    from its facing, ``state`` (hex) or a ``path`` of named points, and the
    ``model`` its type draws with (an ``indigo = "model"`` mesh in the scene,
    ``anims`` naming a glTF animation per model animation, "" the rest pose)."""
    ex = dict(node.extras)
    expect("type" in ex, f"actor {node.name!r} needs a type")
    type_ = int(ex.pop("type"))
    kind = actor_kinds.KINDS.get(type_)
    pos = imp.points[node.name]
    state = bytes.fromhex(str(ex.pop("state", "")))
    pointers = None
    path_state = kind.path if kind else None
    if "path" in ex:
        expect(path_state is not None, f"actor {node.name!r}: type {type_} takes no path")
        nodes = [imp.ref(name) for name in _names(ex.pop("path"))]
        state, pointers = path_state(nodes)  # ty: ignore[not-callable]
    elif kind is not None and path_state is not None:
        raise FormatError(f"actor {node.name!r}: a {kind.name} needs a path")
    if "model" in ex:
        _actor_model(imp, node.name, type_, kind, ex, models)
    ex.pop("indigo", None)
    fields = dict(kind.fields) if kind else {}
    fields["rot_z"] = _yaw(imp, m)
    unknown = sorted(set(ex) - set(ACTOR_FIELDS))
    expect(not unknown, f"actor {node.name!r}: unknown properties {unknown}")
    fields.update({k: int(v) for k, v in ex.items()})
    imp.level.actor(type_, pos, state, pointers, **fields)


def _material_texture(
    imp: Imported, mat: gltf.Material | None, textures: dict[int | None, int]
) -> int:
    key = mat.image if mat else None
    if key not in textures:
        img = imp.gltf.images[key] if key is not None else None
        if key is not None and img is None:
            raise FormatError(f"material {mat.name if mat else ''!r}: only PNG textures")
        textures[key] = imp.level.texture(geom_textures.from_rgba(*img) if img else WHITE)
    return textures[key]


def _uv_source(imp: Imported, mat: gltf.Material | None) -> int | None:
    """The level's UV source for ``mat``'s base-colour image (None: untextured)."""
    if mat is None or mat.image is None:
        return None
    if mat.image not in imp.sources:
        img = imp.gltf.images[mat.image]
        if img is None:
            raise FormatError(f"material {mat.name!r}: only PNG textures")
        imp.sources[mat.image] = imp.level.source(uvbake.Source(*img))
    return imp.sources[mat.image]


def _ground_code(
    lvl: Level, mat: gltf.Material | None, triggers: dict[tuple[int, ...], int]
) -> int | None:
    if mat is None:
        return None
    kind = mat.extras.get("indigo_ground")
    if kind is None and _base_name(mat.name).startswith("hazard"):
        kind = "hazard"
    if kind is None:
        return None
    if isinstance(kind, str):
        expect(kind in TRIGGERS, f"material {mat.name!r}: unknown ground {kind!r}")
        type_ = TRIGGERS[kind]
        data = [0, 0] if type_ == TRIGGER_HAZARD else []
    else:
        type_, data = int(kind), []
    data = [int(v) for v in mat.extras.get("indigo_trigger_data", data)]
    key = (type_, *data)
    if key not in triggers:
        triggers[key] = lvl.trigger(type_, *data)
    return triggers[key]


def _add_mesh(
    imp: Imported,
    k: int,
    world: dict[int, gltf.Mat],
    role: str | None,
    textures: dict[int | None, int],
    triggers: dict[tuple[int, ...], int],
) -> None:
    g, lvl = imp.gltf, imp.level
    pose = g.pose()
    for prim in g.meshes[g.nodes[k].mesh or 0][1]:
        mat = g.materials[prim.material] if prim.material is not None else None
        extras = mat.extras if mat else {}
        render = role != "collision" and extras.get("indigo_render", True) is not False
        collide = role != "render" and extras.get("indigo_collide", True) is not False
        source = _uv_source(imp, mat) if render and prim.uvs is not None else None
        texture = _material_texture(imp, mat, textures) if render and source is None else 0
        code = _ground_code(lvl, mat, triggers)
        factor = mat.color if mat else (1.0, 1.0, 1.0, 1.0)
        flags = FACE_DOUBLE_SIDED if mat and mat.double_sided else 0
        pts = [imp.to_world(p) for p in g.posed_positions(k, prim, pose, world)]
        ipts = [(round(x), round(y), round(z)) for x, y, z in pts]
        cols = [_color(prim.colors[i] if prim.colors else None, factor) for i in range(len(pts))]
        for a, b, c in prim.tris:
            tri = (ipts[a], ipts[b], ipts[c])
            color = {ipts[a]: cols[a], ipts[b]: cols[b], ipts[c]: cols[c]}
            uvs = prim.uvs or [(0.0, 0.0)] * len(pts)
            for piece, puv in split_uv_tri(tri, (uvs[a], uvs[b], uvs[c])):
                if render:
                    face = geom_chunks.Face(
                        # (0, 1, 2) clockwise seen from the front, as the disc's
                        (piece[0], piece[2], piece[1]),
                        tuple(_nearest(color, v) for v in (piece[0], piece[2], piece[1])),
                        texture=texture,
                        flags=flags,
                    )
                    if source is None:
                        lvl.add_face(face)
                    else:
                        lvl.add_uv_face(face, source, (puv[0], puv[2], puv[1]))
                if collide:
                    lvl.add_collision_tri(piece, code)


def _nearest(colors: dict[Vec3, Rgb], v: Vec3) -> Rgb:
    """The colour at a split triangle's corner: its nearest original corner's."""
    return colors[min(colors, key=lambda p: math.dist(p, v))]


def _color(vc: tuple[float, ...] | None, factor: tuple[float, ...]) -> Rgb:
    c = [factor[k] * (vc[k] if vc else 1.0) for k in range(3)]
    r, g, b = (min(255, round(srgb(x) * NEUTRAL)) for x in c)
    return r, g, b


# ---- animation ------------------------------------------------------------------


def _movers(g: gltf.Gltf) -> dict[int, tuple[gltf.Animation, int]]:
    """Mesh nodes an animation moves: node -> (animation, the animated
    ancestor-or-self). The first animation that moves a node wins."""
    parents = g.parents()
    out: dict[int, tuple[gltf.Animation, int]] = {}
    for anim in g.animations:
        animated = {c.node for c in anim.channels if c.path != "weights"}
        for k in g.scene_nodes():
            if g.nodes[k].mesh is None or k in out:
                continue
            p: int | None = k
            while p is not None and p not in animated:
                p = parents.get(p)
            if p is not None:
                out[k] = (anim, p)
    return out


def key_times(anim: gltf.Animation, max_gap: float = MAX_KEY_GAP) -> list[float]:
    """The animation's keyframe times, with extra samples so none are more than
    ``max_gap`` apart."""
    ts = anim.times() or [0.0]
    out = [ts[0]]
    for t in ts[1:]:
        # float32 key times jitter by ~1e-7 s: a gap a hair over a multiple is that multiple
        n = max(1, math.ceil((t - out[-1]) / max_gap - 1e-4))
        base = out[-1]
        out += [base + (t - base) * j / n for j in range(1, n + 1)]
    return out


def _bake_mover(
    g: gltf.Gltf, imp: Imported, anim: gltf.Animation, node: int
) -> tuple[list[Affine], list[tuple[int, int, int]]]:
    """World-unit transforms (relative to the rest pose the geometry is built
    in) of ``node`` at each key time, and the looping segments between them."""
    rest = g.world()[node]
    inv_rest = gltf.invert(rest)
    times = key_times(anim)
    keys: list[Affine] = []
    for t in times:
        m = gltf.mat_mul(g.world(g.pose(anim, t))[node], inv_rest)  # glTF frame
        keys.append(_to_world_affine(imp, m))
    ticks = [
        max(1, round((b - a) * TICKS_PER_SECOND)) for a, b in zip(times, times[1:], strict=False)
    ]
    segments = [(k, k + 1, t) for k, t in enumerate(ticks)]
    # loop: hold the last key a step, then jump back to the first
    segments.append((len(keys) - 1, len(keys) - 1, 2))
    if len(keys) == 1:
        keys.append(keys[0])
    return keys, segments


def _to_world_affine(imp: Imported, m: gltf.Mat) -> Affine:
    """A glTF-frame transform as one on world positions:
    W(p) = origin + s * A(m(A^-1((p - origin) / s))), A(x, y, z) = (x, -z, y)."""
    a = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    at = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]  # A^-1 = A^T
    r = [[sum(a[i][j] * m[j][k] for j in range(3)) for k in range(3)] for i in range(3)]
    r = [[sum(r[i][j] * at[j][k] for j in range(3)) for k in range(3)] for i in range(3)]
    t = [sum(a[i][j] * m[j][3] for j in range(3)) * imp.scale for i in range(3)]
    o = imp.origin
    t = [t[i] + o[i] - sum(r[i][j] * o[j] for j in range(3)) for i in range(3)]
    return tuple((r[i][0], r[i][1], r[i][2], t[i]) for i in range(3))


# ---- actor models ----------------------------------------------------------------

# An actor model's full vertex holds 11-bit signed x / y / z fields; drawn,
# x and y are 2**scale world units each and z (doubled by the reader)
# 2**(scale + 1) (AnimFields.scale; measured against world geometry).
MODEL_FIELD = 1023


@dataclass
class Baked:
    """An actor model and the texture its textured faces' UVs address
    (texels of it; ``Level.add_model`` packs it and moves them)."""

    model: model_codec.Model
    texture: geom_textures.Image | None = None


UV_SLACK = 1e-4  # UVs this far outside 0..1 still count as on the texture


def bake_model(
    g: gltf.Gltf, node: int, anims: list[str | None], scale: float, fps: float = 15.0
) -> model_codec.Model:
    """``bake(...).model``."""
    return bake(g, node, anims, scale, fps).model


def bake(
    g: gltf.Gltf,
    node: int,
    anims: list[str | None],
    scale: float,
    fps: float = 15.0,
    hit_radius: int | None = None,
) -> Baked:
    """An actor model from a glTF mesh object: per entry of ``anims`` a model
    animation whose frames are the object's vertices posed through that glTF
    animation (sampled at ``fps``, at least 2 frames; None: the rest pose;
    entries naming one animation share it). Model axes: x forward (Blender
    +X), y left (+Y), z down; positions relative to the object's origin, in
    world units (``scale`` per metre). Faces of a material with a base-colour
    image are textured through their UVs (one image per model, up to
    256 x 256, quantized to 16 colours); ``hit_radius`` is the collision
    sphere (None: from the extent)."""
    n = g.nodes[node]
    expect(n.mesh is not None, f"model {n.name!r} is not a mesh")
    prims = g.meshes[n.mesh or 0][1]
    # the texture: the one base-colour image the materials use
    images = {g.materials[p.material].image for p in prims if p.material is not None} - {None}
    expect(len(images) <= 1, f"model {n.name!r}: one texture per model ({len(images)} used)")
    texture = None
    if images:
        (k,) = images
        img = g.images[k] if k is not None else None
        if img is None:
            raise FormatError(f"model {n.name!r}: only PNG textures")
        w, h, px = img
        texture = geom_textures.Image(w, h, [(p[0], p[1], p[2]) for p in px])
    # faces and colours: shared by every frame
    colors: dict[Rgb, int] = {}
    faces: list[mesh.Face] = []
    base = 0
    for prim in prims:
        mat = g.materials[prim.material] if prim.material is not None else None
        factor = mat.color if mat else (1.0, 1.0, 1.0, 1.0)
        textured = texture is not None and mat is not None and mat.image is not None
        expect(not textured or prim.uvs is not None, f"model {n.name!r}: textured without UVs")
        for a, b, c in prim.tris:
            ci = []
            for v in (a, b, c):
                col = _color(prim.colors[v] if prim.colors else None, factor)
                ci.append(colors.setdefault(col, len(colors)))
            # model z grows downward: the mirror flips the winding back
            face = mesh.Face((base + a, base + c, base + b), (ci[0], ci[2], ci[1]))
            if textured and texture is not None and prim.uvs is not None:
                uvs = [_texel(prim.uvs[v], texture, n.name) for v in (a, c, b)]
                face.flags |= mesh.FACE_TEXTURED
                face.texture = mesh.FaceTexture(0, 0, (*uvs, uvs[2]))
            faces.append(face)
        base += len(prim.positions)
    expect(base <= 0x1FF and len(colors) <= 0x1FF, f"model {n.name!r}: too many vertices/colours")

    def frame(pose: gltf.Pose) -> list[FVec]:
        world = g.world(pose)
        inv = gltf.invert(world[node])
        out: list[FVec] = []
        for prim in prims:
            for p in g.posed_positions(node, prim, pose, world):
                x, y, z = gltf.apply(inv, p)  # the object's own frame, glTF axes
                out.append((x * scale, -z * scale, -y * scale))
        return out

    frames: list[list[list[FVec]]] = []
    which: dict[str | None, int] = {}  # animation name -> its entry in ``frames``
    order: list[int] = []
    for name in anims:
        if name not in which:
            which[name] = len(frames)
            if name is None:
                frames.append([frame(g.pose())] * 2)
            else:
                anim = g.animation(name)
                count = max(2, round(anim.duration * fps))
                frames.append(
                    [frame(g.pose(anim, anim.duration * f / count)) for f in range(count)]
                )
        order.append(which[name])
    pts = [p for fs in frames for f in fs for p in f]
    xy = max((max(abs(p[0]), abs(p[1])) for p in pts), default=1.0)
    z = max((abs(p[2]) for p in pts), default=1.0)
    shift = 0
    while xy / (1 << shift) > MODEL_FIELD - 1 or z / (2 << shift) > MODEL_FIELD - 1:
        shift += 1
    expect(shift < 8, f"model {n.name!r} is too big")
    return Baked(_model(faces, list(colors), frames, order, shift, hit_radius), texture)


def _texel(uv: tuple[float, float], tex: geom_textures.Image, name: str) -> tuple[int, int]:
    """A glTF UV (0..1, v down) as a texel of ``tex``."""
    u, v = uv
    expect(
        -UV_SLACK <= u <= 1 + UV_SLACK and -UV_SLACK <= v <= 1 + UV_SLACK,
        f"model {name!r}: UV {uv} outside 0..1 (models cannot wrap or tile a texture)",
    )
    return (min(tex.w - 1, max(0, math.floor(u * tex.w))),
            min(tex.h - 1, max(0, math.floor(v * tex.h))))  # fmt: skip


def _model(
    faces: list[mesh.Face],
    colors: list[Rgb],
    frames: list[list[list[FVec]]],
    order: list[int],
    shift: int,
    hit_radius: int | None = None,
) -> model_codec.Model:
    """The model: ``frames`` per baked animation in world units (z down),
    model animation k playing baked animation ``order[k]``, drawn at
    AnimFields.scale ``shift``."""
    from indigo.geom.models import _full

    blocks: list = [model_codec.FaceList(faces), model_codec.ColorList([(*c, 0) for c in colors])]
    baked: list[tuple[model_codec.AnimFields, list[model_codec.ActorFrame]]] = []
    extent = max(abs(c) for fs in frames for f in fs for p in f for c in p)
    for fs in frames:
        refs = []
        for f in fs:
            verts = [
                _full(round(x / (1 << shift)), round(y / (1 << shift)), round(z / (2 << shift)))
                for x, y, z in f
            ]
            blocks.append(model_codec.ActorVerts(list(verts)))
            refs.append(model_codec.ActorFrame(len(blocks) - 1, shadow=16, collision=4))
        nv = len(fs[0])
        fields = model_codec.AnimFields(
            len(colors), scale=shift, short_shift=2,
            # the disc's: about the largest of x, y and doubled z, / 16
            radius=min(0xFF, max(1, math.ceil(extent / (1 << shift) / 16))),
            verts_near=nv, verts_far=nv, depth_scale=1, progress_per_tick=0x20,
        )  # fmt: skip
        baked.append((fields, refs))
    # one header per model animation, even when two play the same frames: the
    # game relocates each header in place, so a shared one would be relocated
    # twice (the vertex streams it points at may be shared)
    anims: list[int | None] = []
    for k in order:
        fields, refs = baked[k]
        blocks.append(model_codec.ActorAnim(fields, 0, 1, frames=list(refs)))
        anims.append(len(blocks) - 1)
    hit = hit_radius if hit_radius is not None else max(64, round(extent))
    shape = mesh.CollisionShape(mesh.SHAPE_SPHERE, hit, mesh.SHAPE_LAST)
    blocks.append(mesh.CollisionModel(hit, [shape]))
    collision: list[model_codec.CollisionRef | None] = [
        model_codec.CollisionRef(len(blocks) - 1)
    ] + [None] * 7
    return model_codec.Model(bytes(range(16)), collision, anims, 0, blocks)
