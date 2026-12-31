"""Areas: scenes a level scene includes by name, each where an empty stands.

An empty with ``indigo = "area"`` and ``scene = "boars"`` puts the scene
``assets/levels/boars`` there, so one world level holds many small scenes and a
fix to one of them reaches it by itself. ``expand`` copies them into the level's
own glTF document before it is imported:

- An area's objects and animations are named after it (``boars/Boar``), and so are
  the names its objects' properties hold.
- What a level has one of stays the level's. The area's spawn is only a place, its
  sky and exit whirlwind are left out, and its portals are shut: drawn and solid,
  leading nowhere.
- With ``open_side`` its walls along one edge are left out: a scene stands walled in, and
  walls are solid from inside only, so a player who walks in would not get out.
- Its activation groups are numbered on from those before it. World animations' ids
  are given out as the level is imported (``gltf_import._driven``).

An area's empty is only moved, never turned or scaled: trigger boxes line up with
the world's axes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from indigo import actor_kinds, assets, conventions, gltf
from indigo.binio import FormatError, expect
from indigo.builder import NO_GROUP

# string properties that name no object of the scene (an asset's name, a word, bytes)
NOT_NAMES = {p.key for p in (conventions.ROLE, conventions.SCENE_NAME, conventions.STATE,
                             conventions.LEAP, conventions.WISP, conventions.MODEL,
                             conventions.ANIMS, conventions.OPEN_SIDE)}  # fmt: skip
NAMING = {
    p.key
    for scope in (conventions.OBJECT, conventions.ACTOR)
    for p in conventions.by_scope(scope)
    if p.type in ("string", "names") and p.key not in NOT_NAMES
}
UNMOVED = 1e-4  # how far from it a turn or scale still counts as none
SIDES = {"-x": (0, -1), "+x": (0, 1), "-y": (2, 1), "+y": (2, -1)}  # glTF axis, and which way
ON_EDGE = 0.01  # metres: how near a scene's edge a face is on it


@dataclass
class Area:
    """A scene a level includes: its name, the node it stands on and its spawn's."""

    name: str
    node: int
    spawn: int


def area_of(name: str, areas: dict[str, Area]) -> str:
    """The area an object belongs to ("" for the level's own)."""
    head, sep, _ = name.partition("/")
    return head if sep and head in areas else ""


def scene_names(g: gltf.Gltf) -> list[str]:
    """The scenes the area empties of ``g`` name."""
    from indigo.gltf_import import node_role  # it imports us

    found = [g.nodes[k].extras for k in g.scene_nodes() if node_role(g.nodes[k]) == "area"]
    return [str(name) for e in found if (name := conventions.SCENE_NAME.get(e))]


def expand(g: gltf.Gltf, level_id: int) -> tuple[gltf.Gltf, dict[str, Area]]:
    """``g`` with the scenes its area empties name copied in, and those areas (none:
    ``g`` itself)."""
    from indigo.gltf_import import node_role  # it imports us

    roots = [k for k in g.scene_nodes() if node_role(g.nodes[k]) == "area"]
    if not roots:
        return g, {}
    out = replace(
        g,
        nodes=[replace(n, extras=dict(n.extras)) for n in g.nodes],
        meshes=list(g.meshes),
        materials=list(g.materials),
        images=list(g.images),
        animations=list(g.animations),
        skins=list(g.skins),
    )
    world = g.world()
    areas: dict[str, Area] = {}
    for k in roots:
        node = out.nodes[k]
        name = str(conventions.SCENE_NAME.get(node.extras) or "")
        what = f"area {node.name!r}"
        path = assets.level_dir(name) / "level.gltf"
        expect(bool(name) and path.is_file(), f"{what}: no scene {name!r} (scene = ...)")
        expect(name not in areas, f"{what}: the level already includes {name!r}")
        turned = max(abs(world[k][r][c] - (r == c)) for r in range(3) for c in range(3))
        expect(turned < UNMOVED, f"{what}: an area is only moved: clear its rotation and scale")
        expect(not node.children, f"{what}: an area's empty has no children")
        areas[name] = _include(out, k, name, _opened(gltf.load(path), node.extras, what), level_id)
    _check_once(out)
    return out, areas


def _opened(g: gltf.Gltf, extras: dict, what: str) -> gltf.Gltf:
    """The scene ``g`` without the upright faces along the edge of its area's ``open_side``."""
    from indigo.gltf_import import _movers, node_role

    if conventions.OPEN_SIDE.key not in extras:
        return g
    side = extras[conventions.OPEN_SIDE.key]
    expect(side in SIDES, f"{what}: open_side {side!r}, not one of {', '.join(SIDES)}")
    axis, way = SIDES[str(side)]
    # moved by an animation, its own or a parent's, or morphed by one
    moving = {c.node for a in g.animations for c in a.channels} | _movers(g).keys()
    world, pose = g.world(), g.pose()
    placed = {}
    for k in g.scene_nodes():
        n = g.nodes[k]
        if n.mesh is None or k in moving or node_role(n) not in (None, "render", "collision"):
            continue
        prims = g.meshes[n.mesh][1]
        placed[k] = [g.posed_positions(k, prim, pose, world) for prim in prims]
    edge = max(
        (way * p[axis] for prims in placed.values() for pts in prims for p in pts), default=0.0
    )

    def along_edge(pts: list[tuple[float, float, float]], t: tuple[int, int, int]) -> bool:
        if min(way * pts[i][axis] for i in t) < edge - ON_EDGE:
            return False
        a, b, c = pts[t[0]], pts[t[1]], pts[t[2]]
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        return abs((nx, ny, nz)[axis]) > abs(ny)

    meshes, nodes, left_out = list(g.meshes), list(g.nodes), 0
    for k, places in placed.items():
        title, prims, weights = g.meshes[g.nodes[k].mesh or 0]
        kept = [
            replace(prim, tris=[t for t in prim.tris if not along_edge(pts, t)])
            for prim, pts in zip(prims, places, strict=True)
        ]
        fewer = sum(len(p.tris) for p in prims) - sum(len(p.tris) for p in kept)
        if fewer:
            left_out += fewer
            nodes[k] = replace(g.nodes[k], mesh=len(meshes))
            meshes.append((title, kept, weights))
    expect(left_out > 0, f"{what}: no wall stands along its {side} edge")
    return replace(g, meshes=meshes, nodes=nodes)


def _include(out: gltf.Gltf, at: int, name: str, g: gltf.Gltf, level_id: int) -> Area:
    """Copy the scene ``g`` into ``out`` under its node ``at``."""
    from indigo.gltf_import import node_role

    what = f"area {name!r}"
    hosted = int(conventions.LEVEL.get(g.extras))
    expect(hosted == level_id, f"{what}: hosted by level {hosted}, not {level_id}")
    for prop in (conventions.SCALE_PROP, *conventions.TEXTURES.values()):
        expect(prop.get(g.extras) == prop.get(out.extras),
               f"{what}: its {prop.key} is not the level's")  # fmt: skip
    names = {n.name for n in g.nodes}
    in_scene = g.scene_nodes()
    spawns = [k for k in in_scene if node_role(g.nodes[k]) == "spawn"]
    expect(len(spawns) == 1, f"{what}: {len(spawns)} spawn points, not one")
    for k in in_scene:
        n = g.nodes[k]
        expect(node_role(n) != "area", f"{what}: includes an area itself ({n.name!r})")
        expect(conventions.ZONE.key not in n.extras and conventions.SEES.key not in n.extras,
               f"{what}: {n.name!r} is in a visibility zone; an area has none")  # fmt: skip

    def full(s: str) -> str:
        return f"{name}/{s}"

    images = _images(out, g)
    first_node, first_mesh = len(out.nodes), len(out.meshes)
    first_material, first_skin = len(out.materials), len(out.skins)
    group = _groups(out)
    for m in g.materials:
        out.materials.append(replace(m, image=None if m.image is None else images[m.image]))
    for title, prims, weights in g.meshes:
        moved = [
            replace(p, material=None if p.material is None else first_material + p.material)
            for p in prims
        ]
        out.meshes.append((title, moved, weights))
    out.skins += [replace(s, joints=[first_node + j for j in s.joints]) for s in g.skins]
    for n in g.nodes:
        out.nodes.append(
            replace(
                n,
                name=full(n.name),
                children=[first_node + c for c in n.children],
                mesh=None if n.mesh is None else first_mesh + n.mesh,
                skin=None if n.skin is None else first_skin + n.skin,
                extras=_extras(n, node_role(n), names, full, group),
            )
        )
    for a in g.animations:
        channels = [replace(c, node=first_node + c.node) for c in a.channels]
        out.animations.append(gltf.Animation(full(a.name), channels))
    out.nodes[at].children = [first_node + k for k in g.scene]
    return Area(name, at, first_node + spawns[0])


def _extras(
    n: gltf.Node, role: str | None, names: set[str], full: Callable[[str], str], group: int
) -> dict:
    """An included node's properties: its role spelled out, as its new name implies
    none, or what the level has one of taken from it."""
    ex = dict(n.extras)
    if role is not None:
        ex[conventions.ROLE.key] = role
    leaves = role == "actor" and ex.get(conventions.TYPE.key) == actor_kinds.LEVEL_EXIT
    if role in ("spawn", "sky") or leaves:
        return {conventions.ROLE.key: "point"}
    if role == "portal":
        return {}  # shut: plain world geometry
    for key in NAMING & set(ex):
        ex[key] = _renamed(ex[key], names, full)
    if ex.get(conventions.MODEL.key) in names:  # a model in the scene, not an asset
        ex[conventions.MODEL.key] = full(str(ex[conventions.MODEL.key]))
        if conventions.ANIMS.key in ex:
            given = ex[conventions.ANIMS.key]
            anims = [s.strip() for s in given.split(",")] if isinstance(given, str) else given
            ex[conventions.ANIMS.key] = [full(a) if a else a for a in anims]
    if role == "actor" and int(ex.get("group", NO_GROUP)) != NO_GROUP:
        ex["group"] = int(ex["group"]) + group
    return ex


def _renamed(value: object, names: set[str], full: Callable[[str], str]) -> object:
    """A property's value with each of the scene's names in it made the area's: a
    name, or a list of them (``,`` or ``;`` between them, or an array)."""
    if isinstance(value, list):
        return [_renamed(v, names, full) for v in value]
    if not isinstance(value, str):
        return value
    if value in names:
        return full(value)
    for sep in ";,":
        if sep in value:
            return sep.join(str(_renamed(v.strip(), names, full)) for v in value.split(sep))
    return value


def _images(out: gltf.Gltf, g: gltf.Gltf) -> dict[int, int]:
    """Where each of ``g``'s images is in ``out``: one it has already, or added.
    Scenes share theirs, and a level holds few textures."""
    have: dict[object, int] = {}
    for k, img in enumerate(out.images):
        have.setdefault(_pixels(img), k)
    at = {}
    for k, img in enumerate(g.images):
        key = _pixels(img)
        if key not in have:
            have[key] = len(out.images)
            out.images.append(img)
        at[k] = have[key]
    return at


def _pixels(img: tuple[int, int, list] | None) -> object:
    return None if img is None else (img[0], img[1], tuple(img[2]))


def _groups(g: gltf.Gltf) -> int:
    """The first activation group number ``g``'s actors leave free."""
    given = [int(n.extras["group"]) for n in g.nodes if "group" in n.extras]
    return 1 + max((n for n in given if n != NO_GROUP), default=-1)


def _check_once(g: gltf.Gltf) -> None:
    """An actor that runs the whole level is in one of its areas at most."""
    from indigo.gltf_import import node_role

    where: dict[int, str] = {}
    for k in g.scene_nodes():
        n = g.nodes[k]
        type_ = n.extras.get(conventions.TYPE.key)
        if node_role(n) != "actor" or type_ not in actor_kinds.LEVEL_WIDE:
            continue
        if type_ in where:
            kind = actor_kinds.KINDS[int(type_)].name
            raise FormatError(f"a level has one {kind} at most: {where[int(type_)]!r}, {n.name!r}")
        where[int(type_)] = n.name
