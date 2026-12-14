"""Wisp rescues: a wisp statue's state block and the cutscene it plays.

Touching a statue (``ACTOR_TYPE_DRAGON_STATUE``) frees its wisp. With no
cutscene (``cutsceneId == reward == -1``) the rescue is counted and the
statue vanishes. Otherwise ``BeginDragonRescue`` sweeps the player round the
statue to ``orbitYaw`` / ``orbitRadius`` while the camera eases to
``camPos`` / ``camEuler``, then streams the level's dragon chunk
``cutsceneId`` (``dragon.DragonRescue``): the statue bursts, the freed
wisp (the chunk's first model, ``ACTOR_TYPE_RESCUED_DRAGON``) grows in its
place and turns to ``dragonYaw``, and the camera follows the chunk's path,
one key per two ticks, while the wisp and the player's stand-in (the
second model, ``ACTOR_TYPE_RESCUE_SPYRO``) play their first animation once
and the voice sample plays from tick ``speechFrame``. X skips it.

Angles are the engine's 12-bit ones: yaw 0 along +x, 0x400 along +y; a
camera's pitch is positive looking down.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, replace

from indigo import dragon, mesh, model
from indigo.geom import samples as geom_samples

Vec3 = tuple[int, int, int]

NONE = -1  # cutsceneId / reward / partner: none
STATE_BYTES = 0x54  # sizeof(DragonStatueState)
VOICE_RATE = 11025  # speechRate: the sample plays at its own pitch
KEYS_PER_SECOND = 30  # a camera key per two 60 Hz ticks
ORBIT_RADIUS = 0x900  # where the player stands, from the statue's centre
SPEECH_TICK = 0x10
LOOK_RAISE = 0x180  # the camera looks this far above the statue's origin
BANNERS = 79  # g_apDragonNames: the names a banner can show
FPS = 15  # a cutscene model's frame is timer / 4 at 60 Hz
CUTSCENE_AT = 0x18  # cutsceneId's offset in the state block


def played(level_id: int, cutscene: int) -> set[int]:
    """The cutscenes a statue with ``cutscene`` may play in host level
    ``level_id``: ``BeginDragonRescue`` turns level 10's cutscene 1 into 2
    once any of levels 11..13 or 15 has been left, and level 60's every
    statue (one without a cutscene too) into 1 once level 63 has been."""
    ids = {cutscene}
    if level_id == 10 and cutscene == 1:
        ids.add(2)
    if level_id == 60:
        ids.add(1)
    return ids - {NONE}


def angle(x: float, y: float) -> int:
    """``ArcTan2(x, y, ATAN_ANGLE12)``: the vector's angle, 12-bit."""
    return round(math.atan2(y, x) * 0x800 / math.pi) & 0xFFF


def look(cam: tuple[float, float, float], at: tuple[float, float, float]) -> tuple[int, int, int]:
    """The camera's (roll, pitch, yaw) looking from ``cam`` at ``at``, as
    ``DragonRescue_Update`` aims it."""
    dx, dy, dz = (a - c for a, c in zip(at, cam, strict=True))
    return 0, angle(math.hypot(dx, dy), -dz), angle(dx, dy)


def _polar(centre: Vec3, yaw: float, dist: float, dz: float = 0) -> tuple[float, float, float]:
    a = yaw * math.pi / 0x800
    return centre[0] + math.cos(a) * dist, centre[1] + math.sin(a) * dist, centre[2] + dz


@dataclass(frozen=True)
class Statue:
    """A statue's ``DragonStatueState`` fields (``actor_states.h``)."""

    cam_pos: Vec3
    cam_euler: tuple[int, int, int]
    cutscene: int  # dragon chunk index, NONE: count the rescue at once
    facing: int  # 8-bit heading the player respawns facing
    orbit_yaw: int
    orbit_radius: int
    wisp_yaw: int  # dragonYaw
    banner: int  # dragonName: g_apDragonNames index
    speech_rate: int = VOICE_RATE
    speech_tick: int = SPEECH_TICK
    no_skip: bool = False

    def state(self) -> bytes:
        return struct.pack(
            "<21i",
            *self.cam_pos,
            *self.cam_euler,
            self.cutscene,
            self.facing,
            NONE,  # partner: no checkpoint
            NONE,  # reward
            self.orbit_yaw,
            self.orbit_radius,
            self.wisp_yaw,
            int(self.no_skip),
            self.banner,
            self.speech_rate,
            self.speech_tick,
            0, 0, 0, 0,  # idle clock and rest pose (STATUE_INIT fills them)
        )  # fmt: skip


def statue(pos: Vec3, facing: int, cutscene: int, banner: int = 0) -> Statue:
    """A statue at ``pos`` facing the 8-bit ``facing``: the player ends the
    sweep ``ORBIT_RADIUS`` in front of it, the freed wisp turns to them,
    and the camera settles off the player's left shoulder looking between
    the two."""
    yaw = (facing << 4) & 0xFFF
    cam = _cam_at(pos, yaw, 0)
    return Statue(
        _round(cam),
        look(cam, _focus(pos, yaw)),
        cutscene,
        facing,
        yaw,
        ORBIT_RADIUS,
        yaw,
        banner,
    )


def _focus(pos: Vec3, yaw: int) -> tuple[float, float, float]:
    """Between the statue and the player, a little above the statue's origin."""
    return _polar(pos, yaw, ORBIT_RADIUS / 2, LOOK_RAISE)


def _cam_at(pos: Vec3, yaw: int, t: float) -> tuple[float, float, float]:
    """The default camera, ``t`` (0..1) of the way through its path: it starts
    off the player's left, behind them, and swings round in front of the
    wisp while pulling back and rising."""
    swing = 0x200 + 0x380 * t  # its bearing from the statue, off the player's
    dist = ORBIT_RADIUS + 0x900 + 0x400 * t
    return _polar(pos, yaw + swing, dist, 0x280 + 0x200 * t)


def camera_path(pos: Vec3, facing: int, seconds: float) -> list[dragon.CamKey]:
    """The default path: ``seconds`` of the swing ``_cam_at`` describes,
    eased in and out, looking at the wisp throughout."""
    yaw = (facing << 4) & 0xFFF
    n = max(2, round(seconds * KEYS_PER_SECOND))
    keys = []
    for k in range(n):
        t = (1 - math.cos(math.pi * k / (n - 1))) / 2
        cam = _cam_at(pos, yaw, t)
        at = _focus(pos, yaw)
        at = (at[0], at[1], at[2] + 0x100 * t)
        keys.append(dragon.CamKey(_round(cam), *look(cam, at)))
    return keys


def camera_keys(
    poses: list[tuple[tuple[float, float, float], tuple[float, float, float]]],
) -> list[dragon.CamKey]:
    """A path from sampled (position, view direction) pairs, world units."""
    out = []
    for p, d in poses:
        out.append(dragon.CamKey(_round(p), *look(p, (p[0] + d[0], p[1] + d[1], p[2] + d[2]))))
    return out


def _round(p: tuple[float, float, float]) -> Vec3:
    return round(p[0]), round(p[1]), round(p[2])


def voice(seconds: float = 1.6) -> bytes:
    """The wisp's line: a rising three-note chime (SPU ADPCM at VOICE_RATE)."""
    notes = (392.0, 523.25, 659.25)  # G4 C5 E5
    each = round(seconds * VOICE_RATE / len(notes))
    pcm: list[int] = []
    for f in notes:
        pcm += [
            round(
                6000 * (1 - k / each) ** 1.5
                * (math.sin(2 * math.pi * f * k / VOICE_RATE)
                   + 0.3 * math.sin(4 * math.pi * f * k / VOICE_RATE))
            )
            for k in range(each)
        ]  # fmt: skip
    return geom_samples.adpcm(pcm)


def stand_in(
    faces: list[mesh.Face],
    colors: list[mesh.Rgba],
    poses: list[list[Vec3]],
    texture: tuple[int, int, int, int],
) -> model.Model:
    """The player's stand-in (``ACTOR_TYPE_RESCUE_SPYRO``): an actor model
    playing ``poses`` (the player's, model units: x forward, y left, z up,
    origin at the player's centre) at 15 frames a second. ``faces`` are the
    player's (wound for its renderer, texel UVs of its skin), pointed at
    ``texture`` (clut, tpage, u0, v0)."""
    from indigo.gltf_import import _model, model_shift

    def face(f: mesh.Face) -> mesh.Face:
        a, c, b = f.verts[:3]  # the player winds its triangles the other way
        ca, cc, cb = f.colors[:3]
        tex = f.texture
        if tex is not None:
            clut, tpage, u0, v0 = texture
            ua, uc, ub = ((u0 + u, v0 + v) for u, v in tex.uvs[:3])
            tex = mesh.FaceTexture(clut, tpage, (ua, ub, uc, uc))
        return replace(f, verts=(a, b, c), colors=(ca, cb, cc), texture=tex)

    frames = [[[(float(x), float(y), float(-z)) for x, y, z in pose] for pose in poses]]
    shift = model_shift(frames, "the player's stand-in")
    return _model([face(f) for f in faces], [c[:3] for c in colors], frames, [0], shift, 0)
