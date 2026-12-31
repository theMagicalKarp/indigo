"""Ending cutscenes (``assets/endings/<name>/``) and the credits after them.

What the warlord's fall and the vault's last lift go on to is a scripted
cutscene (``Cutscene_Update``) of its own WAD slot, then the credits
(``Credits_Update``), ten more slots streamed one after another, and then a
hub. A built disc makes them all from one scene:

    scene.gltf    a level scene with no player: still world meshes and a sky,
                  a ``camera`` empty an action moves (looking along its +X),
                  and the cast: every mesh an action moves or poses
    credits.txt   groups of lines, a blank line between them

A cutscene's slot is laid out like a level's (textures and sound, world
bundle, models, archive), but its bundle holds the world textures, chunks and
sky alone, its models are the cast's (mesh slots 1, 2, ...: cutscene actor k
draws with k + 1) and its archive is the ``CutscenePath``: a camera key per
two ticks, and per actor a packed 10:10:10 position (256 units a step) per
keyframe of its model, whose animations count on ``CAST_CHUNK`` frames at a
time. The cast's motion is all in its vertices, round one such position.

A credits page (``CamTrack``) is a world bundle and a camera track; the first
of each ten carries the lines as well (``CredLine``) and the music. The other
nine are one page here, which the WAD's directory names nine times.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from indigo import conventions, dragon, gltf, level, model, sky, textures, world_chunks
from indigo.binio import SECTOR, expect, pack_words, pad_to
from indigo.builder import Level
from indigo.geom import samples as geom_samples
from indigo.geom import textures as geom_textures
from indigo.mesh import Vec3

WARLORD_SLOT, LOOT_SLOT = 5, 6  # WAD slots of cutscenes 2 and 3 (CUTSCENE_GNASTY_ENDING, _LOOT_)
CREDITS_SLOTS = (82, 92)  # their credits' first pages (g_anCreditsPageSectors)
CREDITS_PAGES = 10
WARLORD_HUB, LOOT_HUB = 60, 10  # the levels the credits return to

# the VRAM rows both a cutscene (g_nCutsceneHeaderChunkSize of the warlord's) and a
# credits page upload: the rest keep the level's textures
VRAM_ROWS = 0x180
TICKS_PER_KEY = 2  # a camera key's
KEYS_PER_SECOND = 30
CAST_FPS = 15  # ANIM_RATE_TICKS(2), the baked models': a keyframe every four ticks
CAST_CHUNK = 60  # CUTSCENE_ANIM_FRAMES
CAST_STEP, CAST_FIELD = 0x100, 0x3FF  # a packed position's unit and largest field

LINE_BYTES, LINE_TABLE = 12, 0x2800 - 0xAF0  # sizeof(CredLine); the room its block has
GLYPHS = 100  # the credits' glyph pool: the game quits past it
LINE_CHARS = 28  # across the 512 pixels, 16 to 14 a letter
LINE_TOP, LINE_STEP, GROUP_LINES = 80, 40, 4
LINE_DELAY, GROUP_TICKS, GROUP_GAP = 40, 180, 60  # ticks
MIN_PAGE_KEYS = 450  # the originals': 15 s
MUSIC_RATE = 22050  # the sample pitch 0x800 (the credits' 0x659 plays it slower)


@dataclass
class Cast:
    """A cutscene actor: its model (``CAST_CHUNK`` frames an animation), and
    the world position its vertices are relative to."""

    model: model.Model
    at: Vec3


@dataclass
class Ending:
    level: Level  # the scene; its models 1, 2, ... are the cast's
    camera: list[dragon.CamKey]
    cast: list[Cast] = field(default_factory=list)
    credits: list[list[str]] = field(default_factory=list)  # groups of lines


def load(directory: Path) -> Ending:
    """The ending ``directory`` describes."""
    path = directory / "credits.txt"
    expect(path.is_file(), f"{directory}: no credits.txt (what the credits say)")
    g = gltf.load(directory / "scene.gltf")
    return from_gltf(g, parse_credits(path.read_text(), str(path)), directory)


def parse_credits(text: str, what: str = "credits") -> list[list[str]]:
    """Groups of lines, a blank line between them."""
    groups: list[list[str]] = [[]]
    for line in (ln.strip() for ln in text.splitlines()):
        if line:
            groups[-1].append(line)
        elif groups[-1]:
            groups.append([])
    groups = [g for g in groups if g]
    expect(bool(groups), f"{what}: no lines")
    for g in groups:
        expect(len(g) <= GROUP_LINES, f"{what}: {len(g)} lines from {g[0]!r} on; a group (up to "
               f"a blank line) is at most {GROUP_LINES}")  # fmt: skip
        for line in g:
            expect(line.isascii() and all(c.isalnum() or c in " !,.-:'" for c in line),
                   f"{what}: {line!r}: letters, digits and ! , . - : ' only")  # fmt: skip
            expect(len(line) <= LINE_CHARS, f"{what}: {line!r}: at most {LINE_CHARS} characters")
    for a, b in zip(groups, [*groups[1:], []], strict=True):
        n = sum(len(c.replace(" ", "")) + c.count(":") for c in a + b)
        expect(n <= GLYPHS, f"{what}: {n} letters in the groups from {a[0]!r} on; two groups "
               f"running hold at most {GLYPHS}")  # fmt: skip
    return groups


def from_gltf(g: gltf.Gltf, credits: list[list[str]], base: Path = Path(".")) -> Ending:
    from indigo import gltf_import

    roles = {k: gltf_import.node_role(g.nodes[k]) for k in g.scene_nodes()}
    cameras = [
        k for k in roles
        if g.nodes[k].mesh is None and conventions.base_name(str(g.nodes[k].name)) == "camera"
    ]  # fmt: skip
    expect(len(cameras) == 1, f"{len(cameras)} empties named camera: an ending has one")
    placed = [str(g.nodes[k].name) for k, r in roles.items() if r in ("actor", "gem", "portal")]
    expect(not placed, f"{placed}: an ending runs no actors, gems or portals: animate meshes")
    cast = [k for k, r in roles.items() if g.nodes[k].mesh is not None and _moves(g, k)]
    for k in cast:
        expect(roles[k] is None, f"{g.nodes[k].name!r}: a {roles[k]} mesh cannot move here")
        g.nodes[k].extras[conventions.ROLE.key] = "model"  # not world geometry
    imp = gltf_import.import_gltf(g, base=base, stage=True)
    lvl = imp.level
    lvl.vram_rows = VRAM_ROWS
    expect(lvl.has_sky_chunks, "an ending's scene needs a sky of its own: set "
           f"{conventions.SKY_DOME.key} = true, or model one")  # fmt: skip
    camera = gltf_import.camera_path(imp, "an ending", str(g.nodes[cameras[0]].name))
    out = Ending(lvl, camera, credits=credits)
    seconds = len(camera) / KEYS_PER_SECOND
    for n, k in enumerate(cast):
        baked, at = gltf_import.bake_cast(imp, k, seconds)
        lvl.add_model(n + 1, baked.model, baked.texture)
        out.cast.append(Cast(baked.model, at))
    return out


def _moves(g: gltf.Gltf, node: int) -> bool:
    """An action moves the mesh, an ancestor or a bone of it, or its shape."""
    animated = {c.node for a in g.animations for c in a.channels}
    parents = g.parents()
    skin = g.nodes[node].skin
    todo = [node, *(g.skins[skin].joints if skin is not None else [])]
    while todo:
        k = todo.pop()
        if k in animated:
            return True
        if k in parents:
            todo.append(parents[k])
    return False


def slots(e: Ending, *, warlord: bool, loot: bool) -> dict[int, bytes]:
    """The WAD slots of the ending: the warlord's, the vault's, or both."""
    built = e.level.build().slot
    world = b"".join(
        level.bundle_codec.section(payload)
        for payload in (
            textures.encode(built.bundle.textures),
            world_chunks.encode(built.bundle.chunks),
            sky.encode(built.bundle.sky),
        )
    )
    bundle = pad_to(world, SECTOR)
    pages = b"".join(built.tim_pages)
    music = pad_to(geom_samples.adpcm(score(), loop=True), SECTOR)
    # the models as built: their textured faces point into the pages
    drawn = {m.mesh_slot: m.model for m in built.data_ext.models}
    cut = _cutscene(e, pages, music, bundle, [drawn[k + 1] for k in range(len(e.cast))])
    text = credits_text(e.credits)
    keys = max(MIN_PAGE_KEYS, math.ceil(credits_ticks(e.credits) / TICKS_PER_KEY / 8))
    track = _stretched(e.camera, keys)
    shown = pages[: VRAM_ROWS * geom_textures.PAGE_W * 2]  # a page's music follows these rows
    first = _page(shown + music, bundle, track, text)
    rest = _page(shown, bundle, track)
    out: dict[int, bytes] = {}
    for wanted, slot, page in ((warlord, WARLORD_SLOT, 0), (loot, LOOT_SLOT, 1)):
        if wanted:
            out[slot] = cut
            out[CREDITS_SLOTS[page]] = first
            out |= {CREDITS_SLOTS[page] + k: rest for k in range(1, CREDITS_PAGES)}
    return out


def _cutscene(
    e: Ending, pages: bytes, music: bytes, bundle: bytes, models: Sequence[level.AnyStreamed]
) -> bytes:
    ext, rel = level.encode_models([level.StreamedModel(k + 1, m) for k, m in enumerate(models)])
    return level.with_header([pages + music, bundle, ext, cutscene_path(e)], rel,
                             [k + 1 for k in range(len(models))])  # fmt: skip


def cutscene_path(e: Ending) -> bytes:
    """The ``CutscenePath`` record: a camera key per two ticks, and each
    actor's position at every keyframe up to the one after the last."""
    n = len(e.camera)
    camera = b"".join(struct.pack("<6i", *c.pos, c.roll, c.pitch, c.yaw) for c in e.camera)
    head = 0x14 + 4 * len(e.cast)
    frames = cast_frames(n / KEYS_PER_SECOND)
    tracks = []
    for c in e.cast:
        x, y, z = (v // CAST_STEP for v in c.at)
        tracks.append(struct.pack("<I", x << 20 | y << 10 | z) * frames)
    at = [head + len(camera) + k * 4 * frames for k in range(len(tracks))]
    body = struct.pack(f"<{5 + len(at)}i", 0, 0, n, len(e.cast), head, *at) + camera
    return pad_to(body + b"".join(tracks), SECTOR)


def cast_frames(seconds: float) -> int:
    """The keyframes a cutscene this long blends between."""
    return math.floor(seconds * CAST_FPS) + 2


def _page(tim: bytes, bundle: bytes, track: Sequence[dragon.CamKey], text: bytes = b"") -> bytes:
    """A credits page: ``tim`` (its textures and any music), world, camera."""
    keys = b"".join(struct.pack("<6i", *c.pos, c.roll, c.pitch, c.yaw) for c in track)
    head = struct.pack("<3i", 0, 12 + len(keys), len(track))
    tim = pad_to(tim, SECTOR)
    archive = pad_to(head + keys + text, SECTOR)
    return level.with_header([tim, bundle, b"", archive])


def _line_ticks(group: Sequence[str]) -> list[tuple[int, int]]:
    """Each line's (ticks shown, ticks before the next starts)."""
    n = len(group)
    return [
        ((n - 1 - k) * LINE_DELAY + GROUP_TICKS,
         LINE_DELAY if k < n - 1 else GROUP_TICKS + GROUP_GAP)
        for k in range(n)
    ]  # fmt: skip


def credits_ticks(groups: Sequence[Sequence[str]]) -> int:
    """How long the lines take."""
    return sum(wait for g in groups for _, wait in _line_ticks(g))


def credits_text(groups: Sequence[Sequence[str]]) -> bytes:
    """The ``CredText`` block: its size, where its strings start, its line
    count, a ``CredLine`` per line, the strings (offsets from their start)."""
    table, strings = b"", b""
    for g in groups:
        for k, (line, (shown, wait)) in enumerate(zip(g, _line_ticks(g), strict=True)):
            table += struct.pack("<i4h", len(strings), LINE_TOP + k * LINE_STEP, shown, wait, 0)
            strings += line.encode("ascii") + b"\0"
    base = 12 + len(table)
    strings = pad_to(strings, 4)
    expect(len(table) + len(strings) <= LINE_TABLE, "the credits are too long")
    return pack_words([base + len(strings), base, len(table) // LINE_BYTES]) + table + strings


def _stretched(path: Sequence[dragon.CamKey], n: int) -> list[dragon.CamKey]:
    """``path`` over ``n`` keys, blending between its own (angles the short way)."""
    out = []
    for i in range(n):
        t = i * (len(path) - 1) / (n - 1)
        k = min(int(t), len(path) - 2)
        a, b, f = path[k], path[k + 1], t - k

        def turn(p: int, q: int, f: float = f) -> int:
            return round(p + ((q - p + 0x800) % 0x1000 - 0x800) * f) & 0xFFF

        x, y, z = (round(p + (q - p) * f) for p, q in zip(a.pos, b.pos, strict=True))
        out.append(dragon.CamKey(
            (x, y, z), turn(a.roll, b.roll), turn(a.pitch, b.pitch), turn(a.yaw, b.yaw)
        ))  # fmt: skip
    return out


# a slow music-box phrase: (beat, semitones above A3)
PHRASE = ((0, 0), (1, 7), (2, 12), (3, 16), (4, 14), (5, 7), (6, 11), (7, 14),
          (8, 9), (9, 12), (10, 17), (11, 12), (12, 16), (13, 12), (14, 7), (15, 12))  # fmt: skip
BEAT, RING = 0.5, 2.4  # seconds


def score() -> list[int]:
    """The ending's music, 8 s that loop: plucked notes ringing over a bass."""
    n = round(len(PHRASE) * BEAT * MUSIC_RATE)
    out = [0.0] * n
    notes = [(b, s, 0.5) for b, s in PHRASE] + [(b, s - 24, 0.7) for b, s in PHRASE[::4]]
    for beat, semitone, loud in notes:
        freq = 220.0 * 2 ** (semitone / 12)
        step = 2 * math.pi * freq / MUSIC_RATE
        start = round(beat * BEAT * MUSIC_RATE)
        for i in range(round(RING * MUSIC_RATE)):
            env = loud * math.exp(-3.0 * i / (RING * MUSIC_RATE)) * min(1.0, i / 60)
            s = math.sin(step * i) + 0.3 * math.sin(2 * step * i)
            out[(start + i) % n] += env * s  # what rings on past the end opens the loop
    top = max(map(abs, out))
    return [round(x / top * 12000) for x in out]
