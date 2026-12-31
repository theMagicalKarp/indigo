"""glTF scenes as levels: a Blender export turned into ``builder.Level`` calls.

    imp = import_level(Path("level.gltf"))
    lvl = imp.level            # a builder.Level: add more, then .build()
    x, y, z = imp.points["Enemy"]

**Frames.** glTF is +Y up in metres; the game is +Z up in world units. A glTF
point (x, y, z) lands at ``origin + scale * (x, -z, y)``: Blender's own X, Y
and Z (the exporter's +Y-up conversion undone), ``scale`` world units per
metre (``SCALE``, 1024: the player is about 0.7 m across) and ``origin`` keeping
everything at positive coordinates and the scene's floor at least 7 m above the
host's death plane (``conventions.origin_z``). The scene's custom properties override
both (``indigo_scale``, ``indigo_origin`` [x, y, z] world units; a flight
level's origin defaults to its flight bounds' centre), and pick the
host level (``indigo_level``; a flight level's clock ``indigo_flight_time``),
the sky (``indigo_sky`` [r, g, b] 0..255; ``indigo_sky_dome`` true for a
dome of sky chunks; a level another one leads to needs that or ``sky``
meshes) and PNGs
replacing the engine's flame, shadow, sprite and particle textures in this
level (``indigo_tex_flame`` / ``_shadow`` / ``_sprite`` / ``_particle``, paths
relative to the scene).

**Meshes** become world geometry: every triangle drawn and solid (what is
drawn is what the player stands on). Triangles wider or taller than the collision
format allows are split there (drawn split only past a world chunk's extent).
A triangle's corners take the primitive's vertex colours (COLOR_0) times its
material's base colour; its texture is the material's base-colour image.
With UVs (TEXCOORD_0) the image is mapped through them, wrapping (repeat)
outside 0..1: each triangle's texture is baked for the renderer
(``geom.uvbake``; matching triangles share one, and a record's two halves
are drawn as one quad).
Without UVs the image, resampled to 32 x 32 and quantized to 16 colours
(``geom.textures.from_rgba``), covers each face whole.
Untextured materials draw their colours over plain white. A double-sided
material draws both faces.

**Conventions** (an object's or material's custom properties; names as a
fallback, case-insensitive, Blender's ``.001`` suffixes ignored; every key,
default and fallback is declared in ``conventions``):

    object  indigo = "spawn"     an empty: the player starts standing here (in a
                                flight level, flying), facing its +X axis
                                (name "spawn...")
            indigo = "gem"       an empty: a gem on the floor here; ``value``
                                1/2/5/10/25 (name "gem...")
            indigo = "actor"     an empty: an actor of ``type`` facing its +X,
                                record fields by name (ACTOR_FIELDS) over the
                                type's (actor_kinds), ``state`` (hex bytes) or
                                ``path`` (named objects; routes with ``;``
                                between them) or ``key`` (a locked
                                chest's key), ``model`` (a model mesh in the
                                scene or an asset; else the type's) with ``anims``
            indigo = "point"     an empty: just a named place (``points``)
            indigo = "model"     a mesh used as an actor model (``model``),
                                not world geometry
            indigo = "collision" collision only, not drawn (name "...-col")
            indigo = "render"    drawn, not solid (name "...-nocol")
            indigo = "portal"    a mesh: a portal's opening to level ``level``
                                (``sky`` its colour), drawn and solid both sides
            indigo = "area"      an empty: the scene ``scene`` of ``assets/levels``
                                included here (``areas``)
            indigo = "sky"       a mesh: drawn as the sky (below), not world geometry
    material indigo_ground = "hazard", "booster" or a trigger type (int),
                                with ``indigo_trigger_data`` (list of ints): its
                                triangles' ground code (name "hazard...",
                                "booster...")
            indigo_collide / indigo_render = false: as the object roles

Other empties are ``points`` too (by name, world units).

**Sky.** ``sky`` meshes are the level's modelled sky (``geom.sky``), drawn
round the camera wherever it goes, behind everything: only each vertex's
direction from the scene's origin counts, coloured by its vertex colour
times its material's base colour (untextured, opaque). The farthest mesh is
drawn first and nearer ones over it (clouds in front of a dome); with
``indigo_sky_dome`` the generated dome is drawn under them all.

**Vis zones.** A mesh object's ``indigo_zone`` puts its faces and collision in
that zone, ``indigo_sees`` lists the zones drawn while the camera is over it
(default: its own). A scene without either is one zone seeing everything.

**Animations.** A mesh object an animation moves (its own or an ancestor's
transform) becomes a mover (``Level.moving``): its world chunks and collision
are keyframed, looping over the animation's length. Keys are sampled at the
animation's keyframe times, at most ``MAX_KEY_GAP`` seconds apart (vertex
keys blend linearly, so rotations need close keys). An animation an actor
``drives`` (a flame trigger, flame switch, sequenced prop or singing path
walker: ``actor_kinds.Drive``) does not loop: it stands at its first key
until the actor starts it, then plays to its last and halts (a flame
switch's or singing path walker's plays back on the next start). ``model()`` bakes an
animated mesh (node transforms, skinning, morph targets) into an actor
model's vertex frames.
"""

from __future__ import annotations

import itertools
import math
import struct
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple

from indigo import actor_kinds, archive, assets, conventions, dragon, game, gltf, mesh, rescue
from indigo import model as model_codec
from indigo.areas import Area, area_of, expand
from indigo.binio import FormatError, expect
from indigo.builder import (
    GEM_TYPES,
    LEVEL_IDS,
    LEVEL_TEXTURES,
    NO_GROUP,
    PLAYER_RADIUS,
    Affine,
    Level,
    Rescue,
)
from indigo.conventions import ORIGIN, SCALE
from indigo.geom import chunks as geom_chunks
from indigo.geom import collision as geom_collision
from indigo.geom import sky as geom_sky
from indigo.geom import textures as geom_textures
from indigo.geom import uvbake

Vec3 = tuple[int, int, int]
Rgb = tuple[int, int, int]
FVec = tuple[float, float, float]

MAX_KEY_GAP = 0.25  # seconds between a mover's keyframes, at most
TICKS_PER_SECOND = 60  # world-animation ticks (VSyncs)
NEUTRAL = 128  # a vertex colour that leaves the texture as it is
FACE_DOUBLE_SIDED = 0x4  # detail face flag
WHITE = geom_textures.Image(geom_textures.TEX, geom_textures.TEX, [(255, 255, 255)] * 32 * 32)


def node_role(node: gltf.Node) -> str | None:
    """The object's ``indigo`` property, or the role its name implies."""
    role = conventions.ROLE.get(node.extras)
    if role is not None:
        expect(role in conventions.ROLE_VALUES, f"node {node.name!r}: unknown indigo role {role!r}")
        return str(role)
    return conventions.role_by_name(node.name, node.mesh is not None)


def srgb(c: float) -> float:
    """A linear colour component (glTF factors and vertex colours) as sRGB."""
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


# Big triangles are cut on world planes every SPLIT_GRID units (x, y and z),
# not at their own midpoints: two triangles sharing an edge then cut it at the
# same points, so no vertex lands mid-edge of a neighbour (a T-junction, drawn
# as a crack). Within one cell a piece fits the collision spans with margin
# for the 16-unit snap.
SPLIT_GRID = 2048
assert SPLIT_GRID % geom_collision.UNIT == 0
assert SPLIT_GRID <= geom_collision.MAX_XY_SPAN - geom_collision.UNIT
assert SPLIT_GRID <= geom_collision.MAX_Z_SPAN - geom_collision.UNIT

UV = tuple[float, float]


def split_tri(tri: tuple[Vec3, Vec3, Vec3]) -> list[tuple[Vec3, Vec3, Vec3]]:
    """``tri`` cut on the ``SPLIT_GRID`` planes it crosses, so every piece fits
    the collision triangle limits (x/y within MAX_XY_SPAN, z within MAX_Z_SPAN,
    with margin for the 16-unit snap)."""
    zero = (0.0, 0.0)
    return [piece for piece, _ in split_uv_tri(tri, (zero, zero, zero))]


def split_uv_tri(
    tri: tuple[Vec3, Vec3, Vec3], uvs: uvbake.TriUV
) -> list[tuple[tuple[Vec3, Vec3, Vec3], uvbake.TriUV]]:
    """``split_tri``, each piece with its corners' UVs (``uvs`` are ``tri``'s)."""
    # the planes strictly inside the triangle's extent, per axis
    planes = [
        range(
            (min(p[axis] for p in tri) // SPLIT_GRID + 1) * SPLIT_GRID,
            -(-max(p[axis] for p in tri) // SPLIT_GRID) * SPLIT_GRID,
            SPLIT_GRID,
        )
        for axis in range(3)
    ]
    if not any(planes):
        return [(tri, uvs)]
    polys: list[list[tuple[Vec3, UV]]] = [list(zip(tri, uvs, strict=True))]
    for axis in range(3):
        for plane in planes[axis]:
            polys = [half for poly in polys for half in _cut(poly, axis, plane)]
    return [piece for poly in polys for piece in _triangulate(poly)]


def _cut(poly: list[tuple[Vec3, UV]], axis: int, plane: int) -> list[list[tuple[Vec3, UV]]]:
    """A convex polygon's parts on either side of ``axis == plane`` (Sutherland-
    Hodgman); parts with fewer than 3 corners are dropped."""
    below: list[tuple[Vec3, UV]] = []
    above: list[tuple[Vec3, UV]] = []
    for k, cur in enumerate(poly):
        nxt = poly[(k + 1) % len(poly)]
        c, n = cur[0][axis], nxt[0][axis]
        if c <= plane:
            below.append(cur)
        if c >= plane:
            above.append(cur)
        if (c < plane < n) or (n < plane < c):
            hit = _crossing(cur, nxt, axis, plane)
            below.append(hit)
            above.append(hit)
    return [p for p in (below, above) if len(p) >= 3]


def _crossing(a: tuple[Vec3, UV], b: tuple[Vec3, UV], axis: int, plane: int) -> tuple[Vec3, UV]:
    """Where edge ``a``-``b`` meets the plane, worked out from its lower end
    first so both triangles sharing the edge land on the very same point."""
    a, b = min(a, b), max(a, b)
    t = (plane - a[0][axis]) / (b[0][axis] - a[0][axis])
    pos = [round(a[0][k] + t * (b[0][k] - a[0][k])) for k in range(3)]
    pos[axis] = plane
    uv = (a[1][0] + t * (b[1][0] - a[1][0]), a[1][1] + t * (b[1][1] - a[1][1]))
    return (pos[0], pos[1], pos[2]), uv


def _triangulate(
    poly: list[tuple[Vec3, UV]],
) -> list[tuple[tuple[Vec3, Vec3, Vec3], uvbake.TriUV]]:
    """A convex polygon as a fan of triangles, winding kept. The fan's apex is
    a corner none of whose triangles is flat: a flat one would be dropped and
    leave a corner mid-edge (a crack); without such a corner, every triangle
    meets one centre vertex instead."""

    def area(a: Vec3, b: Vec3, c: Vec3) -> float:
        u = [b[k] - a[k] for k in range(3)]
        v = [c[k] - a[k] for k in range(3)]
        return math.dist((0, 0, 0), geom_collision._cross(u, v))

    def tri(*corners: tuple[Vec3, UV]) -> tuple[tuple[Vec3, Vec3, Vec3], uvbake.TriUV]:
        (p0, t0), (p1, t1), (p2, t2) = corners
        return (p0, p1, p2), (t0, t1, t2)

    n = len(poly)
    for s in range(n):
        fan = [(poly[s], poly[(s + k) % n], poly[(s + k + 1) % n]) for k in range(1, n - 1)]
        if all(area(a[0], b[0], c[0]) > 0 for a, b, c in fan):
            return [tri(*f) for f in fan]
    x, y, z = (round(sum(p[0][k] for p in poly) / n) for k in range(3))
    mid = ((x, y, z), (sum(p[1][0] for p in poly) / n, sum(p[1][1] for p in poly) / n))
    fan = [(poly[k], poly[(k + 1) % n], mid) for k in range(n)]
    return [tri(*f) for f in fan if area(f[0][0], f[1][0], f[2][0]) > 0]


@dataclass
class Imported:
    level: Level
    gltf: gltf.Gltf
    points: dict[str, Vec3] = field(default_factory=dict)  # every node's origin (world units)
    bounds: dict[str, tuple[Vec3, Vec3]] = field(default_factory=dict)  # mesh nodes, rest pose
    scale: float = SCALE
    origin: Vec3 = ORIGIN
    sources: dict[int, int] = field(default_factory=dict)  # glTF image -> level UV source
    actors: dict[str, int] = field(default_factory=dict)  # actor empties' actor-list indices
    spawns: dict[int, str] = field(default_factory=dict)  # the grounds' spawned type -> model
    drive_tags: dict[str, int] = field(default_factory=dict)  # actors' driven animations' ids
    loose_ids: dict[int, int] = field(default_factory=dict)  # undriven animations', renumbered
    cue_bits: dict[str, int] = field(default_factory=dict)  # pressure switches' bits
    # each leader's crew, in scene order: an index, trigger box and position each
    crews: dict[str, list[tuple[int, bytes, Vec3]]] = field(default_factory=dict)
    # type (and group, for ``Kind.shared_by_group``) -> its shared word's heap offset
    shared: dict[object, int] = field(default_factory=dict)
    slots: dict[str, int] = field(default_factory=dict)  # formation escorts' ring slots
    groups: dict[str, int] = field(default_factory=dict)  # their activation groups
    gates: dict[str, int] = field(default_factory=dict)  # gated whirlwinds' owners (lead escorts)
    areas: dict[str, Area] = field(default_factory=dict)  # the scenes it includes
    spawn_points: dict[str, archive.Spawn] = field(default_factory=dict)  # each area's
    moved: Vec3 = (0, 0, 0)  # an area's (``area``): how far from where its own scene stands

    def ref(self, name: str) -> Vec3:
        """A named node's origin (world units)."""
        expect(name in self.points, f"no object named {name!r}")
        return self.points[name]

    def area(self, name: str) -> Imported:
        """The area ``name`` as its own scene's import would have it: its objects by
        their names there, and world positions given as numbers moved with it."""
        head = f"{name}/"

        def own[T](of: dict[str, T]) -> dict[str, T]:
            return {k.removeprefix(head): v for k, v in of.items() if k.startswith(head)}

        here = self.points[self.gltf.nodes[self.areas[name].node].name]
        alone = import_level(assets.level_dir(name) / "level.gltf").origin
        return replace(
            self,
            points=own(self.points),
            bounds=own(self.bounds),
            actors=own(self.actors),
            moved=(here[0] - alone[0], here[1] - alone[1], here[2] - alone[2]),
        )

    def coord(self, ref: str | float, axis: int) -> int:
        """A named reference on one world axis (0 x, 1 y, 2 z): ``<node>.min``
        / ``.max`` (also ``.bottom`` / ``.top``) are its bounds, a bare
        ``<node>`` its origin; a number is taken as is."""
        if not isinstance(ref, str):
            return round(ref) + self.moved[axis]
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


def import_gltf(
    g: gltf.Gltf, level_id: int | None = None, base: Path = Path("."), stage: bool = False
) -> Imported:
    """The level a scene describes; a ``stage`` (``ending``) has no player."""
    if not has_indigo_properties(g):
        raise NoCustomProperties(
            "the scene has no indigo custom properties: export with "
            "Include -> Custom Properties checked"
        )
    ex = g.extras
    lvl = Level()
    lvl.level_id = int(level_id if level_id is not None else conventions.LEVEL.get(ex))
    g, included = expand(g, lvl.level_id)
    r, g_, b = (int(v) for v in conventions.SKY.get(ex))
    lvl.sky_color = (r, g_, b)
    lvl.sky_dome = bool(conventions.SKY_DOME.get(ex))
    expect(
        conventions.TEX_PLAYER not in ex,
        f"{conventions.TEX_PLAYER}: the player's skin is shared by every level "
        "(assets/textures/engine/player.png), not per level",
    )
    for name in LEVEL_TEXTURES:
        prop = conventions.TEXTURES[name]
        if prop.key in ex:
            png_path = base / str(prop.get(ex))
            expect(png_path.is_file(), f"{prop.key}: no file {png_path}")
            lvl.engine_textures[name] = png_path
    if conventions.FLIGHT_TIME.key in ex:
        lvl.flight_time = int(conventions.FLIGHT_TIME.get(ex))
    flight = lvl.level_id in game.FLIGHT_LEVELS
    expect(flight or conventions.FLIGHT_TIME.key not in ex,
           f"{conventions.FLIGHT_TIME.key}: level {lvl.level_id} is no flight level "
           f"({sorted(game.FLIGHT_LEVELS)})")  # fmt: skip
    origin = tuple(int(v) for v in conventions.ORIGIN_PROP.get(ex))
    if conventions.ORIGIN_PROP.key not in ex:
        origin = (*conventions.origin_xy(lvl.level_id), conventions.origin_z(lvl.level_id))
    imp = Imported(lvl, g, scale=float(conventions.SCALE_PROP.get(ex)), areas=included)
    imp.origin = (origin[0], origin[1], origin[2])
    world = g.world()
    if _balloon_port(g, lvl.level_id):
        expect(conventions.ORIGIN_PROP.key not in ex,
               f"{conventions.ORIGIN_PROP.key}: a hub with a balloon is placed by its spawn, "
               "where a balloon flight sets the player down")  # fmt: skip
        imp.origin = _landing_origin(imp, g, world)
    textures: dict[int | None, int] = {}
    triggers: dict[tuple[int, ...], int] = {}
    movers = _movers(g)
    driven = _driven(imp, movers)
    spawned = False
    actors: list[int] = []
    gems: dict[str, tuple[int, int]] = {}  # gem name -> its actor-list index, type
    skies: list[int] = []
    # without zones the level is one zone seeing itself (``Level.split_chunks``)
    zoned = any(
        conventions.ZONE.key in g.nodes[k].extras or conventions.SEES.key in g.nodes[k].extras
        for k in g.scene_nodes()
    )
    for k in g.scene_nodes():
        node = g.nodes[k]
        role = node_role(node)
        pos = imp.to_world(gltf.apply(world[k], (0.0, 0.0, 0.0)))
        ipos = (round(pos[0]), round(pos[1]), round(pos[2]))
        imp.points[node.name] = ipos
        if node.mesh is not None:
            imp.bounds[node.name] = _bounds(imp, k, world)
        if role in ("spawn", "gem", "actor", "point", "area"):
            if node.mesh is not None and role == "point":
                continue
            if role == "spawn":
                expect(not spawned, "two spawn points")
                lvl.spawn = lvl.spawn_at(*ipos, _yaw(imp, world[k]))
                spawned = True
            elif role == "gem":
                value = int(conventions.GEM_VALUE.get(node.extras))
                gems[node.name] = (lvl.gem(ipos[0], ipos[1], ipos[2], value), GEM_TYPES[value])
            elif role == "actor":
                actors.append(k)
            continue
        if node.mesh is None or role == "model":
            expect(role != "portal", f"portal {node.name!r} is not a mesh: model its opening")
            expect(
                role != "sky", f"sky {node.name!r} is not a mesh: model the sky round the origin"
            )
            continue
        if role == "sky":
            expect(k not in movers, f"sky {node.name!r}: a sky cannot move")
            skies.append(k)
            continue
        if zoned:
            zone = int(conventions.ZONE.get(node.extras))
            sees = [int(z) for z in conventions.SEES.get(node.extras) or [zone]]
            lvl.vis_zone(zone, sorted(set(lvl.zone_sees.get(zone, [])) | set(sees)))
        if role == "portal":
            expect(k not in movers, f"portal {node.name!r}: a portal cannot move")
            code = _portal(imp, k, world)
            _add_mesh(imp, k, world, role, textures, triggers, code, both_sides=True)
        elif k in movers or {conventions.GLOW.key, conventions.GLOW_WITH.key} & set(node.extras):
            with _moving(imp, k, movers, driven, world):
                _add_mesh(imp, k, world, role, textures, triggers, moving=True)
        else:
            _add_mesh(imp, k, world, role, textures, triggers)
    _add_skies(imp, skies, world)
    if stage:
        lvl.spawn_on(*imp.origin)  # unused
        spawned = True
    for area in included.values():
        at = imp.points[g.nodes[area.spawn].name]
        imp.spawn_points[area.name] = lvl.spawn_at(*at, _yaw(imp, world[area.spawn]))
    expect(spawned, "no spawn point: add an empty named 'spawn' (or indigo = \"spawn\")")
    first = len(lvl.actors)
    imp.actors = {g.nodes[k].name: first + i for i, k in enumerate(actors)}
    types = {g.nodes[k].name: g.nodes[k].extras.get(conventions.TYPE.key) for k in actors}
    # gems are actors too, which an actor may name (a catapult's)
    imp.actors |= {name: index for name, (index, _) in gems.items()}
    types |= {name: type_ for name, (_, type_) in gems.items()}
    imp.cue_bits = _cue_bits(imp, actors, types)
    imp.crews = _crews(imp, actors, types)
    imp.slots, imp.gates = _formations(imp, actors, types)
    imp.groups = _formation_groups(imp, actors)
    models: dict[int, tuple] = {}
    kinds = [_actor(imp, g.nodes[k], world[k], models, types) for k in actors]
    # after every scene actor, so one naming its own model wins whatever the order
    for kind in kinds:
        if kind is not None:
            _spawned_models(imp, kind.spawns, models)
    _spawned_models(imp, imp.spawns, models)  # the grounds'
    return imp


def _balloon_port(g: gltf.Gltf, level_id: int) -> bool:
    """Whether the scene is a hub placing a balloon: a balloon flight from
    another hub may come down in it."""
    return level_id in game.BALLOON_LANDING and any(
        node_role(g.nodes[k]) == "actor"
        and g.nodes[k].extras.get(conventions.TYPE.key) == actor_kinds.BALLOON
        for k in g.scene_nodes()
    )


def _landing_origin(imp: Imported, g: gltf.Gltf, world: dict[int, gltf.Mat]) -> Vec3:
    """Where a balloon port's origin lands: so its spawn stands where a balloon
    flight to the hub sets the player down (``game.BALLOON_LANDING``), as far
    below the arriving balloon as the originals' hubs start the player. To the
    nearest step of the collision's grid, so a scene's floors meet as they do at
    the default origin."""
    spawns = [k for k in g.scene_nodes() if node_role(g.nodes[k]) == "spawn"]
    expect(len(spawns) == 1, "a hub with a balloon needs one spawn point (where it lands)")
    x, y, z = imp.to_world(gltf.apply(world[spawns[0]], (0.0, 0.0, 0.0)))
    lx, ly = game.BALLOON_LANDING[imp.level.level_id]
    floor = game.BALLOON_ARRIVAL[imp.level.level_id][2] - game.BALLOON_DESCENT - PLAYER_RADIUS
    ox, oy, oz = imp.origin
    unit = geom_collision.UNIT
    ax, ay, az = (round(v / unit) * unit for v in (ox + lx - x, oy + ly - y, oz + floor - z))
    return ax, ay, az


def _kind_of(node: gltf.Node) -> actor_kinds.Kind | None:
    """An actor empty's kind (None: not an actor, or a type without one)."""
    t = node.extras.get(conventions.TYPE.key)
    if node_role(node) != "actor" or not isinstance(t, (int, float)):
        return None
    return actor_kinds.KINDS.get(int(t))


class Driven(NamedTuple):
    """How the actors driving an animation have it: its id, whether it plays
    back too, whether it holds at its last key until branched, the step its last
    key's halt must be (``Drive.far_step``), whether it halts midway."""

    tag: int
    back: bool = False
    hold: bool = False
    far: int | None = None
    midway: bool = False


def _drive_of(kind: actor_kinds.Kind | None, node: gltf.Node) -> actor_kinds.Drive | None:
    """The ``Drive`` an actor's kind has it have, by its ``role`` if that says."""
    if kind is None:
        return None
    role = node.extras.get(conventions.ROLE_GUN.key)
    if kind.role_drives and role:
        return kind.role_drives.get(int(role), kind.drive)
    drive = kind.drive
    if drive is not None and drive.unless is not None:
        prop, value = drive.unless
        if node.extras.get(prop) == value:
            expect(drive.prop not in node.extras,
                   f"actor {node.name!r}: with {prop} {value} it drives nothing: no "
                   f"{drive.prop}")  # fmt: skip
            return None
    return drive


def _moving(
    imp: Imported,
    k: int,
    movers: dict[int, tuple[gltf.Animation, int]],
    driven: dict[int, Driven],
    world: dict[int, gltf.Mat],
) -> AbstractContextManager[None]:
    """``Level.moving`` for mesh node ``k``: moved by its animation, glowing by
    it (``indigo_glow``), or only glowing by another object's
    (``indigo_glow_with``)."""
    g = imp.gltf
    node = g.nodes[k]
    glow = _glow(node)
    source, still = k, False
    if conventions.GLOW_WITH.key in node.extras:
        what = f"object {node.name!r}: {conventions.GLOW_WITH.key}"
        name = str(node.extras[conventions.GLOW_WITH.key])
        expect(glow is not None, f"{what}: needs an {conventions.GLOW.key} colour")
        expect(name in {n.name for n in g.nodes}, f"{what}: no object {name!r}")
        expect(k not in movers or name == node.name,
               f"{what}: an animation moves it: name itself, to glow by that and stay put, "
               "or leave this out to do both")  # fmt: skip
        source, still = g.node(name), True
        expect(source in movers, f"{what}: no animation moves {name!r}")
    expect(source in movers,
           f"object {node.name!r}: {conventions.GLOW.key}: it does not move: name the moving "
           f"object it glows with ({conventions.GLOW_WITH.key} = ...)")  # fmt: skip
    anim, ancestor = movers[source]
    keys, segments = _bake_mover(g, imp, anim, ancestor)
    n = g.animations.index(anim)
    tag, halts, holds = 1 + n, frozenset[int](), frozenset[int]()
    counts: tuple[int, ...] = ()
    if n in imp.loose_ids:
        tag = imp.loose_ids[n]
    if n in driven:
        tag, back, hold, far, midway = driven[n]
        # a war drum branches it back only during the fade after its beat
        rise = sum(t for _, _, t in segments[:-1])
        expect(not hold or rise < actor_kinds.DRUM_BEAT_TICKS,
               f"animation {anim.name!r}: {rise} ticks to its last key; a war drum "
               f"holds it there only {actor_kinds.DRUM_BEAT_TICKS} ticks "
               f"({actor_kinds.DRUM_BEAT_TICKS / TICKS_PER_SECOND:.2f} s)")  # fmt: skip
        expect(far is None or not midway,
               f"animation {anim.name!r}: cannot be both far-paced and midway-staged")  # fmt: skip
        if far is not None:
            counts = _paced(anim.name, segments[:-1], far)
        if midway:
            segments, halts, counts = _staged(anim.name, segments[:-1])
        else:
            segments, halts, holds = _switched(segments, back, hold)
    lo, hi = _bounds(imp, source, world)
    shape = tuple((x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2]))
    return imp.level.moving(keys, segments, tag, halts, holds, counts, glow, shape, still=still)


def _glow(node: gltf.Node) -> Rgb | None:
    """A mesh's ``indigo_glow`` colour."""
    value = node.extras.get(conventions.GLOW.key)
    if value is None:
        return None
    ok = (
        isinstance(value, list)
        and len(value) == 3
        and all(
            isinstance(c, (int, float)) and not isinstance(c, bool) and 0 <= c <= 0xFF
            for c in value
        )
    )
    expect(ok, f"object {node.name!r}: {conventions.GLOW.key} {value}: [r, g, b], each 0..255")
    r, g, b = (int(c) for c in value)
    return r, g, b


def _driven(imp: Imported, movers: dict[int, tuple[gltf.Animation, int]]) -> dict[int, Driven]:
    """The animations actors drive (``actor_kinds.Drive``): animation index ->
    ``Driven``; each driving actor's id in ``imp.drive_tags``. An undriven
    animation's id is 1 + its index; an id an actor's property chooses (a war
    drum's ``slot``) must be no other animation's."""
    g = imp.gltf
    out: dict[int, Driven] = {}
    watchers: dict[str, int] = {}  # actors waiting for an animation -> it
    chosen: dict[int, tuple[str, int]] = {}  # ids actors' properties chose -> actor, animation
    fixed: dict[int, tuple[str, int]] = {}  # animations whose ids are given -> an actor, the id
    coded: set[int] = set()  # the ids, but 0, that types' code names
    given: dict[str, int] = {}  # actors that take their animation's id, whatever it is -> it
    for k in g.scene_nodes():
        node = g.nodes[k]
        kind = _kind_of(node)
        drive = _drive_of(kind, node)
        if kind is None or drive is None or conventions.STATE.key in node.extras:
            continue
        if drive.optional and drive.prop not in node.extras:
            continue
        what = f"actor {node.name!r}"
        if drive.tags:
            for tag, n in _tagged(imp, node, drive, movers):
                chosen[tag] = (str(node.name), n)
                fixed[n] = (str(node.name), tag)
                if tag:
                    coded.add(tag)
                was = out.get(n, Driven(tag, back=drive.back))
                expect(was.tag == tag,
                       f"{what}: {drive.prop}: an animation cannot have two ids")  # fmt: skip
                out[n] = was
                imp.drive_tags.setdefault(str(node.name), tag)
            continue
        expect(drive.prop in node.extras, f"{what}: {drive.doc}: name an animated object "
               f"({drive.prop} = ...)")  # fmt: skip
        target = str(node.extras[drive.prop])
        expect(target in {n.name for n in g.nodes}, f"{what}: {drive.prop}: no object {target!r}")
        k_target = g.node(target)
        expect(k_target in movers, f"{what}: {drive.prop}: no animation moves {target!r}")
        n = g.animations.index(movers[k_target][0])
        if drive.param is not None:
            tag = int(node.extras.get(drive.param, _param_default(kind, drive.param)))
            chosen[tag] = (node.name, n)
        elif drive.zero is not None and node.extras.get(drive.zero):
            expect(imp.level.level_id in drive.zero_hosts,
                   f"{what}: {drive.zero}: only in levels {sorted(drive.zero_hosts)}, "
                   f"not {imp.level.level_id}")  # fmt: skip
            tag = 0
            chosen[tag] = (node.name, n)
        else:
            tag = drive.tag if drive.offset is None else 1 + n
            if drive.offset is None and tag:
                coded.add(tag)
                chosen.setdefault(tag, (node.name, n))
        if drive.watch:
            watchers[node.name] = n
            continue
        if drive.offset is None or drive.param is not None or tag != 1 + n:
            fixed[n] = (node.name, tag)
        else:
            given[node.name] = n
        was = out.get(n, Driven(tag))
        expect(was.tag == tag,
               f"{what}: {drive.prop} {target!r}: its animation is driven by kinds "
               "that need different ids")  # fmt: skip
        far = drive.far_step if drive.far_step is not None else was.far
        out[n] = Driven(tag, was.back or drive.back, was.hold or drive.hold, far,
                        was.midway or drive.midway)  # fmt: skip
        imp.drive_tags[node.name] = tag
    anims = sorted({g.animations.index(a) for a, _ in movers.values()})
    ids = {n: out[n].tag if n in out else 1 + n for n in anims}
    taken = any(n not in fixed and (tag in coded or tag > MAX_ANIM_ID) for n, tag in ids.items())
    if imp.areas or taken:
        ids = _free_ids(imp, ids, fixed)
        out = {n: d._replace(tag=ids[n]) for n, d in out.items()}
        imp.loose_ids = {n: tag for n, tag in ids.items() if n not in out}
        imp.drive_tags |= {name: ids[n] for name, n in given.items()}
    imp.drive_tags |= {name: ids[n] for name, n in watchers.items()}
    for tag, (name, mine) in chosen.items():
        clash = [g.animations[n].name for n in anims if n != mine and ids[n] == tag]
        free = sorted(set(range(actor_kinds.DRUM_SLOTS)) - set(ids.values()))
        if clash:
            raise FormatError(
                f"actor {name!r}: id {tag} is animation {clash[0]!r}'s too "
                f"(an undriven animation's id is 1 + its index); free: {free}"
            )
    return out


MAX_ANIM_ID = 0xFF  # AnimHead.tag is a byte


def _free_ids(
    imp: Imported, ids: dict[int, int], fixed: dict[int, tuple[str, int]]
) -> dict[int, int]:
    """The animations' ids: one whose actor's code or property names it (``fixed``)
    keeps it, which no other area may want too, and any other in its way, or past
    MAX_ANIM_ID, takes a free one."""
    owners: dict[int, str] = {}
    for name, tag in fixed.values():
        was = owners.setdefault(tag, name)
        expect(area_of(was, imp.areas) == area_of(name, imp.areas),
               f"actors {was!r} and {name!r} both drive an animation of id {tag}: a level "
               "holds one of their areas")  # fmt: skip
    out = {
        n: tag for n, tag in ids.items() if n in fixed or (tag not in owners and tag <= MAX_ANIM_ID)
    }
    free = (k for k in range(1, MAX_ANIM_ID + 1) if k not in owners and k not in set(ids.values()))
    for n in sorted(set(ids) - set(out)):
        tag = next(free, None)
        if tag is None:
            raise FormatError(f"{len(ids)} animations move world meshes; at most {MAX_ANIM_ID}")
        out[n] = tag
    return out


def _tagged(
    imp: Imported,
    node: gltf.Node,
    drive: actor_kinds.Drive,
    movers: dict[int, tuple[gltf.Animation, int]],
) -> list[tuple[int, int]]:
    """The animations of the objects a ``Drive.tags`` property names: (id, index)."""
    g = imp.gltf
    names = [n.strip() for n in str(node.extras.get(drive.prop, "")).split(";") if n.strip()]
    what = f"actor {node.name!r}: {drive.prop}"
    expect(len(names) <= len(drive.tags), f"{what}: names {len(names)} objects, not up to "
           f"{len(drive.tags)}")  # fmt: skip
    out = []
    for tag, name in zip(drive.tags, names, strict=False):
        expect(name in {n.name for n in g.nodes}, f"{what}: no object {name!r}")
        k = g.node(name)
        expect(k in movers, f"{what}: no animation moves {name!r}")
        out.append((tag, g.animations.index(movers[k][0])))
    return out


def _param_default(kind: actor_kinds.Kind, prop: str) -> int:
    """The default of ``kind``'s param ``prop``: its state word."""
    param = next(p for p in kind.params if p.prop == prop)
    return struct.unpack_from("<i", kind.state, param.offset)[0]


def _switched(
    segments: list[tuple[int, int, int]], back: bool, hold: bool = False
) -> tuple[list[tuple[int, int, int]], frozenset[int], frozenset[int]]:
    """A mover's looping segments (``_bake_mover``) as a driven animation's:
    halted at its first key, then through to its last and halted there (and,
    with ``back``, back to its first); with ``hold``, held at its last until
    branched on, then back to its first and halted (segments, halts, holds)."""
    forward = segments[:-1]  # the loop's last segment holds, then jumps back
    last = forward[-1][1] if forward else 0
    out = [(0, 0, 1), *forward, (last, last, 1)]
    reverse = [(b, a, t) for a, b, t in reversed(forward)]
    if hold:
        return out + reverse, frozenset({0}), frozenset({len(forward) + 1})
    if back:
        out += reverse
    return out, frozenset({0, len(forward) + 1}), frozenset()


def _staged(
    name: str, forward: list[tuple[int, int, int]]
) -> tuple[list[tuple[int, int, int]], frozenset[int], tuple[int, ...]]:
    """A driven animation's segments halting half way too, at its middle key
    (``Drive.midway``), and how many steps each takes (segments, halts, counts)."""
    steps = actor_kinds.PAIR_STEPS
    expect(len(forward) >= 2, f"animation {name!r}: two singers share it: it needs a key half way")
    half = len(forward) // 2
    near, away = forward[:half], forward[half:]
    mid, last = near[-1][1], away[-1][1]
    counts = [_shared_steps(name, part, steps) for part in (near, away)]
    back = [(b, a, t) for a, b, t in reversed(forward)]
    segments = [(0, 0, 1), *near, (mid, mid, 1), *away, (last, last, 1), *back]
    out = (1, *counts[0], 1, *counts[1], 1, *reversed(counts[1]), *reversed(counts[0]))
    return segments, frozenset({0, half + 1, len(forward) + 2}), out


def _paced(name: str, forward: list[tuple[int, int, int]], far: int) -> tuple[int, ...]:
    """How many steps each of a driven animation's segments takes (``_switched``,
    playing back too) for its halt at its last key to be step ``far``."""
    counts = _shared_steps(name, forward, far - 1)
    return (1, *counts, 1, *reversed(counts))


def _shared_steps(name: str, forward: list[tuple[int, int, int]], want: int) -> list[int]:
    """How many of ``want`` steps each of these segments takes, by its ticks."""
    total = sum(t for _, _, t in forward)
    expect(len(forward) <= want <= total,
           f"animation {name!r}: its actor wants it there in {want} steps: it takes "
           f"2..{want + 1} keys over {want} ticks or more, not {len(forward) + 1} "
           f"over {total}")  # fmt: skip
    counts = [max(1, want * t // total) for _, _, t in forward]
    while sum(counts) != want:
        up = sum(counts) < want
        # the segment whose steps are the longest gains one, or the shortest loses one
        by = [t / c for (_, _, t), c in zip(forward, counts, strict=True)]
        k = by.index(max(by)) if up else min(
            (k for k, c in enumerate(counts) if c > 1), key=lambda k: by[k])  # fmt: skip
        counts[k] += 1 if up else -1
    return counts


def _cue_bits(imp: Imported, actors: list[int], types: dict[str, object]) -> dict[str, int]:
    """Each pressure switch's bit in the cue of the sequenced prop it names:
    the switches of one prop take bits 0.. in scene order, and it needs
    ``actor_kinds.PRESSURE_SWITCHES`` of them."""
    g = imp.gltf
    groups: dict[int, list[str]] = {}
    for k in actors:
        node = g.nodes[k]
        kind = _kind_of(node)
        if kind is None or kind.cue_bit is None or kind.ref is None:
            continue
        if conventions.STATE.key in node.extras:
            continue
        target = _ref(imp, node.name, kind.ref, dict(node.extras), types)
        groups.setdefault(target, []).append(node.name)
    out = {}
    need = actor_kinds.PRESSURE_SWITCHES
    names = {i: n for n, i in imp.actors.items()}
    for target, switches in groups.items():
        expect(len(switches) == need,
               f"{len(switches)} pressure switches cue {names[target]!r}; it starts once "
               f"all {need} of its switches are down")  # fmt: skip
        out.update({name: bit for bit, name in enumerate(switches)})
    return out


def _crews(
    imp: Imported, actors: list[int], types: dict[str, object]
) -> dict[str, list[tuple[int, bytes, Vec3]]]:
    """Each leader's crew (``Kind.crew``): the actors naming it, in scene
    order, each with the trigger box over its ``trigger`` mesh and where it
    stands."""
    g = imp.gltf
    out: dict[str, list[tuple[int, bytes, Vec3]]] = {}
    for k in actors:
        node = g.nodes[k]
        kind = _kind_of(node)
        if kind is None or kind.crew is None or kind.crew not in node.extras:
            continue
        what = f"actor {node.name!r}"
        leader = str(node.extras[kind.crew])
        expect(leader in imp.actors, f"{what}: {kind.crew} {leader!r} is no actor")
        lead = actor_kinds.KINDS.get(int(types[leader] or -1))  # ty: ignore[invalid-argument-type]
        expect(lead is not None and lead.leads > 0,
               f"{what}: {kind.crew} {leader!r} leads no crew")  # fmt: skip
        mesh_name = node.extras.get(conventions.TRIGGER.key)
        expect(mesh_name is not None,
               f"{what}: name the mesh whose bounds wake it (trigger = ...)")  # fmt: skip
        expect(str(mesh_name) in imp.bounds, f"{what}: trigger {mesh_name!r} is no mesh object")
        box = actor_kinds.trigger_box(*imp.bounds[str(mesh_name)])
        out.setdefault(leader, []).append((imp.actors[node.name], box, imp.points[node.name]))
    for leader, crew in out.items():
        most = actor_kinds.KINDS[int(types[leader])].leads  # ty: ignore[invalid-argument-type]
        expect(len(crew) <= most, f"{len(crew)} actors name {leader!r}; it leads at most {most}")
    return out


def _formations(
    imp: Imported, actors: list[int], types: dict[str, object]
) -> tuple[dict[str, int], dict[str, int]]:
    """Each formation escort's slot in its whirlwind's ring (a lead 0, the two
    wings naming it as their partner 1 and 2, in scene order) and each
    whirlwind a formation rings, gated on its lead's actor-list index. Every
    escort needs a sinking block freeing it."""
    g = imp.gltf
    escorts: dict[str, tuple[int, int | None]] = {}  # name -> leader, lead (None: it leads)
    freed: dict[int, list[str]] = {}
    for k in actors:
        node = g.nodes[k]
        kind = _kind_of(node)
        if kind is None or conventions.STATE.key in node.extras:
            continue
        if kind.hosts is not None and imp.level.level_id not in kind.hosts:
            continue  # the actor's own import says so
        ex = dict(node.extras)
        if kind.slot is not None and kind.ref is not None:
            partner = kind.refs[0]
            lead = _ref(imp, node.name, partner, ex, types) if partner.prop in ex else None
            escorts[node.name] = (_ref(imp, node.name, kind.ref, ex, types), lead)
        elif kind.ref is not None and kind.ref.type == actor_kinds.FORMATION_ESCORT:
            freed.setdefault(_ref(imp, node.name, kind.ref, ex, types), []).append(node.name)
    names = {i: n for n, i in imp.actors.items()}
    slots: dict[str, int] = {}
    gates: dict[str, int] = {}
    for name, (leader, lead) in escorts.items():
        blocks = freed.get(imp.actors[name], [])
        expect(len(blocks) == 1,
               f"escort {name!r}: {len(blocks)} sinking blocks free it; it waits caged until "
               "one does (frees = ...)")  # fmt: skip
        if lead is not None:
            expect(escorts.get(names[lead], (0, 0))[1] is None,
                   f"escort {name!r}: its partner {names[lead]!r} is a wing; name the lead "
                   "escort (one naming no partner)")  # fmt: skip
            expect(escorts[names[lead]][0] == leader,
                   f"escort {name!r}: its lead {names[lead]!r} rings another whirlwind; a "
                   "formation shares one leader")  # fmt: skip
            continue
        wings = [n for n, (_, w) in escorts.items() if w == imp.actors[name]]
        expect(len(wings) == actor_kinds.ESCORT_WINGS,
               f"escort {name!r}: {len(wings)} wings name it as their partner; a lead "
               f"breaks away once {actor_kinds.ESCORT_WINGS} hold their places")  # fmt: skip
        whirl = names[leader]
        expect(whirl not in gates,
               f"whirlwind {whirl!r}: two formations ring it; one at most")  # fmt: skip
        gates[whirl] = imp.actors[name]
        slots[name] = 0
        slots.update({w: k + 1 for k, w in enumerate(wings)})
    return slots, gates


def _formation_groups(imp: Imported, actors: list[int]) -> dict[str, int]:
    """Each formation's escorts in an activation group of their own, numbered
    on from the scene's: while the player is near one of them, all three
    update. A formation with a ``group`` set on any escort is left as it is."""
    g = imp.gltf
    own = {g.nodes[k].name: g.nodes[k].extras for k in actors}
    free = 1 + max((int(ex["group"]) for ex in own.values()
                    if ex.get("group", NO_GROUP) != NO_GROUP), default=-1)  # fmt: skip
    names = list(imp.slots)  # a lead, then its two wings
    size = 1 + actor_kinds.ESCORT_WINGS
    out: dict[str, int] = {}
    for at in range(0, len(names), size):
        formation = names[at : at + size]
        if not any("group" in own[n] for n in formation):
            out |= dict.fromkeys(formation, free)
            free += 1
    return out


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


def _routes(name: str, v: object, most: int) -> list[list[str]]:
    """A ``path`` of routes: a string with ``;`` between them (each a
    comma-separated path), or a list of them (each a list of names or such a
    string); one to ``most`` routes, none empty."""
    if isinstance(v, str):
        parts: list[object] = list(v.split(";"))
    elif (
        isinstance(v, list)
        and all(isinstance(r, (list, str)) for r in v)
        and any(isinstance(r, list) or ";" in r or "," in r for r in v)
    ):
        parts = list(v)
    else:
        parts = [v]
    routes = [[n for n in _names(r) if n] for r in parts]
    expect(1 <= len(routes) <= most,
           f"actor {name!r}: {len(routes)} routes in its path; 1 to {most}")  # fmt: skip
    for k, r in enumerate(routes):
        expect(bool(r), f"actor {name!r}: route {k + 1} of its path names no points")
    return routes


def _waypoint(imp: Imported, actor: str, kind: actor_kinds.Kind | None, name: str) -> Vec3:
    """A path point: the object ``name``'s origin, with the ``pace`` and
    ``leap`` the object carries."""
    at = imp.ref(name)
    ex = imp.gltf.nodes[imp.gltf.node(name)].extras
    pace, leap = (ex.get(p.key, p.default) for p in (conventions.PACE, conventions.LEAP))
    if not pace and not leap:
        return at
    what = f"actor {actor!r}: path point {name!r}"
    expect(kind is not None and kind.gaits, f"{what}: its type reads no pace or leap")
    expect(leap in ("", *actor_kinds.JUMPS), f"{what}: leap {leap!r}; one of "
           f"{', '.join(actor_kinds.JUMPS)}")  # fmt: skip
    pace = int(pace)
    expect(pace & ~actor_kinds.NODE_SPEED == 0,
           f"{what}: pace {pace:#x}; a multiple of 4 below 0x1000")  # fmt: skip
    return actor_kinds.Waypoint(at, pace | (actor_kinds.JUMPS.index(leap) + 1 if leap else 0))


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

    model = str(ex.pop(conventions.MODEL.key))
    # an area's own model is named after it (``boars/BoarModel``)
    asset = "/" in model and all(n.name != model for n in imp.gltf.nodes)
    if conventions.ANIMS.key in ex:
        anims = tuple(_names(ex.pop(conventions.ANIMS.key)))
    else:
        anims = model_assets.load(model)[1].anims if asset else ()
    count = int(ex.pop(conventions.ANIM_COUNT.key, kind.anims if kind else len(anims)))
    expect(len(anims) <= count, f"actor {name!r}: more anims than its type's {count}")
    key = (model, anims, count)
    if type_ in models:
        expect(models[type_] == key, f"actor {name!r}: type {type_} actors name different models "
               f"({models[type_][0]!r}, {model!r})")  # fmt: skip
        return
    models[type_] = key
    full = tuple(a or None for a in anims) + (None,) * (count - len(anims))
    if asset:
        baked = model_assets.baked(model, full)
    else:
        baked = bake(imp.gltf, imp.gltf.node(model), list(full), imp.scale)
    m = baked.model
    if kind is not None and kind.still:
        m = model_codec.first_frames(m)
        size = len(model_codec.encode_model(m))
        bank = actor_kinds.BALLOON_BANK
        expect(size <= bank,
               f"actor {name!r}: its model is {size} bytes; {_a(kind.name)}'s is at most "
               f"{bank} (the cutscene moves it into a bank that size)")  # fmt: skip
    imp.level.add_model(type_, m, baked.texture)


def _spawned_models(imp: Imported, spawns: dict[int, str], models: dict[int, tuple]) -> None:
    """The models of the actors something's code spawns (shards, prizes;
    spawned type -> model asset), each its asset's default anims, once per
    level; a scene actor of that type naming another model wins."""
    for type_, asset in spawns.items():
        sub = actor_kinds.KINDS.get(type_)
        ex = {conventions.MODEL.key: asset}
        if type_ not in models:
            _actor_model(imp, f"type {type_}", type_, sub, ex, models)


def _ref(imp: Imported, name: str, ref: actor_kinds.Ref, ex: dict, types: dict[str, object]) -> int:
    """The actor-list index of the actor ``ref`` names: its property, or the
    scene's only actor of its type."""
    if ref.prop in ex:
        target = str(ex.pop(ref.prop))
        expect(target in imp.actors, f"actor {name!r}: {ref.prop} {target!r} is not an actor")
        expect(
            ref.takes(types[target]),
            f"actor {name!r}: {ref.prop} {target!r} is type {types[target]}, not {ref.type}",
        )
        if ref.mutual:
            by = ref.back or ref.prop
            back = next(n.extras.get(by) for n in imp.gltf.nodes if n.name == target)
            expect(back == name and target != name,
                   f"actor {name!r}: its {ref.prop} {target!r} must name it back "
                   f"({by} = {name!r})")  # fmt: skip
        return imp.actors[target]
    expect(ref.type is not None, f"actor {name!r}: name its {ref.prop} ({ref.prop} = ...)")
    area = area_of(name, imp.areas)  # an area's only one, if it is in one
    found = [n for n, t in types.items() if ref.takes(t) and area_of(n, imp.areas) == area]
    expect(
        len(found) == 1,
        f"actor {name!r}: {len(found)} actors of type {ref.type}; name one ({ref.prop} = ...)",
    )
    return imp.actors[found[0]]


def _actor(
    imp: Imported,
    node: gltf.Node,
    m: gltf.Mat,
    models: dict[int, tuple],
    types: dict[str, object],
) -> actor_kinds.Kind | None:
    """An ``actor`` empty: ``type``, record fields by name (and ``flags`` /
    ``ground_code``) over the type's defaults (``actor_kinds``), ``rot_z``
    from its facing, ``state`` (hex; else the type's) or a ``path`` of named
    points, the ``model`` its type draws with (an ``indigo = "model"`` mesh in
    the scene, ``anims`` naming a glTF animation per model animation, "" the
    rest pose; else the type's model asset). A type with known hosts must run
    in the scene's host level. Returns its kind: the caller adds the models of
    what it spawns once every scene actor has named its own."""
    # add-ons' property groups (Poliigon's ``poliigon_props``) export as
    # objects, and no actor property is one
    ex = {k: v for k, v in node.extras.items() if not isinstance(v, dict)}
    expect(conventions.TYPE.key in ex, f"actor {node.name!r} needs a type")
    type_ = int(ex.pop(conventions.TYPE.key))
    kind = actor_kinds.KINDS.get(type_)
    if kind is not None and kind.hosts is not None:
        expect(
            imp.level.level_id in kind.hosts,
            f"actor {node.name!r}: level {imp.level.level_id}'s overlay does not run "
            f"{_a(kind.name)} (type {type_}); host levels {sorted(kind.hosts)} (indigo_level)",
        )
    x, y, z = imp.points[node.name]
    pos = (x, y, z - kind.lower) if kind else (x, y, z)
    state = kind.state if kind else b""
    if conventions.STATE.key in ex:
        state = bytes.fromhex(str(ex.pop(conventions.STATE.key)))
    if kind is not None and kind.cue_bit is not None and node.name in imp.cue_bits:
        at = kind.cue_bit
        state = state[:at] + struct.pack("<i", imp.cue_bits[node.name]) + state[at + 4 :]
    if kind is not None and kind.placed and conventions.STATE.key not in node.extras:
        state = kind.placed(pos, _yaw(imp, m))
    pointers = None
    path_state = kind.path if kind else None
    routes_state = kind.routes if kind else None
    if conventions.PATH.key in ex and kind is not None and routes_state is not None:
        routes = _routes(node.name, ex.pop(conventions.PATH.key), kind.most_routes)
        state, pointers = routes_state(
            [[_waypoint(imp, node.name, kind, n) for n in r] for r in routes]
        )
        here = [(k, r.index(node.name)) for k, r in enumerate(routes) if node.name in r]
        if kind.begins is not None and here:
            state, pointers = kind.begins(state, pointers, *here[0])
    elif conventions.PATH.key in ex:
        expect(path_state is not None, f"actor {node.name!r}: type {type_} takes no path")
        names = _names(ex.pop(conventions.PATH.key))
        nodes = [_waypoint(imp, node.name, kind, n) for n in names]
        state, pointers = path_state(nodes)  # ty: ignore[not-callable]
    elif kind is not None and (path_state or routes_state) is not None and kind.path_needed:
        raise FormatError(f"actor {node.name!r}: {_a(kind.name)} needs a path")
    drive = _drive_of(kind, node)
    if drive is not None and conventions.STATE.key in node.extras:
        expect(drive.prop not in ex,
               f"actor {node.name!r}: state sets the {drive.prop}; drop one of them")  # fmt: skip
    elif drive is not None:
        ex.pop(drive.prop, None)
        if drive.zero is not None:
            ex.pop(drive.zero, None)
        if drive.offset is not None and node.name in imp.drive_tags:
            at, tag = drive.offset, imp.drive_tags[node.name]
            state = state[:at] + struct.pack("<i", tag) + state[at + 4 :]
    if kind is not None and kind.rescue and conventions.STATE.key not in node.extras:
        state = _rescue(imp, node.name, pos, _yaw(imp, m), ex)
    elif kind is not None and kind.rescue:
        expect(len(state) >= rescue.STATE_BYTES,
               f"actor {node.name!r}: state is {len(state)} bytes; {_a(kind.name)} "
               f"needs {rescue.STATE_BYTES:#x}")  # fmt: skip
    filled: dict[int, str] = {}  # state word -> the property that names its actor
    for ref in (*((kind.ref,) if kind.ref else ()), *kind.refs) if kind else ():
        if ref.prop in node.extras:
            other = filled.setdefault(ref.offset, ref.prop)
            expect(other == ref.prop,
                   f"actor {node.name!r}: takes a {other} or a {ref.prop}, not both")  # fmt: skip
        if conventions.STATE.key in node.extras:
            expect(
                ref.prop not in ex,
                f"actor {node.name!r}: state sets the {ref.prop}; drop one of them",
            )
        elif ref.prop in ex or not ref.optional:
            index = _ref(imp, node.name, ref, ex, types)
            state = state[: ref.offset] + struct.pack("<i", index) + state[ref.offset + 4 :]
            if ref.named is not None:
                state = _put(state, *ref.named)
            if ref.first is not None and imp.actors[node.name] < index:
                state = _put(state, *ref.first)
        elif ref.own:
            state = _put(state, ref.offset, imp.actors[node.name])
    for param in kind.params if kind else ():
        what = f"actor {node.name!r}: "
        if conventions.STATE.key in node.extras:
            expect(param.prop not in ex, f"{what}state sets the {param.prop}; drop one of them")
        elif param.prop in ex:
            value = int(ex.pop(param.prop))
            expect(value >= param.low, f"{what}{param.prop} {value:#x}; at least {param.low:#x}")
            if param.high is not None:
                high = param.high
                expect(value <= high, f"{what}{param.prop} {value:#x}; at most {high:#x}")
            if param.values:
                ok = ", ".join(map(str, param.values))
                expect(value in param.values, f"{what}{param.prop} {value}; one of {ok}")
            at = param.offset
            if param.encode is not None:
                value = param.encode(value)
            if param.flag:
                word = struct.unpack_from("<i", state, at)[0] & ~param.flag
                value = word | (param.flag if value else 0)
            state = state[:at] + struct.pack("<i", value) + state[at + 4 :]
    if kind is not None and conventions.STATE.key not in node.extras:
        homes = (kind.home,) if isinstance(kind.home, int) else kind.home or ()
        for at in homes:
            state = state[:at] + struct.pack("<3i", *pos) + state[at + 12 :]
        if kind.crowd is not None:
            state = _put(state, kind.crowd, _crowd(imp, type_, int(ex.get("group", NO_GROUP))))
        if kind.hops is not None and conventions.HOPS.key in ex:
            state = _hops(imp, node.name, kind.hops, state, ex)
        if kind.named_by is not None:
            prop, fill = kind.named_by
            naming = _naming(imp, prop, node.name)
            if naming:
                state = fill(state, naming)
        if kind.chain is not None and kind.chain[0] in node.extras:
            prop, at = kind.chain
            chained = _naming(imp, prop, node.extras[prop])
            after = chained[chained.index(imp.actors[node.name]) + 1 :]
            state = _put(state, at, after[0] if after else -1)
        if kind.slot is not None and node.name in imp.slots:
            at = kind.slot
            state = state[:at] + struct.pack("<i", imp.slots[node.name]) + state[at + 4 :]
        if kind.gate is not None and node.name in imp.gates:
            expect(conventions.OWNER.key not in node.extras,
                   f"actor {node.name!r}: a formation rings it; it takes no owner")  # fmt: skip
            flags, owner = kind.gate
            gated = struct.unpack_from("<i", state, flags)[0] | actor_kinds.WHIRL_GATED
            state = state[:flags] + struct.pack("<i", gated) + state[flags + 4 :]
            state = state[:owner] + struct.pack("<i", imp.gates[node.name]) + state[owner + 4 :]
        armed = kind.armed is not None and conventions.TRIGGER.key in ex  # checked once it is
        problem = kind.check(state) if kind.check is not None and not armed else None
        expect(problem is None, f"actor {node.name!r}: {problem}")
    if kind is not None and kind.leads and conventions.STATE.key not in node.extras:
        crew = imp.crews.get(node.name, [])
        state, pointers = actor_kinds.fence_captain_crew(state, pointers or {}, pos, crew)
    if kind is not None and kind.crew is not None and kind.crew in ex:
        ex.pop(kind.crew)
        ex.pop(conventions.TRIGGER.key)
    if kind is not None and kind.doorway is not None and conventions.DOORWAY.key in ex:
        state = _armed(imp, node.name, (kind.doorway, None), state, ex, conventions.DOORWAY.key)
    if kind is not None and kind.trap is not None and conventions.STATE.key not in node.extras:
        state = _trap(imp, node.name, kind.trap, state, ex)
    if kind is not None and kind.armed is not None and conventions.TRIGGER.key in ex:
        expect(conventions.STATE.key not in node.extras,
               f"actor {node.name!r}: state sets the trigger; drop one of them")  # fmt: skip
        state = _armed(imp, node.name, kind.armed, state, ex)
        if kind.restarts is not None and conventions.RESTART.key in ex:
            state = _restarts(imp, node.name, kind.restarts, state, ex)
        problem = kind.check(state) if kind.check is not None else None
        expect(problem is None, f"actor {node.name!r}: {problem}")
    if conventions.MODEL.key not in ex and kind is not None and kind.model is not None:
        ex[conventions.MODEL.key] = kind.model
    if (
        kind is not None
        and kind.model_anims
        and conventions.ANIMS.key not in ex
        and ex.get(conventions.MODEL.key) == kind.model
    ):
        ex[conventions.ANIMS.key] = list(kind.model_anims)
    if conventions.MODEL.key in ex:
        _actor_model(imp, node.name, type_, kind, ex, models)
    ex.pop(conventions.ROLE.key, None)
    if kind is not None and kind.shared is not None:
        key: object = type_
        if kind.shared_by_group:
            group = int(ex.get("group", NO_GROUP))
            key = ("group", group) if group != NO_GROUP else ("own", node.name)
        state, pointers = _shared(imp, node.name, key, kind.shared, state, pointers)
    fields = dict(kind.fields) if kind else {}
    fields["rot_z"] = _yaw(imp, m)
    if node.name in imp.groups:
        fields["group"] = imp.groups[node.name]
    unknown = sorted(set(ex) - set(conventions.FIELDS))
    expect(not unknown, f"actor {node.name!r}: unknown properties {unknown}")
    fields.update({k: int(v) for k, v in ex.items()})
    imp.level.actor(type_, pos, state, pointers, **fields)
    return kind


def _put(state: bytes, at: int, value: int) -> bytes:
    """``state`` with its word at ``at`` set."""
    return state[:at] + struct.pack("<i", value) + state[at + 4 :]


def _crowd(imp: Imported, type_: int, group: int) -> int:
    """How many of the scene's actors of a type share a group (none: itself)."""
    if group == NO_GROUP:
        return 1
    peers = [imp.gltf.nodes[k].extras for k in imp.gltf.scene_nodes()]
    return sum(ex.get("type") == type_ and ex.get("group") == group for ex in peers)


def _shared(
    imp: Imported, name: str, type_: object, at: int, state: bytes, pointers: dict[int, int] | None
) -> tuple[bytes, dict[int, int]]:
    """``state`` with its word at ``at`` pointing at the word every actor of
    its type (``type_``: or its key) shares: the first one's, added after its
    state."""
    expect(len(state) >= at + 4 and len(state) % 4 == 0,
           f"actor {name!r}: state is {len(state)} bytes; its type needs {at + 4:#x}, "
           "a multiple of 4")  # fmt: skip
    here = len(imp.level.heap)
    if type_ not in imp.shared:
        imp.shared[type_] = here + len(state)
        state += bytes(4)
    return state, {**(pointers or {}), at: imp.shared[type_] - here}


def _trap(imp: Imported, name: str, at: tuple[int, int], state: bytes, ex: dict) -> bytes:
    """``state`` with its trigger box over the bounds of the ``trap`` mesh
    (needing a ``slot``, and a slot needing a trap)."""
    box, slot = at
    armed = struct.unpack_from("<i", state, slot)[0] != -1
    if conventions.TRAP.key not in ex:
        expect(not armed, f"actor {name!r}: a slot needs a trap (a mesh object)")
        return state
    mesh_name = str(ex.pop(conventions.TRAP.key))
    expect(mesh_name in imp.bounds, f"actor {name!r}: trap {mesh_name!r} is no mesh object")
    expect(armed, f"actor {name!r}: a trap needs a slot")
    data = actor_kinds.trigger_box(*imp.bounds[mesh_name])
    return state[:box] + data + state[box + len(data) :]


def _armed(
    imp: Imported,
    name: str,
    at: tuple[int, int | None],
    state: bytes,
    ex: dict,
    prop: str = conventions.TRIGGER.key,
) -> bytes:
    """``state`` armed: its trigger box over the bounds of the ``prop`` mesh
    and its flags word (if any) 1, unless it is set already."""
    box, flags = at
    mesh_name = str(ex.pop(prop))
    expect(mesh_name in imp.bounds, f"actor {name!r}: {prop} {mesh_name!r} is no mesh object")
    data = actor_kinds.trigger_box(*imp.bounds[mesh_name])
    state = state[:box] + data + state[box + len(data) :]
    if flags is None or struct.unpack_from("<i", state, flags)[0]:
        return state
    return state[:flags] + struct.pack("<i", 1) + state[flags + 4 :]


def _naming(imp: Imported, prop: str, name: object) -> list[int]:
    """The indices of the actors whose ``prop`` is ``name``, in scene order."""
    return sorted(
        imp.actors[n.name]
        for n in imp.gltf.nodes
        if n.extras.get(prop) == name and n.name in imp.actors
    )


def _restarts(imp: Imported, name: str, box: int, state: bytes, ex: dict) -> bytes:
    """``state`` with its restart boxes over the bounds of the ``restart`` meshes."""
    prop = conventions.RESTART.key
    meshes = _names(ex.pop(prop))
    expect(1 <= len(meshes) <= 2, f"actor {name!r}: {prop} names {len(meshes)} meshes, not 1 or 2")
    for k, over in enumerate(meshes):
        state = _armed(imp, name, (box + 0x18 * k, None), state, {prop: over}, prop)
    return state


def _hops(imp: Imported, name: str, at: tuple[int, int], state: bytes, ex: dict) -> bytes:
    """``state`` with its two boxes over the bounds of the ``hops`` meshes, and
    the word that has it stand at one of its path's points by them."""
    box, word = at
    meshes = _names(ex.pop(conventions.HOPS.key))
    expect(len(meshes) == 2, f"actor {name!r}: hops names {len(meshes)} meshes, not 2")
    for k, over in enumerate(meshes):
        boxes = {conventions.HOPS.key: over}
        state = _armed(imp, name, (box + 0x18 * k, None), state, boxes, conventions.HOPS.key)
    return _put(state, word, struct.unpack_from("<i", state, word)[0] | actor_kinds.HOPS)


def _a(name: str) -> str:
    return f"{'an' if name[0] in 'aeiou' else 'a'} {name}"


MIN_CUTSCENE_SECONDS = 3.0  # the default camera path's least length


def _rescue(imp: Imported, name: str, pos: Vec3, facing: int, ex: dict) -> bytes:
    """A wisp statue's state block; with a cutscene (``cutscene``, default
    on) the level's dragon chunk it plays: the ``wisp`` asset's first
    action, the ``camera`` empty's path (or ``rescue.camera_path``) and the
    voice."""
    from indigo import model_assets

    banner = int(ex.pop(conventions.BANNER.key, conventions.BANNER.default))
    expect(0 <= banner < rescue.BANNERS,
           f"actor {name!r}: banner {banner} not in 0..{rescue.BANNERS - 1}")  # fmt: skip
    if not bool(ex.pop(conventions.CUTSCENE.key, conventions.CUTSCENE.default)):
        for p in (conventions.WISP, conventions.CAMERA):
            expect(p.key not in ex, f"actor {name!r}: {p.key} without a cutscene")
        return rescue.statue(pos, facing, rescue.NONE, banner).state()
    asset = str(ex.pop(conventions.WISP.key, conventions.WISP.default))
    g, spec = model_assets.load(asset)
    expect(bool(spec.anims and spec.anims[0]),
           f"actor {name!r}: wisp {asset!r} has no action (model.toml anims)")  # fmt: skip
    expect(spec.fps == rescue.FPS,
           f"actor {name!r}: wisp {asset!r} bakes at {spec.fps:g} fps; a cutscene "
           f"plays {rescue.FPS} (model.toml fps)")  # fmt: skip
    baked = model_assets.baked(asset, (spec.anims[0],))
    seconds = max(g.animation(spec.anims[0]).duration, MIN_CUTSCENE_SECONDS)
    if conventions.CAMERA.key in ex:
        camera = camera_path(imp, f"actor {name!r}", str(ex.pop(conventions.CAMERA.key)))
    else:
        camera = rescue.camera_path(pos, facing, seconds)
    index = imp.level.rescue(Rescue(baked.model, baked.texture, camera, rescue.voice()))
    return rescue.statue(pos, facing, index, banner).state()


def camera_path(imp: Imported, name: str, camera: str) -> list[dragon.CamKey]:
    """The path of the empty ``camera`` (or an ancestor) through the first
    action that moves it, a key per 1/30 s, looking along its +X."""
    g = imp.gltf
    k = g.node(camera)
    parents = g.parents()
    chain = {k}
    while k in parents:
        k = parents[k]
        chain.add(k)
    k = g.node(camera)
    anim = next((a for a in g.animations if any(c.node in chain for c in a.channels)), None)
    expect(anim is not None, f"{name}: camera {camera!r} has no action moving it")
    assert anim is not None
    n = max(2, round(anim.duration * rescue.KEYS_PER_SECOND) + 1)
    poses = []
    for i in range(n):
        w = g.world(g.pose(anim, anim.duration * i / (n - 1)))[k]
        p = imp.to_world(gltf.apply(w, (0.0, 0.0, 0.0)))
        f = imp.to_world(gltf.apply(w, (1.0, 0.0, 0.0)))
        poses.append((p, (f[0] - p[0], f[1] - p[1], f[2] - p[2])))
    return rescue.camera_keys(poses)


PORTAL_DEPTH = 0x800  # the guide's path starts and ends this far either side of the opening


def _portal(imp: Imported, k: int, world: dict[int, gltf.Mat]) -> int:
    """A ``portal`` mesh's portal (``Level.portal``): its outline is the ring,
    its front (the side its faces face) the way in; returns the opening's
    ground code."""
    g, node = imp.gltf, imp.gltf.nodes[k]
    expect(conventions.PORTAL_LEVEL.key in node.extras,
           f"portal {node.name!r} needs a level (the level id it leads to)")  # fmt: skip
    dest = int(conventions.PORTAL_LEVEL.get(node.extras))
    expect(dest in LEVEL_IDS and dest != imp.level.level_id,
           f"portal {node.name!r}: level {dest} is not another level id (10..64)")  # fmt: skip
    pose = g.pose()
    tris = []
    for prim in g.meshes[node.mesh or 0][1]:
        pts = [imp.to_world(p) for p in g.posed_positions(k, prim, pose, world)]
        ipts = [(round(x), round(y), round(z)) for x, y, z in pts]
        tris += [(ipts[a], ipts[b], ipts[c]) for a, b, c in prim.tris]
    ring = _outline(tris, node.name)
    # Newell's normal: towards the side the outline runs counter-clockwise
    n = [0.0, 0.0, 0.0]
    for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
        for a in range(3):
            b, c = (a + 1) % 3, (a + 2) % 3
            n[a] += (p[b] - q[b]) * (p[c] + q[c])
    length = math.dist((0, 0, 0), n)
    expect(length > 0, f"portal {node.name!r} has no area")
    nx, ny, nz = (round(v * 4096 / length) for v in n)
    centre = [sum(p[a] for p in ring) / len(ring) for a in range(3)]

    def off(s: int) -> Vec3:
        x, y, z = (round(centre[a] + s * n[a] * PORTAL_DEPTH / length) for a in range(3))
        return x, y, z

    r, g_, b = (int(v) for v in conventions.PORTAL_SKY.get(node.extras))
    return imp.level.portal(ring, (nx, ny, nz), dest, (off(1), off(-1)), (r, g_, b))


def _outline(tris: list[tuple[Vec3, Vec3, Vec3]], name: str) -> list[Vec3]:
    """The one loop of edges only one of ``tris`` has, in their winding."""
    count: dict[frozenset[Vec3], int] = {}
    for t in tris:
        for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            count[frozenset(e)] = count.get(frozenset(e), 0) + 1
    nxt: dict[Vec3, Vec3] = {}
    for t in tris:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if count[frozenset((a, b))] == 1:
                expect(a not in nxt, f"portal {name!r}: its outline crosses itself")
                nxt[a] = b
    expect(bool(nxt), f"portal {name!r} has no outline (a closed mesh?)")
    start = min(nxt)
    ring = [start]
    while ring[-1] in nxt and nxt[ring[-1]] != start:
        ring.append(nxt[ring[-1]])
        expect(len(ring) <= len(nxt), f"portal {name!r}: its outline is not one loop")
    expect(ring[-1] in nxt, f"portal {name!r}: its outline is broken (non-manifold edge?)")
    expect(len(ring) == len(nxt), f"portal {name!r}: one opening per portal (holes or pieces)")
    return ring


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
    imp: Imported, mat: gltf.Material | None, triggers: dict[tuple[int, ...], int]
) -> int | None:
    """The ground code of ``mat``'s triangles (``indigo_ground``, or its name),
    its trigger region shared by every material with the same type and data."""
    lvl = imp.level
    if mat is None:
        return None
    kind = conventions.GROUND.get(mat.extras)
    if kind is None:
        kind = conventions.ground_by_name(mat.name)
    if kind is None:
        return None
    ground = None
    if isinstance(kind, str):
        expect(kind in conventions.GROUNDS, f"material {mat.name!r}: unknown ground {kind!r}")
        ground = conventions.GROUNDS[kind]
        type_, data = ground.type, list(ground.data)
    else:
        type_, data = int(kind), []
    data = [int(v) for v in mat.extras.get(conventions.TRIGGER_DATA.key, data)]
    problem = ground.check(data) if ground and ground.check else None
    expect(problem is None, f"material {mat.name!r}: {problem}")
    if ground is not None and ground.hosts is not None:
        expect(
            lvl.level_id in ground.hosts,
            f"material {mat.name!r}: the {ground.name} ground does not work in level "
            f"{lvl.level_id}; host levels {sorted(ground.hosts)} (indigo_level)",
        )
    if ground is not None:
        imp.spawns.update(ground.spawns)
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
    ground_code: int | None = None,
    both_sides: bool = False,
    moving: bool = False,
) -> None:
    """A mesh object as world geometry; ``ground_code`` (a portal's) replaces
    its materials' grounds, ``both_sides`` draws and makes solid both faces,
    and one an animation moves (``moving``) keeps its faces whole."""
    g, lvl = imp.gltf, imp.level
    pose = g.pose()
    drawn: list[_Drawn] = []
    for prim in g.meshes[g.nodes[k].mesh or 0][1]:
        mat = g.materials[prim.material] if prim.material is not None else None
        extras = mat.extras if mat else {}
        render = role != "collision" and bool(conventions.RENDER.get(extras))
        collide = role != "render" and bool(conventions.COLLIDE.get(extras))
        source = _uv_source(imp, mat) if render and prim.uvs is not None else None
        texture = _material_texture(imp, mat, textures) if render and source is None else 0
        code = ground_code if ground_code is not None else _ground_code(imp, mat, triggers)
        factor = mat.color if mat else (1.0, 1.0, 1.0, 1.0)
        flags = FACE_DOUBLE_SIDED if both_sides or (mat and mat.double_sided) else 0
        pts = [imp.to_world(p) for p in g.posed_positions(k, prim, pose, world)]
        ipts = [(round(x), round(y), round(z)) for x, y, z in pts]
        cols = [_color(prim.colors[i] if prim.colors else None, factor) for i in range(len(pts))]
        uvs = prim.uvs or [(0.0, 0.0)] * len(pts)
        for a, b, c in prim.tris:
            tri = (ipts[a], ipts[b], ipts[c])
            # cut only what does not fit whole: pieces cost collision slots, and
            # drawn ones a baked texture each (their UVs match no other's)
            if collide:
                whole = _fits(tri, COLLISION_SPAN)
                for piece in [tri] if whole else split_tri(tri):
                    lvl.add_collision_tri(piece, code)
                    if both_sides:
                        lvl.add_collision_tri((piece[0], piece[2], piece[1]), code)
            if render:
                color = {ipts[a]: cols[a], ipts[b]: cols[b], ipts[c]: cols[c]}
                uv = (uvs[a], uvs[b], uvs[c])
                drawn.append(_Drawn(tri, uv, color, texture, flags, source))
    if not moving and not both_sides:
        drawn = _tiled(drawn)
    for d, cut in zip(drawn, _drawn_cuts(drawn), strict=True):
        for piece, puv in split_uv_tri(d.tri, d.uvs) if cut else [(d.tri, d.uvs)]:
            face = geom_chunks.Face(
                # (0, 1, 2) clockwise seen from the front, as the disc's
                (piece[0], piece[2], piece[1]),
                tuple(_nearest(d.color, v) for v in (piece[0], piece[2], piece[1])),
                texture=d.texture,
                flags=d.flags,
            )
            if d.source is None:
                lvl.add_face(face)
            else:
                lvl.add_uv_face(face, d.source, (puv[0], puv[2], puv[1]))


def _add_skies(imp: Imported, skies: list[int], world: dict[int, gltf.Mat]) -> None:
    """The ``sky`` meshes as the level's modelled sky: each vertex a direction
    from the scene's origin (the camera's place), coloured by its vertex
    colour times its material's base colour (full white: 255, not the world's
    128). The farthest mesh (by its vertices' mean distance) is drawn first,
    each nearer one over it."""
    g = imp.gltf
    pose = g.pose()
    meshes = []
    for k in skies:
        node = g.nodes[k]
        tris: list[geom_sky.SkyTri] = []
        dist = []
        for prim in g.meshes[node.mesh or 0][1]:
            mat = g.materials[prim.material] if prim.material is not None else None
            expect(
                mat is None or mat.image is None,
                f"sky {node.name!r}: material {mat.name if mat else ''!r} has a texture; "
                "a sky draws its vertex colours only",
            )
            factor = mat.color if mat else (1.0, 1.0, 1.0, 1.0)
            # glTF +Y up to the game's axes (``Imported.to_world``), unscaled
            pts = [(x, -z, y) for x, y, z in g.posed_positions(k, prim, pose, world)]
            dist += [math.dist(p, (0.0, 0.0, 0.0)) for p in pts]
            cols = [
                _sky_color(prim.colors[i] if prim.colors else None, factor) for i in range(len(pts))
            ]
            for a, b, c in prim.tris:
                tris.append(geom_sky.SkyTri((pts[a], pts[b], pts[c]), (cols[a], cols[b], cols[c])))
        meshes.append((-sum(dist) / max(1, len(dist)), node.name, tris))
    for _, name, tris in sorted(meshes, key=lambda m: m[:2]):
        imp.level.sky_mesh(name, tris)


def _sky_color(vc: tuple[float, ...] | None, factor: tuple[float, ...]) -> Rgb:
    c = [factor[k] * (vc[k] if vc else 1.0) for k in range(3)]
    r, g, b = (min(255, round(srgb(x) * 255)) for x in c)
    return r, g, b


@dataclass
class _Drawn:
    """A mesh triangle to draw, before any cut."""

    tri: tuple[Vec3, Vec3, Vec3]
    uvs: uvbake.TriUV
    color: dict[Vec3, Rgb]
    texture: int
    flags: int
    source: int | None


DRAWN_EDGE = 0x1000  # what a big rectangle is cut to: 4 m
DRAWN_SLACK = 0x1400  # an edge up to this long is left


class _Rect(NamedTuple):
    """Two of a mesh's drawn triangles making a rectangle, and its division."""

    pair: tuple[int, int]
    corners: tuple[int, int, int]  # of the first: the right angle's, and its neighbours
    fourth: int  # the second's corner off their shared edge
    at: tuple[list[float], list[float]]  # where each side is cut, 0..1


def _tiled(drawn: list[_Drawn]) -> list[_Drawn]:
    """``drawn`` with its big rectangles cut into cells of some 4 m: a face
    reaching behind the camera is not drawn, so one the player stands on would
    vanish. UV-mapped ones are cut at whole repeats of their image, so the
    cells share baked textures (one whose image does not repeat stays whole).
    Rectangles meeting along an edge are cut there alike or not at all: a
    corner mid-edge of a neighbour shows as a crack."""
    by_edge: dict[frozenset[Vec3], list[int]] = {}
    for n, d in enumerate(drawn):
        for k in range(3):
            by_edge.setdefault(frozenset((d.tri[k], d.tri[k - 1])), []).append(n)
    rects: dict[int, _Rect] = {}
    for n in range(len(drawn)):
        if n not in rects and (r := _rect(drawn, n, by_edge)):
            rects[r.pair[0]] = rects[r.pair[1]] = r
    # an edge's cuts as each triangle on it has them, from the same end
    while clash := {
        r.pair
        for r in rects.values()
        for edge, cuts in _sides(drawn, r).items()
        for m in by_edge[edge]
        if (_sides(drawn, rects[m]).get(edge, ()) if m in rects else ()) != cuts
    }:
        for pair in clash:
            for n in pair:
                rects.pop(n, None)
    out = []
    for n, d in enumerate(drawn):
        if n not in rects:
            out.append(d)
        elif rects[n].pair[0] == n:
            out += _cells(drawn, rects[n])
    return out


def _rect(drawn: list[_Drawn], n: int, by_edge: dict[frozenset[Vec3], list[int]]) -> _Rect | None:
    """The big rectangle triangle ``n`` is half of, if it is."""
    d = drawn[n]
    for k in range(3):
        a, b, c = k, (k + 1) % 3, (k + 2) % 3
        p, q, r = d.tri[a], d.tri[b], d.tri[c]
        e, f = (_minus(q, p), _minus(r, p))
        if e == (0, 0, 0) or f == (0, 0, 0) or sum(x * y for x, y in zip(e, f, strict=True)):
            continue
        far = _plus(q, f)
        for m in by_edge[frozenset((q, r))]:
            o = drawn[m]
            if m == n or far not in o.tri or q not in o.tri or r not in o.tri:
                continue
            j = o.tri.index(far)
            if o.tri[(j + 1) % 3] != r or (o.texture, o.flags, o.source) != (
                d.texture, d.flags, d.source,
            ):  # fmt: skip
                continue  # the other way round, or another material
            du = _minus2(d.uvs[b], d.uvs[a])
            dv = _minus2(d.uvs[c], d.uvs[a])
            ends = (
                (o.uvs[o.tri.index(q)], d.uvs[b]),
                (o.uvs[o.tri.index(r)], d.uvs[c]),
                (o.uvs[j], (d.uvs[b][0] + dv[0], d.uvs[b][1] + dv[1])),
            )
            if any(abs(x - y) > 1e-4 for u, v in ends for x, y in zip(u, v, strict=True)):
                continue  # the image does not run on across the diagonal
            mapped = d.source is not None
            cuts = (_cuts_at(math.dist(p, q), du if mapped else None),
                    _cuts_at(math.dist(p, r), dv if mapped else None))  # fmt: skip
            if len(cuts[0]) + len(cuts[1]) > 4:
                return _Rect((n, m), (a, b, c), j, cuts)
    return None


def _cuts_at(length: float, uv: tuple[float, float] | None) -> list[float]:
    """Where an edge ``length`` long is cut (0..1, its ends included), its
    image running ``uv`` along it (None: the image fits each face)."""
    if length <= DRAWN_SLACK:
        return [0.0, 1.0]
    if uv is None:
        n = math.ceil(length / DRAWN_EDGE)
        return [k / n for k in range(n + 1)]
    along = [abs(x) for x in uv if abs(x) > 1e-6]
    if not along:
        return [0.0, 1.0]
    # the longest run of whole repeats, on both axes, within DRAWN_EDGE
    repeats = min(along)
    k = max(1, math.floor(repeats * DRAWN_EDGE / length + 1e-6))
    step = k / repeats
    whole = all(abs(x * step - round(x * step)) < 1e-4 for x in along)
    if not whole or step * length > DRAWN_SLACK:
        return [0.0, 1.0]
    n = math.ceil(1 / step - 1e-6)
    return [*(i * step for i in range(n)), 1.0]


def _sides(drawn: list[_Drawn], r: _Rect) -> dict[frozenset[Vec3], tuple[Vec3, ...]]:
    """The rectangle's four edges, each with the corners it gains."""
    d = drawn[r.pair[0]]
    p, q, s = (d.tri[k] for k in r.corners)
    far = drawn[r.pair[1]].tri[r.fourth]
    out = {}
    for a, b, at in ((p, q, r.at[0]), (s, far, r.at[0]), (p, s, r.at[1]), (q, far, r.at[1])):
        inner = (_between(a, b, t) for t in at[1:-1])
        out[frozenset((a, b))] = tuple(sorted(inner))
    return out


def _cells(drawn: list[_Drawn], r: _Rect) -> list[_Drawn]:
    """The rectangle's cells, each two triangles split and turned as it was."""
    d, o = drawn[r.pair[0]], drawn[r.pair[1]]
    a, b, c = r.corners
    p, q, s, far = d.tri[a], d.tri[b], d.tri[c], o.tri[r.fourth]
    uv = d.uvs[a]
    du, dv = _minus2(d.uvs[b], uv), _minus2(d.uvs[c], uv)
    tones = [d.color[p], d.color[q], d.color[s], o.color[far]]

    def corner(x: float, y: float) -> tuple[Vec3, tuple[float, float], Rgb]:
        weights = ((1 - x) * (1 - y), x * (1 - y), (1 - x) * y, x * y)
        red, green, blue = (
            round(sum(w * t[k] for w, t in zip(weights, tones, strict=True))) for k in range(3)
        )
        at = _between(_between(p, q, x), _between(s, far, x), y)
        return at, (uv[0] + du[0] * x + dv[0] * y, uv[1] + du[1] * x + dv[1] * y), (
            red, green, blue,
        )  # fmt: skip

    out = []
    for x0, x1 in itertools.pairwise(r.at[0]):
        for y0, y1 in itertools.pairwise(r.at[1]):
            near = {a: corner(x0, y0), b: corner(x1, y0), c: corner(x0, y1)}
            j = r.fourth
            other = {j: corner(x1, y1), (j + 1) % 3: near[c], (j + 2) % 3: near[b]}
            for half, was in ((near, d), (other, o)):
                v = [half[k] for k in range(3)]
                out.append(replace(
                    was,
                    tri=(v[0][0], v[1][0], v[2][0]),
                    uvs=(v[0][1], v[1][1], v[2][1]),
                    color={at: tone for at, _, tone in v},
                ))  # fmt: skip
    return out


def _between(p: Vec3, q: Vec3, t: float) -> Vec3:
    x, y, z = (round(a + (b - a) * t) for a, b in zip(p, q, strict=True))
    return x, y, z


def _minus(p: Vec3, q: Vec3) -> Vec3:
    return p[0] - q[0], p[1] - q[1], p[2] - q[2]


def _plus(p: Vec3, q: Vec3) -> Vec3:
    return p[0] + q[0], p[1] + q[1], p[2] + q[2]


def _minus2(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return a[0] - b[0], a[1] - b[1]


def _drawn_cuts(drawn: list[_Drawn]) -> list[bool]:
    """Which of a mesh's drawn triangles to cut on the grid: those too big for a
    chunk, and any sharing a grid-crossing edge with one cut (which gains
    corners along it), so no corner lands mid-edge of a whole neighbour (a
    T-junction, drawn as a crack). Neighbours in other meshes are not seen."""
    by_edge: dict[frozenset[Vec3], list[int]] = {}
    for n, d in enumerate(drawn):
        for e in _grid_edges(d.tri):
            by_edge.setdefault(e, []).append(n)
    cut = [not _fits(d.tri, CHUNK_SPAN) for d in drawn]
    todo = [n for n, c in enumerate(cut) if c]
    while todo:
        for e in _grid_edges(drawn[todo.pop()].tri):
            for m in by_edge[e]:
                if not cut[m]:
                    cut[m] = True
                    todo.append(m)
    return cut


def _grid_edges(tri: tuple[Vec3, Vec3, Vec3]) -> list[frozenset[Vec3]]:
    """``tri``'s edges that cross a ``SPLIT_GRID`` plane (and so gain a corner
    when it is cut)."""
    out = []
    for p, q in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
        # a plane strictly between the ends, as split_uv_tri finds them
        if any(
            min(p[a], q[a]) // SPLIT_GRID + 1 < -(-max(p[a], q[a]) // SPLIT_GRID) for a in range(3)
        ):
            out.append(frozenset((p, q)))
    return out


# the x, y, z extents a triangle fits whole, with margin for the 16-unit snap
COLLISION_SPAN = tuple(
    s - geom_collision.UNIT
    for s in (geom_collision.MAX_XY_SPAN, geom_collision.MAX_XY_SPAN, geom_collision.MAX_Z_SPAN)
)
CHUNK_SPAN = tuple(s - geom_chunks.UNIT for s in geom_chunks.SPAN)


def _fits(tri: tuple[Vec3, Vec3, Vec3], span: tuple[int, ...]) -> bool:
    """``tri``'s extent is within ``span`` on every axis."""
    return all(max(p[a] for p in tri) - min(p[a] for p in tri) <= span[a] for a in range(3))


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
# x and y are 2**scale world units each and z 2**(scale + 2) (AnimFields.scale):
# the reader takes z from bits 0..11, a bit below the field, and doubles it.
MODEL_FIELD = 1023
DEPTH_REACH = 0x200  # model units: how far from its actor a depth_scale 0 model may reach
MAX_MODEL_VERTS = 0xFF  # AnimFields.verts_near / verts_far are bytes


@dataclass
class Baked:
    """An actor model and the texture its textured faces' UVs address
    (texels of it; ``Level.add_model`` packs it and moves them)."""

    model: model_codec.Model
    texture: geom_textures.Image | None = None


# what a hurt sphere's touch raises: the player is hurt (SPYRO_EV_HIT, SPYRO_ST_HURT),
# knocked back and hurt (SPYRO_EV_KNOCKBACK_2, SPYRO_ST_KNOCKBACK_2), or pinned and
# hurt (SPYRO_EV_HIT_PINNED, SPYRO_ST_HURT_PINNED, with both contact bits as the
# originals' butts: a charge into it hurts too), or crushed: pinned and hurt from above
# (SPYRO_EV_HIT_PINNED, SPYRO_EV_HIT and SPYRO_EV_CONTACT_FRONT, as a lunger's landing)
HURT_EVENTS = {"hit": 0x0001, "knockback": 0x0080, "pinned": 0x0016, "crush": 0x0013}


@dataclass(frozen=True)
class HurtSphere:
    """A sphere round attach point ``at`` (``radius`` world units) through the
    frames of the animations ``anims`` from frame ``start`` on (up to ``stop``,
    if given): touching it raises ``events`` on the player. ``at`` None: the
    body's own sphere, of this radius through those frames instead."""

    at: int | None
    radius: int
    anims: frozenset[str]
    events: int = HURT_EVENTS["hit"]
    start: int = 0
    stop: int | None = None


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
    attach: list[int] | None = None,
    hurt: HurtSphere | list[HurtSphere] | None = None,
    solid: bool = True,
    body_events: int = 0,
    hit_span: tuple[int, int] | None = None,
    cast: tuple[list[list[gltf.Pose]], gltf.Mat] | None = None,
) -> Baked:
    """An actor model from a glTF mesh object: per entry of ``anims`` a model
    animation whose frames are the object's vertices posed through that glTF
    animation (sampled at ``fps``, at least 2 frames; None: the rest pose;
    entries naming one animation share it). Model axes: x forward (Blender
    +X), y left (+Y), z down; positions relative to the object's origin, in
    world units (``scale`` per metre). Faces of a material with a base-colour
    image are textured through their UVs (one image per model, up to
    256 x 256, quantized to 16 colours); ``hit_radius`` is the collision
    sphere (None: from the extent; 0: no collision model), which stops movers
    unless not ``solid`` (it then only reports touches); ``hit_span`` makes it
    an upright capsule, the straight part's top and bottom (up from the origin). ``attach`` are
    nodes (empties) whose origins lead every frame's vertices, in order: the
    attach points the game reads as vertex 0, 1, ... (``GetActorAttachPoint``).
    ``body_events`` are what touching it raises on the player.
    ``hurt`` adds its sphere (or each of them, in a collision slot of its own)
    to the frames of its animations. ``cast`` gives the poses of each
    animation instead of ``anims``, and the frame its vertices are in
    (world -> model) instead of the object's own."""
    attach = attach or []
    spheres = [hurt] if isinstance(hurt, HurtSphere) else list(hurt or [])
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
    base = len(attach)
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
            # model z grows downward, mirroring the winding, and the game winds
            # triangles opposite to quads (as every disc model does): the two cancel
            face = mesh.Face((base + a, base + b, base + c), (ci[0], ci[1], ci[2]))
            if textured and texture is not None and prim.uvs is not None:
                uvs = [_texel(prim.uvs[v], texture, n.name) for v in (a, b, c)]
                face.flags |= mesh.FACE_TEXTURED
                face.texture = mesh.FaceTexture(0, 0, (*uvs, uvs[2]))
            if mat is not None and conventions.SHEEN.get(mat.extras):
                # the texture words are there, unread
                face.flags |= mesh.FACE_TEXTURED | mesh.FACE_SHEEN
                face.texture = mesh.FaceTexture(0, 0, ((0, 0),) * 4)
            elif mat is not None and conventions.TINT.get(mat.extras):
                expect(not textured, f"model {n.name!r}: material {mat.name!r} is tinted: no image")
                face.flags |= mesh.FACE_SHEEN
            faces.append(face)
        base += len(prim.positions)
    expect(base <= 0x1FF and len(colors) <= 0x1FF, f"model {n.name!r}: too many vertices/colours")

    def frame(pose: gltf.Pose) -> list[FVec]:
        world = g.world(pose)
        inv = cast[1] if cast else gltf.invert(world[node])
        out: list[FVec] = []
        for k in attach:
            x, y, z = gltf.apply(inv, gltf.apply(world[k], (0.0, 0.0, 0.0)))
            out.append((x * scale, -z * scale, -y * scale))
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
    if cast:
        frames = [[frame(p) for p in poses] for poses in cast[0]]
        order = list(range(len(frames)))
    shift = model_shift(frames, n.name)
    hurts = []
    for h in spheres:
        missing = sorted(h.anims - {a for a in which if a is not None})
        expect(not missing, f"model {n.name!r}: hurt anims {missing} are not its animations")
        for a in sorted(h.anims):
            count = len(frames[which[a]])
            expect(h.start < count,
                   f"model {n.name!r}: hurt start {h.start} is past animation {a!r}'s "
                   f"{count} frames")  # fmt: skip
        hurts.append((h, [name in h.anims for name in which]))
    model = _model(
        faces, list(colors), frames, order, shift, hit_radius, hurts, solid, body_events, hit_span
    )
    return Baked(model, texture)


def bake_cast(imp: Imported, node: int, seconds: float) -> tuple[Baked, Vec3]:
    """A cutscene actor (``ending.Cast``): the mesh object through every
    action of the scene at once, ``seconds`` of them, and the world position
    its vertices are relative to."""
    from indigo import ending

    g = imp.gltf
    n = ending.cast_frames(seconds)
    poses = [g.pose_at(f / ending.CAST_FPS) for f in range(n)]
    pts = [
        imp.to_world(p)
        for pose in poses
        for world in [g.world(pose)]
        for prim in g.meshes[g.nodes[node].mesh or 0][1]
        for p in g.posed_positions(node, prim, pose, world)
    ]
    step = ending.CAST_STEP
    x, y, z = (
        round((min(p[a] for p in pts) + max(p[a] for p in pts)) / 2 / step) for a in range(3)
    )
    name = g.nodes[node].name
    expect(all(0 <= c <= ending.CAST_FIELD for c in (x, y, z)),
           f"{name!r} moves about {(x * step, y * step, z * step)}: outside a cutscene's "
           f"0..{ending.CAST_FIELD * step:#x}")  # fmt: skip
    at = (x * step, y * step, z * step)
    # world units back to the scene's metres (glTF axes)
    mx, my, mz = ((c - o) / imp.scale for c, o in zip(at, imp.origin, strict=True))
    inv = gltf.invert(gltf.compose((mx, mz, -my), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)))
    chunk = ending.CAST_CHUNK
    chunks = [poses[k : k + chunk] for k in range(0, n, chunk)]
    return bake(g, node, [], imp.scale, hit_radius=0, cast=(chunks, inv)), at


def model_shift(frames: list[list[list[FVec]]], name: str) -> int:
    """The finest AnimFields.scale whose vertex fields hold every frame."""
    pts = [p for fs in frames for f in fs for p in f]
    xy = max((max(abs(p[0]), abs(p[1])) for p in pts), default=1.0)
    z = max((abs(p[2]) for p in pts), default=1.0)
    shift = 0
    while xy / (1 << shift) > MODEL_FIELD - 1 or z / (4 << shift) > MODEL_FIELD - 1:
        shift += 1
    expect(shift < 8, f"model {name!r} is too big")
    return shift


def depth_scale(frames: list[list[FVec]], shift: int) -> int:
    """The AnimFields.depth_scale of an animation's ``frames``: the actor renderer sorts
    faces into 256 buckets over ``DEPTH_REACH`` << it each side of the actor, unchecked. A
    face farther out lands past them, among the vertices' depths, and corrupts the
    frame's draw list. The vertices are stored rounded (z to 4
    units), which may take one farther out."""
    unit = 1 << shift
    pts = [(x / unit, y / unit, z / unit) for f in frames for x, y, z in f]
    stored = [(round(x), round(y), 4 * round(z / 4)) for x, y, z in pts]
    reach = max((math.hypot(*p) for p in (*pts, *stored)), default=0.0)
    scale = 0
    while reach > DEPTH_REACH << scale:
        scale += 1
    return scale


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
    hurts: list[tuple[HurtSphere, list[bool]]] | tuple[HurtSphere, list[bool]] | None = None,
    solid: bool = True,
    body_events: int = 0,
    hit_span: tuple[int, int] | None = None,
) -> model_codec.Model:
    """The model: ``frames`` per baked animation in world units (z down),
    model animation k playing baked animation ``order[k]``, drawn at
    AnimFields.scale ``shift``. With ``hurts`` (hurt spheres, each with per
    baked animation whether it carries it), the frames carrying hurt sphere
    i take collision model i + 1: the hit sphere and the hurt sphere round
    its vertex."""
    if isinstance(hurts, tuple):
        hurts = [hurts]
    hurts = hurts or []
    from indigo.geom.models import _full

    blocks: list = [model_codec.FaceList(faces), model_codec.ColorList([(*c, 0) for c in colors])]
    baked: list[tuple[model_codec.AnimFields, list[model_codec.ActorFrame]]] = []
    extent = max(abs(c) for fs in frames for f in fs for p in f for c in p)
    for k, fs in enumerate(frames):
        refs = []
        # the frames carrying a hurt sphere (slot 1 + its index; none: 0); each
        # frame's m_CollisionModels slot is ActorFrame.aux
        mine = [(j, h) for j, (h, carries) in enumerate(hurts) if carries[k]]
        slot_of = {}
        for j, h in mine:
            for i in range(h.start, len(fs) if h.stop is None else h.stop):
                slot_of.setdefault(i, j + 1)
        for i, f in enumerate(fs):
            slot = slot_of.get(i, 0)
            verts = [
                _full(round(x / (1 << shift)), round(y / (1 << shift)), round(z / (4 << shift)))
                for x, y, z in f
            ]
            blocks.append(model_codec.ActorVerts(list(verts)))
            refs.append(model_codec.ActorFrame(len(blocks) - 1, shadow=16, collision=4, aux=slot))
        nv = len(fs[0])
        expect(nv <= MAX_MODEL_VERTS, f"a model with {nv} vertices; at most {MAX_MODEL_VERTS}")
        fields = model_codec.AnimFields(
            len(colors), scale=shift, short_shift=2,
            # the disc's: about the largest of x, y and z, / 16
            radius=min(0xFF, max(1, math.ceil(extent / (1 << shift) / 16))),
            verts_near=nv, verts_far=nv, depth_scale=depth_scale(fs, shift),
            progress_per_tick=0x20,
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
    body = 0 if solid else mesh.SHAPE_PASS_THROUGH

    tall = max(map(abs, hit_span)) if hit_span else 0

    def own(radius: int, last: int) -> mesh.CollisionShape:
        """The body's own shape."""
        if hit_span is None:
            return mesh.CollisionShape(mesh.SHAPE_SPHERE, radius, last | body, events=body_events)
        # its straight part's top and bottom, the caps' centres (the same), the caps' radius
        span = (hit_span[0] & 0xFFFF) << 16 | hit_span[1] & 0xFFFF
        return mesh.CollisionShape(
            mesh.SHAPE_CAPSULE, radius, last | body, [span, span, radius], events=body_events
        )

    collision: list[model_codec.CollisionRef | None] = [None] * 8
    if hit > 0:  # 0: no collision model, nothing touches or hits it
        blocks.append(mesh.CollisionModel(hit + tall, [own(hit, mesh.SHAPE_LAST)]))
        collision[0] = model_codec.CollisionRef(len(blocks) - 1)
    elif hurts:
        # the game enters an actor into its contact grid only with a collision model in
        # slot 0, whichever slot its frames take: a speck that reports and stops nothing
        flags = mesh.SHAPE_LAST | mesh.SHAPE_PASS_THROUGH | mesh.SHAPE_NO_HIT_BITS
        blocks.append(mesh.CollisionModel(1, [mesh.CollisionShape(mesh.SHAPE_SPHERE, 1, flags)]))
        collision[0] = model_codec.CollisionRef(len(blocks) - 1)
    for j, (hurt, _) in enumerate(hurts):
        at, radius = hurt.at, hurt.radius
        if at is None:
            shape = own(radius, mesh.SHAPE_LAST)
            blocks.append(mesh.CollisionModel(radius + tall, [shape]))
            collision[1 + j] = model_codec.CollisionRef(len(blocks) - 1)
            continue
        reach = max(math.hypot(*fs_f[at]) for fs in frames for fs_f in fs) + radius
        shapes = []
        if hit > 0:
            shapes.append(own(hit, 0))
        # it reports the touch (SPYRO_EV_HIT), never stops a mover, and raises no
        # hit bits on the actor (as the originals' weapon spheres)
        shapes.append(mesh.CollisionShape(
            mesh.SHAPE_VERTEX_SPHERE, radius, mesh.SHAPE_PASS_THROUGH | mesh.SHAPE_NO_HIT_BITS,
            [at], events=hurt.events,
        ))  # fmt: skip
        blocks.append(mesh.CollisionModel(min(0xFFFF, max(hit + tall, math.ceil(reach))), shapes))
        collision[1 + j] = model_codec.CollisionRef(len(blocks) - 1)
    return model_codec.Model(bytes(range(16)), collision, anims, 0, blocks)
