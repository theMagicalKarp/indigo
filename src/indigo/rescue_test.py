"""rescue: wisp statues' state blocks and cutscenes, imported and built."""

import math
import struct
from dataclasses import replace

import pytest

from indigo import dragon, level, model, model_assets, rescue
from indigo.binio import SECTOR, FormatError, pad_to
from indigo.geom import textures as geom_textures
from indigo.gltf_import import ORIGIN, SCALE, import_gltf
from indigo.gltf_import_test import chest_doc

STATUE, SHARD = 0xFA, 0xFB


def _state(lvl, k: int) -> tuple[int, ...]:
    return struct.unpack_from("<21i", lvl.heap, lvl.actors[k].state)


def test_look_aims_like_the_engine() -> None:
    assert rescue.look((0, 0, 0), (100, 0, 0)) == (0, 0, 0)
    assert rescue.look((0, 0, 0), (0, 100, 0))[2] == 0x400  # yaw 0x400 along +y
    assert rescue.look((0, 0, 100), (100, 0, 0))[1] == 0x200  # 45 degrees down: positive


def test_statue_sweeps_the_player_in_front_and_the_wisp_turns_to_them() -> None:
    s = rescue.statue((1000, 2000, 300), facing=0x40, cutscene=2, banner=5)
    assert s.orbit_yaw == s.wisp_yaw == 0x400 and s.orbit_radius == rescue.ORBIT_RADIUS
    words = struct.unpack("<21i", s.state())
    assert len(s.state()) == rescue.STATE_BYTES
    assert words[6:10] == (2, 0x40, rescue.NONE, rescue.NONE)  # cutscene, facing, no partner/reward
    assert words[14:17] == (5, rescue.VOICE_RATE, rescue.SPEECH_TICK)
    # the camera settles off to the side, behind the player, looking down a little
    assert s.cam_pos[1] > 2000 + rescue.ORBIT_RADIUS and s.cam_pos[2] > 300
    assert 0 < s.cam_euler[1] < 0x400


def test_default_camera_path_starts_where_the_sweep_left_it() -> None:
    s = rescue.statue((0, 0, 0), facing=0, cutscene=0)
    keys = rescue.camera_path((0, 0, 0), 0, 2.0)
    assert len(keys) == 2 * rescue.KEYS_PER_SECOND
    assert keys[0].pos == s.cam_pos and (keys[0].roll, keys[0].pitch, keys[0].yaw) == s.cam_euler


def test_statue_imports_with_a_cutscene_and_builds_its_chunk() -> None:
    imp = import_gltf(chest_doc(Statue={"type": STATUE}).gltf())
    lvl = imp.level
    words = _state(lvl, 0)
    assert words[6] == 0 and words[9] == rescue.NONE  # chunk 0, no reward
    assert {STATUE, SHARD} <= set(lvl.models) and len(lvl.rescues) == 1
    (r,) = lvl.rescues
    assert len(r.camera) >= 3 * rescue.KEYS_PER_SECOND
    built = lvl.build().slot
    slot = level.decode(level.encode(built))
    (chunk,) = slot.dragon_chunks
    assert chunk.camera == r.camera and chunk.samples == r.voice
    # the stand-in plays the player's idle once, with no collision
    mirror = chunk.mirror
    assert isinstance(mirror, model.Model)
    (anim,) = [b for b in mirror.blocks if isinstance(b, model.ActorAnim)]
    assert len(mirror.anims) == 1 and mirror.collision == [None] * 8
    assert len(anim.frames) > 2
    # the cutscene streams in over the chunk's start: the statue's model (then
    # its shards') comes last, after room for the whole cutscene
    ext = built.data_ext
    slots = [built.data_ext.models[k].mesh_slot for k in ext.file_order]
    assert slots[-2:] == [STATUE, SHARD]
    at = ext.leading_zeros + sum(
        len(level.encode_streamed(ext.models[k])) for k in ext.file_order[:-2]
    )
    assert at >= len(pad_to(dragon.encode(chunk), SECTOR))


def test_statue_without_a_cutscene() -> None:
    lvl = import_gltf(chest_doc(Statue={"type": STATUE, "cutscene": False}).gltf()).level
    assert _state(lvl, 0)[6] == _state(lvl, 0)[9] == rescue.NONE and not lvl.rescues
    assert not lvl.build().slot.dragon_chunks
    doc = chest_doc(Statue={"type": STATUE, "cutscene": False, "wisp": "actors/wisp"})
    with pytest.raises(FormatError, match="wisp without a cutscene"):
        import_gltf(doc.gltf())


def test_statue_needs_a_host_that_runs_it() -> None:
    with pytest.raises(FormatError, match="does not run a wisp statue"):
        import_gltf(chest_doc(15, Statue={"type": STATUE}).gltf())


def test_cutscene_camera_follows_an_animated_empty() -> None:
    doc = chest_doc(Statue={"type": STATUE, "camera": "Cam"})
    turn = [0, math.sin(math.pi / 4), 0, math.cos(math.pi / 4)]  # +X turned to world +y
    cam = doc.node(name="Cam", rotation=turn)
    times = doc.acc("SCALAR", [0.0, 1.0])
    path = doc.acc("VEC3", [(0, 1, 0), (0, 1, -2)])  # 1 m up, moving 2 m along world +y
    doc.d["animations"] = [
        {
            "name": "Fly",
            "samplers": [{"input": times, "output": path}],
            "channels": [{"sampler": 0, "target": {"node": cam, "path": "translation"}}],
        }
    ]
    (r,) = import_gltf(doc.gltf()).level.rescues
    assert len(r.camera) == rescue.KEYS_PER_SECOND + 1
    ox, oy, oz = ORIGIN
    first, last = r.camera[0], r.camera[-1]
    assert first.pos == (ox, oy, oz + SCALE) and last.pos == (ox, oy + 2 * SCALE, oz + SCALE)
    assert (first.roll, first.pitch, first.yaw) == (0, 0, 0x400)
    with pytest.raises(FormatError, match="no action moving it"):
        doc.d["animations"] = []
        import_gltf(doc.gltf())


def test_at_most_six_cutscenes() -> None:
    statues: dict[str, dict] = {f"S{k}": {"type": STATUE} for k in range(7)}
    with pytest.raises(FormatError, match="at most 6 wisp cutscenes"):
        import_gltf(chest_doc(11, **statues).gltf())


def test_hosts_that_rewrite_a_statues_cutscene() -> None:
    assert rescue.played(10, 1) == {1, 2} and rescue.played(10, 0) == {0}
    assert rescue.played(60, rescue.NONE) == {1} and rescue.played(60, 0) == {0, 1}
    assert rescue.played(11, 1) == {1} and rescue.played(11, rescue.NONE) == set()
    # level 10's second statue plays the third cutscene once level 11 has been left
    two = {f"S{k}": {"type": STATUE} for k in range(2)}
    with pytest.raises(FormatError, match="plays wisp cutscene 2 .* cutscene 1, but has 2"):
        import_gltf(chest_doc(10, **two).gltf()).level.build()
    import_gltf(chest_doc(10, **two, S2={"type": STATUE}).gltf()).level.build()
    # level 60 plays the second at every statue once level 63 has been left
    bare = {"type": STATUE, "cutscene": False}
    with pytest.raises(FormatError, match="plays wisp cutscene 1 .* none, but has 0"):
        import_gltf(chest_doc(60, S=bare).gltf()).level.build()
    import_gltf(chest_doc(60, **two).gltf()).level.build()


def test_banner_names_one_of_the_hosts() -> None:
    for banner in (-1, rescue.BANNERS):
        with pytest.raises(FormatError, match=f"banner {banner} not in 0..78"):
            import_gltf(chest_doc(Statue={"type": STATUE, "banner": banner}).gltf())


def test_statue_state_set_by_hand_must_be_whole() -> None:
    with pytest.raises(FormatError, match="state is 1 bytes; a wisp statue needs 0x54"):
        import_gltf(chest_doc(Statue={"type": STATUE, "state": "00"}).gltf())


def test_statues_sharing_a_textured_wisp_pack_it_once(monkeypatch: pytest.MonkeyPatch) -> None:
    lvl = import_gltf(chest_doc(S0={"type": STATUE}, S1={"type": STATUE}).gltf()).level
    img = geom_textures.Image(32, 32, [(255, 0, 0)] * 32 * 32)
    lvl.rescues = [replace(r, texture=img) for r in lvl.rescues]
    pack = geom_textures.pack
    bigs: list[int] = []

    def spy(small, big, **kw):
        bigs.append(sum(b is img for b in big))
        return pack(small, big, **kw)

    monkeypatch.setattr(geom_textures, "pack", spy)
    lvl.build()
    assert bigs == [1]


def test_wisp_bakes_at_the_cutscene_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    load = model_assets.load
    monkeypatch.setattr(
        model_assets, "load", lambda name: (lambda g, s: (g, replace(s, fps=30.0)))(*load(name))
    )
    with pytest.raises(FormatError, match="bakes at 30 fps; a cutscene plays 15"):
        import_gltf(chest_doc(Statue={"type": STATUE}).gltf())
