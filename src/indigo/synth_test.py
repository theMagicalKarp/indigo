"""Synthetic inputs shared by the tests: a fake PS-X EXE and one sample of each
WAD format structure. No game data: everything here is built by hand."""

import struct

from indigo import (
    archive,
    bundle,
    collision,
    dragon,
    mesh,
    model,
    sample_bank,
    sky,
    textures,
    world_chunks,
    world_tables,
)
from indigo.binio import SECTOR
from indigo.geom import player as geom_player

T_ADDR = 0x80010000


def fake_exe(frames: list[int] | None = None) -> bytes:
    """A PS-X EXE: the header and one sector of zeros, or (``frames``) only the
    player-animation descriptor table."""
    body = bytearray(SECTOR)
    if frames is not None:
        at = geom_player.DESC_ADDR - T_ADDR
        body = bytearray(at + 4 * geom_player.ANIM_COUNT)
        for k, n in enumerate(frames):
            body[at + 4 * k + geom_player.DESC_FRAMES] = n
    head = bytearray(SECTOR)
    head[:8] = b"PS-X EXE"
    struct.pack_into("<II", head, 0x18, T_ADDR, len(body))
    return bytes(head + body)


def fake_ram(frames: list[int]) -> bytes:
    """A main RAM dump whose only content is the player-animation descriptor table."""
    ram = bytearray(0x200000)
    at = geom_player.DESC_ADDR & 0x1FFFFF
    for k, n in enumerate(frames):
        ram[at + 4 * k + geom_player.DESC_FRAMES] = n
    return bytes(ram)


FRAMES = [3 + k % 7 for k in range(geom_player.ANIM_COUNT)]
EXE = fake_exe()


def sample_floor() -> collision.Collision:
    """Two triangles making a 512x512 floor quad at z=256, plus a ramp with no ground code."""
    a, b, c, d = (0, 0, 256), (512, 0, 256), (512, 512, 256), (0, 512, 256)
    tris = [
        collision.CollisionTri((a, b, c), vis_zone=1, ground_code=3),
        collision.CollisionTri((a, c, d), vis_zone=1, ground_code=0),
        collision.CollisionTri(((0, 0, 0), (16, 0, 32), (0, 16, 4080)), flags=1),
    ]
    grid: collision.Grid = [[[[2, 1, 0], None], None], None, [None, [None, None, [1]]]]
    return collision.Collision(tris, grid)


def sample_texture() -> textures.WorldTexture:
    pair = textures.UvPair(0xE0, 0x20, 0x1420, 0xFF, 0x20, 0x801E)
    return textures.WorldTexture([pair] * textures.LOD_PAIRS, [pair] * textures.DETAIL_PAIRS)


def sample_sky() -> sky.Sky:
    ch = sky.SkyChunk(
        (-100, 200, -300),
        0x7FFF,
        (-1000, 2000, -3000),
        [(0, 0, 0), (2047, 2047, 1023), (5, 6, 7)],
        [(255, 0, 0), (0, 255, 0)],
        [sky.SkyFace((0, 1, 2), (0, 1, 1)), sky.SkyFace((2, 1, 0), (1, 1, 1))],
    )
    return sky.Sky(0x00443322, [ch, sky.SkyChunk((0, 0, 0), 0, (0, 0, 0))])


def sample_bundle() -> bundle.WorldBundle:
    portal = bundle.Portal([(1, 2, 3), (-4, 5, 6)], (0, 0x1000, 0), -1, 40, 14, sky.Sky(0x123456))
    return bundle.WorldBundle(
        [sample_texture()],
        [sample_chunk()],
        sample_floor(),
        sample_sky(),
        sample_vis_zones(),
        [world_tables.TriggerRegion(6, [14, 0]), world_tables.TriggerRegion(4)],
        [world_tables.EmitTexture(3, [(0x1234, 0x5678)])],
        sample_sound_bank(),
        [portal],
    )


def _adpcm(blocks: int, end_flags: int) -> bytes:
    body = b"".join(bytes([0x12, 0]) + bytes(range(14)) for _ in range(blocks - 1))
    return body + bytes([0x12, end_flags]) + bytes(14)


def sample_sound_bank() -> sample_bank.SampleBank:
    one_shot = _adpcm(3, 1) + bytes([0, 7]) + bytes(14)
    looping = _adpcm(2, 3)
    entries = [
        sample_bank.SampleEntry(0, 0, 0x3FFF, 0x1000, 0, 0, 0),
        sample_bank.SampleEntry(1, 1, 0x2000, 0x800, 4, 0x20, 2),
        sample_bank.SampleEntry(0, 0, -1, 0x1000, 0, 0, 1),
    ]
    return sample_bank.SampleBank(bytes(range(256)), entries, [one_shot, looping])


def sample_vis_zones() -> world_tables.VisZones:
    return world_tables.VisZones([b"\x00\x01\x02", b"", b"\x05"], [b"\x00", b"\x01\x02", b""])


def sample_chunk() -> world_chunks.WorldChunk:
    quad = world_chunks.LodFace((0, 1, 2, 3), (0, 0, 1, 1), depth_bias=3, flags=4, mode=0x4)
    tri = world_chunks.LodFace((3, 2, 1), (1, 1, 0))
    lod = world_chunks.LodMesh(
        [(0, 0, 0), (32, 0, 0), (32, 32, 0), (0, 32, 1023)], [(255, 0, 0), (0, 0, 255)], [quad, tri]
    )
    dquad = world_chunks.DetailFace((0, 1, 2, 3), (0, 1, 1, 0), texture=5, rotation=2, flags=0x2)
    dtri = world_chunks.DetailFace(
        (2, 1, 0), (0, 0, 1), texture=0x80, alt_texture=-1, tex_aux=0x3FFF, flags=0x38, aux=0xABCDEF
    )
    detail = world_chunks.DetailMesh(
        lod.verts, [(1, 2, 3), (4, 5, 6)], [(7, 8, 9), (0, 0, 0)], [dquad, dtri]
    )
    return world_chunks.WorldChunk(
        (100, 200, 300), 0x1FFF, 5, (1000, 2000, 3000), 0x40, lod, detail
    )


# ---- actor models ------------------------------------------------------------


def _faces() -> list[mesh.Face]:
    tex = mesh.FaceTexture(0x1234, 0x9ABC, ((0x78, 0x56), (0xF0, 0xDE), (0x0C, 0x0D), (0x0E, 0x0F)))
    return [
        mesh.Face((0, 1, 2), (0, 1, 0), mesh.FACE_BIT0, depth_bias=-2, translucent=True),
        mesh.Face((3, 2, 1, 0), (1, 1, 0, 0), mesh.FACE_TEXTURED, texture=tex, aux=0x3),
        mesh.Face((4,), (1,), mesh.FACE_SPRITE | mesh.FACE_TEXTURED, texture=tex, size=(40, 9)),
        mesh.Face((0, 2, 4), (0, 0, 1), mesh.FACE_HIDDEN | mesh.FACE_SPRITE),
    ]


def sample_actor_model() -> model.Model:
    colors = [(255, 0, 0, 0xFF), (0, 128, 255, 0)]
    verts = [
        mesh.FullVertex(-100, 50, 30),
        mesh.DeltaVertex(-16, 15, 0),
        mesh.DeltaVertex(1, 2, 3),
        mesh.FullVertex(1023, -1023, -1),
        mesh.DeltaVertex(0, 0, -1),
    ]
    fields = model.AnimFields(2, scale=1, short_shift=2, radius=9, verts_near=5, verts_far=3)
    frames = [
        model.ActorFrame(5, None, sound=-1, shadow=7, collision=1),
        model.ActorFrame(6, 7, sound=2, aux=3),
        model.ActorFrame(5),
    ]
    blocks: list[model.Block] = [
        model.ActorAnim(fields, 2, 3, 10, 4, frames),
        model.ActorAnim(model.AnimFields(2, verts_near=5), 2, 3, None, None, frames[:1]),
        model.FaceList(_faces()),
        model.ColorList(colors),
        model.ColorList(colors[::-1]),
        model.ActorVerts(verts),
        model.ActorVerts(verts[:3] + [mesh.FullVertex(0, 0, 0), mesh.FullVertex(2, 4, 6)]),
        model.FacePatches([mesh.FacePatch(8, [1, 2]), mesh.FacePatch(0x30, [], aux=5)]),
        mesh.CollisionModel(0x3A3, mesh_verts=4, tris=[(0, 1, 2), (2, 3, 4)]),
        mesh.CollisionModel(
            0x500,
            [
                mesh.CollisionShape(mesh.SHAPE_SPHERE, 0x200, mesh.SHAPE_PASS_THROUGH, [], 1),
                mesh.CollisionShape(mesh.SHAPE_CAPSULE, 0x100, 0, [0x3000000, 3, 0x200], 0),
            ],
        ),
        model.FaceList(_faces()[:1]),
    ]
    coll = [model.CollisionRef(9), model.CollisionRef(8, hittable=False), None] + [None] * 5
    return model.Model(bytes(range(16)), coll, [0, None, 1], 2, blocks)


def sample_simple_model() -> model.SimpleModel:
    return model.SimpleModel(
        0x36,
        [(-128, 0, 127), (1, 2, 3), (4, 5, 6)],
        [(1, 2, 3, 0xFF)],
        [
            model.SimpleFace((0, 1, 2, 2), 0, (0, 0, 0, 0), depth_bias=2),
            model.SimpleFace((2, 1, 0, 0), 1, normal=(-5, 0, 127), aux=0x1E),
        ],
        normals=[(0, 0, 127), (0, 127, 0), (-127, 0, 0)],
    )


def _player_frame(shift: int) -> mesh.PlayerFrame:
    parts: list[list[mesh.PlayerOp]] = [
        [mesh.DictOp(5), mesh.ShortOp(1, 32, 3), mesh.LongOp(-1024, 895, -512), mesh.DictOp(0)],
        [mesh.LongOp(2 * shift, 0, 0), mesh.DictOp(127)],
        [mesh.ShortOp(0, 0, 0)],
    ]
    return mesh.PlayerFrame((0x4425253C, shift), (0x0B4003DC, 0xE71FF38F), parts)


def _player_fields() -> model.AnimFields:
    return model.AnimFields(2, is_player=1, verts_near=4, verts_far=6, pad2=7, depth_scale=1)


def sample_player_model() -> model.Model:
    base = [(1, -2, 3), (1023, -1024, 511), (0, 0, -512)] + [(0, 0, 0)] * 4
    anim = model.PlayerAnim(
        _player_fields(),
        1,
        2,
        3,
        [model.PlayerFrameRef(4, 0xFF), model.PlayerFrameRef(5, 3), model.PlayerFrameRef(4)],
    )
    blocks: list[model.Block] = [
        anim,
        model.FaceList(_faces()[:2]),
        model.ColorList([(9, 9, 9, 0xFF)] * 2),
        model.BaseVectors(base),
        _player_frame(1),
        _player_frame(2),
        model.FaceList(_faces()[:1]),  # unreferenced tail: faces + colours
        model.ColorList([(1, 1, 1, 0xFF)]),
    ]
    return model.Model(b"\xff" * 16, [None] * 8, [None, 0, None], 1, blocks)


def sample_player_stream() -> model.PlayerAnimStream:
    anim = model.StreamedPlayerAnim(
        3,
        _player_fields(),
        0,
        0x1CF0,
        [(0, 0, 0)] * 7,
        [model.PlayerFrameRef(1, 0xFF), model.PlayerFrameRef(0, 0x12)],
        [_player_frame(0), _player_frame(3)],
    )
    return model.PlayerAnimStream([anim, anim])


# ---- runtime archive + dragon chunks -------------------------------------------


def sample_archive() -> archive.Archive:
    head = archive.AnimHead(1, 0, 2, 3)
    steps4 = [archive.Step(4, 1, 0, 7), archive.Step(2, 0, 1, -3)]
    steps8 = [
        archive.Step(0, 1, 1, delay=5, blend=0, key_a=0),
        archive.Step(2, 0, 0, delay=1, blend=8, key_a=0, key_b=1, pad=9),
    ]
    tri = ((16, 32, 48), (32, 0, 64), (0, 48, 80))
    sunk = ((16, 32, 80), (32, 0, 48), (0, 48, 64))  # a morph key's corner 0 need not be lowest
    anims: dict[str, list[archive.WorldAnim]] = {
        "texture_frames": [archive.TextureFrames(head, 12, [archive.Step(4, 1, 0, 200)])],
        "uv_cycles": [archive.UvCycle(head, 3, 0x40, steps4), archive.UvCycle(head, 4, 0)],
        "detail_verts": [archive.MeshKeyframes(head, 7, steps8, [[(1, 2, 3)], [(2047, 0, 1023)]])],
        "lod_colors": [
            archive.MeshKeyframes(head, 9, steps8, [[(1, 2, 3, 0), (4, 5, 6, 0xFF)]] * 2)
        ],
        "collision_morphs": [archive.CollisionMorph(head, 40, steps8, [[(tri, 0)], [(sunk, 0)]])],
    }
    actors = [
        archive.Actor(0x55, (1000, -2000, 3000), 0, flags=1, ground_code=-1, floor_offset=-4),
        archive.Actor(0x1E5, (0, 0, 0), 8, bytes_={"mode": 0x7F, "rot_z": 0x40, "scale": 0x20}),
        archive.Actor(0x1E5, (5, 6, 7), 12),  # state at the heap's end
    ]
    heap = archive.StateHeap(bytes([1, 2, 3, 4]) + (4).to_bytes(4, "little") + bytes(4), [4], [1])
    return archive.Archive(
        archive.Spawn((100, 200, 300), 0x80, (1, 2, 3)),
        archive.TexWords((1, 2, 3, 4), (5, 6), [(k, k + 1) for k in range(10)], (7, 8), (9, 10)),
        anims,
        actors,
        0x100,
        heap,
        [[0, 2], [1]],
        [0, 1, 1],
        [archive.DemoFrame(0x1234, 0x7F, 0x80), archive.DemoFrame(0, 0, 1)],
    )


def sample_dragon() -> dragon.DragonRescue:
    return dragon.DragonRescue(
        bytes(range(32)),
        sample_simple_model(),
        sample_actor_model(),
        [dragon.CamKey((1, 2, 3), 4, 5, 6), dragon.CamKey((-1, -2, -3), 0, 0, 0x800)],
    )
