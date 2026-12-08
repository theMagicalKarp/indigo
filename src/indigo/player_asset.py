"""The player from glTF: ``assets/models/player/player.gltf`` as ``pete`` slot 0.

The file holds three mesh objects named ``body``, ``head`` and ``tail`` (the
engine's three body parts, ``mesh.PlayerFrame``), usually skinned to one
armature, feet at the origin, facing +X, and one action per animation id it
animates, named after ``SPYRO_ANIMID_*`` lowercased (``turn_around``,
``sidestep_l1``, ...; ``game.PLAYER_ANIM_IDS``).

Each action is sampled to exactly the EXE's frame count for its id
(``geom.player.frame_counts``: the last frame closes the loop) over its
length; an id without an action holds the rest pose (one shared frame), and
an action whose name matches no id is an error. Vertices whose positions
agree in every sampled frame are welded (glTF splits them at UV seams), and
frames that repeat are stored once.

Model units are world units: x forward, y left (Blender +Y), z up, the origin
at the player's centre, ``PLAYER_RADIUS`` above its feet. Every vertex is a long op
(absolute: x / y within +-0x400, z even and within +-0x400). Every face is
textured (``RasterizeSpyroModel`` crashes on an untextured one): through its
UVs when the material has an image (the player's skin, packed at a fixed spot
ahead of the other model textures, since ``pete`` is shared by every level),
otherwise with the whole ``textures/engine/player.png``.
"""

from __future__ import annotations

import copy
import math
import sys
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from indigo import assets, game, gltf, mesh, model
from indigo.binio import FormatError, expect
from indigo.geom import player as geom_player
from indigo.geom import textures as geom_textures
from indigo.gltf_import import SCALE, UV_SLACK, _color

Vec3 = tuple[int, int, int]
PARTS = ("body", "head", "tail")
MAX_VERTS = 238  # the renderer stages at most 256
PLAYER_RADIUS = 0x164  # its centre above its feet (builder.PLAYER_RADIUS)
LONG_XY, LONG_Z = 0x400, 0x400  # a long op's reach: x / y 11 bits, z / 2 10 bits


def path() -> Path:
    return assets.root() / "models/player/player.gltf"


def anim_names() -> list[str]:
    """Action name per animation id (``spyro_state.h``; an id without a name
    is ``anim_<id>``)."""
    return [game.PLAYER_ANIM_IDS.get(k, f"anim_{k}") for k in range(geom_player.ANIM_COUNT)]


@dataclass
class PlayerModel:
    """The player baked from glTF, before its texture is placed."""

    faces: list[mesh.Face]  # texel UVs of ``texture`` (or 0..31 of the engine slot)
    colors: list[mesh.Rgba]
    part_ends: tuple[int, int, int]
    frames: list[list[int]]  # per animation id: an index into ``poses`` per frame
    poses: list[list[Vec3]]  # distinct frames, every vertex in model units
    texture: geom_textures.Image | None
    missing: list[str]  # animation ids held at the rest pose


def _mesh_node(g: gltf.Gltf, name: str) -> int:
    found = [k for k, n in enumerate(g.nodes) if n.mesh is not None and n.name == name]
    expect(len(found) == 1, f"The player needs one mesh object named {name!r} ({len(found)} found)")
    return found[0]


def _model_point(p: gltf.Vec) -> tuple[float, float, float]:
    """A glTF point (+Y up, metres) in the player's model units."""
    x, y, z = p
    return x * SCALE, -z * SCALE, y * SCALE - PLAYER_RADIUS


def _long(p: tuple[float, float, float], name: str) -> Vec3:
    x, y, z = round(p[0]), round(p[1]), 2 * round(p[2] / 2)
    expect(
        abs(x) < LONG_XY and abs(y) < LONG_XY and abs(z) < LONG_Z,
        f"The player: {name} has a vertex at {(x, y, z)}, past the +-{LONG_XY} units "
        f"({LONG_XY / SCALE:.2f} m) a frame can reach from its centre",
    )
    return x, y, z


def bake(g: gltf.Gltf, counts: list[int]) -> PlayerModel:
    """The player from glTF ``g``: ``counts`` frames per animation id."""
    names = anim_names()
    by_name = {a.name: a for a in g.animations}
    unknown = sorted(set(by_name) - set(names))
    expect(not unknown, f"The player: actions {unknown} match no animation id (spyro_state.h)")
    nodes = [_mesh_node(g, p) for p in PARTS]
    # the texture: the one base-colour image the parts' materials use
    images = {
        g.materials[p.material].image
        for k in nodes
        for p in g.meshes[g.nodes[k].mesh or 0][1]
        if p.material is not None
    } - {None}
    expect(len(images) <= 1, f"The player: one texture ({len(images)} used)")
    texture = None
    if images:
        (i,) = images
        img = g.images[i] if i is not None else None
        if img is None:
            raise FormatError("The player: only PNG textures")
        w, h, px = img
        texture = geom_textures.Image(w, h, [(c[0], c[1], c[2]) for c in px])

    def posed(anim: gltf.Animation | None, t: float) -> list[list[tuple[float, float, float]]]:
        pose = g.pose(anim, t)
        world = g.world(pose)
        out = []
        for k in nodes:
            prims = g.meshes[g.nodes[k].mesh or 0][1]
            out.append(
                [_model_point(p) for prim in prims for p in g.posed_positions(k, prim, pose, world)]
            )
        return out

    # sample every frame: per id, per frame, per part, per glTF vertex
    sampled: list[list[list[list[Vec3]]]] = []
    missing = []
    for k, name in enumerate(names):
        anim = by_name.get(name)
        n = counts[k]
        if anim is None:
            missing.append(name)
        times = [0.0] * n if anim is None else [anim.duration * f / max(n - 1, 1) for f in range(n)]
        frames = []
        for t in times:
            parts = posed(anim, t)
            frames.append([[_long(p, PARTS[q]) for p in part] for q, part in enumerate(parts)])
        sampled.append(frames)
    # weld: glTF vertices of a part whose every sampled position agrees
    remap: list[list[int]] = []  # per part: glTF vertex -> welded index within the part
    keep: list[list[int]] = []  # per part: welded index -> a glTF vertex
    for q in range(len(PARTS)):
        seen: dict[tuple, int] = {}
        rm, kp = [], []
        for v in range(len(sampled[0][0][q])):
            key = tuple(fr[q][v] for frames in sampled for fr in frames)
            if key not in seen:
                seen[key] = len(kp)
                kp.append(v)
            rm.append(seen[key])
        remap.append(rm)
        keep.append(kp)
    counts_per_part = [len(kp) for kp in keep]
    total = sum(counts_per_part)
    expect(
        total <= MAX_VERTS, f"The player: {total} vertices {counts_per_part}, at most {MAX_VERTS}"
    )
    base = [sum(counts_per_part[:q]) for q in range(len(PARTS))]
    ends = (base[1], base[2], total)
    # faces: one list over the welded vertices, every face textured
    colors: dict[tuple[int, int, int], int] = {}
    faces: list[mesh.Face] = []
    for q, k in enumerate(nodes):
        first = 0
        for prim in g.meshes[g.nodes[k].mesh or 0][1]:
            mat = g.materials[prim.material] if prim.material is not None else None
            factor = mat.color if mat else (1.0, 1.0, 1.0, 1.0)
            textured = texture is not None and mat is not None and mat.image is not None
            expect(not textured or prim.uvs is not None, "The player: a textured part has no UVs")
            for a, b, c in prim.tris:
                tri = (a, c, b)  # the renderer's front faces wind the other way (as the box's)
                ci = [
                    colors.setdefault(
                        _color(prim.colors[v] if prim.colors else None, factor), len(colors)
                    )
                    for v in tri
                ]
                verts = tuple(base[q] + remap[q][first + v] for v in tri)
                if textured and texture is not None and prim.uvs is not None:
                    uvs = [_texel(prim.uvs[v], texture) for v in tri]
                else:  # the whole engine slot
                    uvs = [(0, 0), (31, 0), (0, 31)]
                faces.append(
                    mesh.Face(verts, tuple(ci), mesh.FACE_TEXTURED,
                              texture=mesh.FaceTexture(0, 0, (*uvs, uvs[2])))
                )  # fmt: skip
            first += len(prim.positions)
    # distinct frames
    poses: list[list[Vec3]] = []
    index: dict[tuple, int] = {}
    frames_by_id: list[list[int]] = []
    for frames in sampled:
        ids = []
        for fr in frames:
            verts = [fr[q][v] for q in range(len(PARTS)) for v in keep[q]]
            key = tuple(verts)
            if key not in index:
                index[key] = len(poses)
                poses.append(verts)
            ids.append(index[key])
        frames_by_id.append(ids)
    return PlayerModel(
        faces, [(*c, 0) for c in colors], ends, frames_by_id, poses, texture, missing
    )


def _texel(uv: tuple[float, float], tex: geom_textures.Image) -> tuple[int, int]:
    u, v = uv
    expect(
        -UV_SLACK <= u <= 1 + UV_SLACK and -UV_SLACK <= v <= 1 + UV_SLACK,
        f"The player: UV {uv} outside 0..1",
    )
    return min(tex.w - 1, max(0, int(u * tex.w))), min(tex.h - 1, max(0, int(v * tex.h)))


@cache
def load(counts: tuple[int, ...]) -> PlayerModel | None:
    """The player asset baked for ``counts`` (None: no asset; the box player)."""
    p = path()
    if not p.is_file():
        return None
    s = bake(gltf.load(p), list(counts))
    if s.missing:
        print(
            f"indigo: the player holds the rest pose for {len(s.missing)} animations without an "
            f"action ({', '.join(s.missing[:6])}{', ...' if len(s.missing) > 6 else ''})",
            file=sys.stderr,
        )
    return s


def resident_model(s: PlayerModel, clut: int, tpage: int, u0: int, v0: int) -> model.Model:
    """The player's resident model (``pete`` slot 0) with every animation in it,
    its faces pointed at the texture at (u0, v0) of ``tpage`` / ``clut``.
    Laid out like the disc's: the animation headers, the face and colour
    lists (m_Data), the base vectors (zero: long ops only) and the distinct
    frames, which animations share."""
    faces = [
        replace(f, texture=mesh.FaceTexture(clut, tpage, tuple(
            (u0 + u, v0 + v) for u, v in (f.texture.uvs if f.texture else ()))))
        for f in s.faces
    ]  # fmt: skip
    near, far, total = s.part_ends
    fields = model.AnimFields(
        len(s.colors), is_player=1, verts_near=near, verts_far=far, pad2=total, depth_scale=1
    )
    data = geom_player.ANIM_COUNT
    base = data + 2  # one shared block of zero base vectors
    first = base + 1
    tail: list[model.Block] = [model.BaseVectors([(0, 0, 0)] * total)]
    tail += [_frame(pose, s.part_ends) for pose in s.poses]
    blocks: list[model.Block] = [
        model.PlayerAnim(
            copy.copy(fields), data, data + 1, base, [model.PlayerFrameRef(first + i) for i in ids]
        )
        for ids in s.frames
    ]
    blocks += [model.FaceList(faces), model.ColorList(s.colors), *tail]
    return model.Model(
        b"\xff" * 16, [None] * model.COLLISION_SLOTS, list(range(len(s.frames))), data, blocks
    )


def _frame(pose: list[Vec3], ends: tuple[int, int, int]) -> mesh.PlayerFrame:
    lo = [0, ends[0], ends[1]]
    parts: list[list[mesh.PlayerOp]] = [
        [geom_player._long(v) for v in pose[lo[q] : ends[q]]] for q in range(3)
    ]
    return mesh.PlayerFrame((0, 0), (0, 0), parts)


# ---- review strip -----------------------------------------------------------------

TILE = 112  # pixels per action in the strip


def strip(s: PlayerModel, out: Path) -> list[str]:
    """Draw one frame (a quarter of the way in) of every animated action, and
    the rest pose, side by side into the PNG ``out``: a software render from
    the player's front left, faces coloured from the skin at their UV centres.
    Returns the actions in drawing order."""
    from indigo import png

    names = anim_names()
    shown = [("rest", s.poses[s.frames[0][0]])]
    shown += [
        (names[k], s.poses[ids[len(ids) // 4]])
        for k, ids in enumerate(s.frames)
        if names[k] not in s.missing
    ]
    w, h = TILE * len(shown), TILE
    px = [(40, 44, 52)] * (w * h)
    zbuf = [float("inf")] * (w * h)
    yaw, pitch = 0.6, 0.35  # seen from the front left, a little above
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    for tile, (_, verts) in enumerate(shown):
        proj = []
        for x, y, z in verts:
            # turn about z (yaw), then tip towards the viewer (pitch); view along +x
            x1, y1 = x * cy - y * sy, x * sy + y * cy
            depth, up = x1 * cp + z * sp, z * cp - x1 * sp
            proj.append(
                (tile * TILE + TILE / 2 - y1 * TILE / 1100, TILE / 2 - up * TILE / 1100, -depth)
            )
        for f in s.faces:
            a, b, c = (proj[i] for i in f.verts)
            color = _face_color(s, f)
            _fill(px, zbuf, w, h, a, b, c, color)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png.encode(w, h, px))
    return [n for n, _ in shown]


def _face_color(s: PlayerModel, f: mesh.Face) -> tuple[int, int, int]:
    if s.texture is None or f.texture is None:
        return 150, 80, 210
    us = [uv[0] for uv in f.texture.uvs[:3]]
    vs = [uv[1] for uv in f.texture.uvs[:3]]
    u, v = sum(us) // 3, sum(vs) // 3
    return s.texture.pixels[v * s.texture.w + u]


def _fill(px, zbuf, w, h, a, b, c, color) -> None:
    """A flat triangle with a depth test (painter-free), shaded by its slope."""
    (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = a, b, c
    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if abs(area) < 1e-9:
        return
    shade = 0.6 + 0.4 * min(1.0, abs(area) / 60)
    col = tuple(min(255, int(ch * shade)) for ch in color)
    lo_x, hi_x = max(0, int(min(x0, x1, x2))), min(w - 1, int(max(x0, x1, x2)) + 1)
    lo_y, hi_y = max(0, int(min(y0, y1, y2))), min(h - 1, int(max(y0, y1, y2)) + 1)
    for py in range(lo_y, hi_y + 1):
        for qx in range(lo_x, hi_x + 1):
            l1 = ((x2 - qx) * (y0 - py) - (x0 - qx) * (y2 - py)) / area
            l2 = ((x0 - qx) * (y1 - py) - (x1 - qx) * (y0 - py)) / area
            l0 = 1 - l1 - l2
            if l0 < 0 or l1 < 0 or l2 < 0:
                continue
            z = l0 * z0 + l1 * z1 + l2 * z2
            k = py * w + qx
            if z < zbuf[k]:
                zbuf[k] = z
                px[k] = col
