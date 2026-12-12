"""Crude actor models.

``box_actor`` makes an animated actor model (``model.Model``): a box per
frame, squashing through each animation, with one hittable collision sphere.

``octahedron`` makes a simple model (``model.SimpleModel``, drawn by
``RasterizeSpritePrimQueue``): six signed-byte vertices, eight gouraud
triangles (a triangle repeats its last vertex index), one colour. Models
whose original carries per-vertex normals get the vertex directions as
normals.
"""

from __future__ import annotations

import math

from indigo import mesh
from indigo.binio import expect
from indigo.model import (
    ActorAnim,
    ActorFrame,
    ActorVerts,
    AnimFields,
    CollisionRef,
    ColorList,
    FaceList,
    Model,
    SimpleFace,
    SimpleModel,
)

Rgb = tuple[int, int, int]

# +x, -x, +y, -y, +z, -z; wound as the disc's simple models (the gems)
_OCTA_TRIS = (
    (0, 4, 2), (2, 4, 1), (1, 4, 3), (3, 4, 0),
    (2, 5, 0), (1, 5, 2), (3, 5, 1), (0, 5, 3),
)  # fmt: skip


def octahedron(radius: int, color: Rgb, shadow: int = 0, normals: bool = False) -> SimpleModel:
    expect(0 < radius < 128, f"simple-model radius {radius} must fit a signed byte")
    r = radius
    verts = [(r, 0, 0), (-r, 0, 0), (0, r, 0), (0, -r, 0), (0, 0, r), (0, 0, -r)]
    faces = [SimpleFace((a, b, c, c), colors=(0, 0, 0, 0)) for a, b, c in _OCTA_TRIS]
    unit = [tuple(100 * (c > 0) - 100 * (c < 0) for c in v) for v in verts]
    return SimpleModel(
        shadow,
        verts,
        [(*color, 0)],
        faces,
        [(x, y, z) for x, y, z in unit] if normals else None,
    )


def _full(x: int, y: int, z: int) -> mesh.FullVertex:
    """A full-word actor vertex: x's low bit is y's sign bit and y's low bit is
    z's sign bit (the packed fields overlap), so those low bits follow the signs."""
    y = y & ~1 | int(z < 0)
    x = x & ~1 | int(y < 0)
    return mesh.FullVertex(x, y, z)


# box corners (+-x, +-y, bottom / top) and its six faces, counter-clockwise seen
# from outside, in strip order (0, 1, 3, 2)
_BOX_FACES = (
    (0, 1, 3, 2), (4, 6, 5, 7),  # bottom, top
    (0, 4, 1, 5), (1, 5, 3, 7), (3, 7, 2, 6), (2, 6, 0, 4),  # sides
)  # fmt: skip


def box_actor(
    frames: list[int],
    half: tuple[int, int, int],
    colors: tuple[Rgb, Rgb],
    hit_radius: int,
    bob: int = 0,
) -> Model:
    """An animated actor model: a box ``2 * half`` model units across (x, y)
    and ``half[2]`` tall, standing on its origin (model z grows downwards),
    with one animation per entry of ``frames`` (that many frames, the box
    squashing by up to ``bob`` units through each), and one hittable collision
    sphere of ``hit_radius`` world units round its origin."""
    hx, hy, hz = half
    faces = FaceList([mesh.Face(q, (k % 2, k % 2, k % 2, k % 2)) for k, q in enumerate(_BOX_FACES)])
    color_list = ColorList([(*colors[0], 0), (*colors[1], 0)])
    blocks: list = [faces, color_list]
    anims: list[int | None] = []
    for n in frames:
        expect(n > 0, "an animation needs a frame")
        refs = []
        for f in range(n):
            squash = round(bob * (1 - math.cos(2 * math.pi * f / n)) / 2)
            top = -(hz - squash)
            verts = [_full(x, y, z) for z in (0, top) for y in (-hy, hy) for x in (-hx, hx)]
            blocks.append(ActorVerts(list(verts)))
            refs.append(ActorFrame(len(blocks) - 1, shadow=16, collision=4))
        fields = AnimFields(
            2, scale=1, short_shift=2, radius=max(half) // 8, verts_near=8, verts_far=8,
            depth_scale=1, progress_per_tick=0x20,
        )  # fmt: skip
        blocks.append(ActorAnim(fields, 0, 1, frames=refs))
        anims.append(len(blocks) - 1)
    shape = mesh.CollisionShape(mesh.SHAPE_SPHERE, hit_radius, mesh.SHAPE_LAST)
    blocks.append(mesh.CollisionModel(hit_radius, [shape]))
    collision: list[CollisionRef | None] = [CollisionRef(len(blocks) - 1)] + [None] * 7
    sounds = bytes(range(16))
    return Model(sounds, collision, anims, 0, blocks)
