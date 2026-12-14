# The synthetic disc

Started in open-spyro
([#322](https://github.com/theMagicalKarp/open-spyro/issues/322)): indigo
generates its own playable disc, with original assets, so the real engine
runs through a level without proprietary data.

```sh
indigo check        # build each scenario's disc and play it headless
```

The native binary comes from open-spyro (`make native`); it carries the
game's code and data, so the disc holds only indigo's assets. Emulator discs
also need open-spyro's EXE and overlays (`make build`). See the README for
pointing indigo at them.

Everything lives in the `indigo` package (`src/indigo/`):

- **Format codecs** (`level`, `bundle`, `collision`, `world_chunks`,
  `textures`, `sky`, `world_tables`, `sample_bank`, `model`, `mesh`,
  `archive`, `dragon`, `pete`): one typed model per WAD format with
  `decode` / `encode`. The module docstrings document each format.
- **Geometry encoders** (`geom/`): plain geometry to codec models,
  enforcing the engine limits listed below.
- **Builder** (`builder.py`): a whole level data slot and `pete` from plain
  geometry (floors, quads), see below.
- **glTF importer** (`gltf.py`, `gltf_import.py`, `png.py`): a glTF scene
  (e.g. exported from Blender) as builder calls, see below.
- **Scenario levels** (`scenarios/`): builder scripts, one per level.
- **Disc assembler** (`iso.py`): a WAD.WAD (plus, for emulators, the built EXE
  and SYSTEM.CNF) as an ISO 9660 `.cue/.bin`.

## Scenario discs

```sh
indigo disc [testbed0 ...]    # build/disc/<scenario>/synthetic.cue
indigo check [testbed0 ...]   # build + play; exit 1 unless each plays
indigo disc --blank           # blank discs even with exe and overlays set
indigo --exe ... --overlays ... fill build/disc/*/synthetic.cue   # emulator discs
```

A scenario's disc holds only what the direct boot reads: a generated `pete`
(WAD slot 8) and the scenario's generated level data slot. WAD.WAD sits at
LBA 37 (hardcoded in the EXE); no XA music (its LBAs are hardcoded past the
end of the image; the native build ends the stream silently). That is a
**blank disc**: no `SCUS_942.28`, no `SYSTEM.CNF` and empty overlay slots, so
it holds only indigo's own data. The native build carries the game's code and
its EXE and overlay data, reads the disc by LBA only and ignores the overlay
slots, so it plays a blank disc as is. CI builds these and the release
workflow (on a `v*` tag) attaches them to the GitHub release.

An **emulator disc** also carries open-spyro's `SCUS_942.28` (the `exe`
input), a `SYSTEM.CNF` that boots it, and each level's overlay in the slot
before its data slot (from the `overlays` input). `indigo disc` builds these
when `exe` and `overlays` are set (`--blank` overrides); `indigo fill`
rebuilds a blank disc into one, byte-identical to `indigo disc` with the same
inputs. The layout follows the inputs' sizes, so any open-spyro build fits;
fill fails only on a missing or malformed input. An emulator disc contains
the game's executable and overlays, which open-spyro rebuilds byte-identical
to the retail ones: it is a local build product, never a release.

`indigo check` boots each disc headless and deterministic straight into the
level (`debug.start.direct`), plays the scenario's input script (Testbed 0:
the default script — jump, glide, run, charge, flame, turn — for 700
VSyncs) and fails, naming the scenario, if the run crashes or hangs, never
reaches gameplay, ends outside it, the player does not end standing at the
scenario's height (default: the floor it spawned on), the scenario's own
check fails (gems collected, health lost, a wall not passed, ...), or the
native build's player animation frame counts (read from the run's RAM dump)
differ from `game.PLAYER_ANIM_FRAMES`, which the level data is built with. `vram.bmp` (VRAM), `capture.bmp`
(the displayed frame), per-25-VSync shots, RAM dumps and the log stay in the
output directory. CI runs it in the native jobs on macOS and Linux and
uploads the screenshots. The same run is bit-identical on both (game RAM; a
host heap pointer that depends on the disc path's length aside). Deterministic
runs keep pad 1 plugged in: PsyZ reports a port with no keyboard or gamepad
behind it as unplugged (Linux's offscreen driver has neither), and the game
pauses on an unplugged pad.

| Scenario   | Host level | What                                              |
| ---------- | ---------- | ------------------------------------------------- |
| `testbed0` | 10         | flat checkered floor; the player and HUD          |
| `slopes`   | 10         | ramp up to a plateau; a face too steep to stand on: the player slides back and ends on top |
| `walls`    | 10         | jump onto a ledge, run into a wall too tall to jump: ends on the ledge against it |
| `gems`     | 10         | gems worth 1, 2, 5, 10, 25 along the run: all 43 collected |
| `ground`   | 10         | hazard strip (ground code -> trigger region): caught, loses health, jumps out |
| `enemy`    | 10         | path enemy (type 114, box model, state -> path): flamed, bursts, its gem collected |
| `vis`      | 10         | two rooms in two vis zones: the camera's zone follows the player, room A stops drawing |
| `portal`   | 10 + 11 | portal with a guide actor into a second synthetic level: the transition streams it in, the player lands in it |
| `lift`     | 10         | lift (chunk vertex keyframes + collision morph) carries the player up to a ledge; animated floor texture |
| `playground` | 10         | asset level (`assets/levels/playground/`), the starter level to edit: three floors joined by ramps, a gem trail, stepping stones, a hazard pool, a lift, two path enemies (the `walker` model asset); runs the trail into the deck's back wall |
| `objects`  | 11         | asset level (`assets/levels/objects/`): a booster ramp into a supercharge, then a walled gallery of a metal chest (flame only rattles it, a charge breaks it), a flammable chest (flamed), the key and its locked chest, and a life chest (flamed, its 1-up collected) |
| `wisps`    | 11         | asset level (`assets/levels/wisps/`): a wisp statue's rescue cutscene (the freed `wisp` asset, default camera path, voice, the player's stand-in), then a statue without one; both counted |
| `arena`    | 10         | asset level (`assets/levels/arena/`): gems, a drawn-only arch, a ramp to a ledge, a hazard pool, an invisible fence, a rising platform and a spinner (object animations), the path enemy (the `walker` model asset) |

A scenario module (`src/indigo/scenarios/<name>.py`) defines `SCENARIO`: the
builder function, its input script and frame count, the height the player must end
at and an optional check over the run (`RunResult`: per-25-VSync probes of
the player's position and state, health and the gem total, plus the final
RAM dump to read any symbol from). Those test builder primitives and the
engine. Content levels are data instead: every
`assets/levels/<name>/` holding a `level.gltf` and a `scenario.toml`
is a scenario called `<name>`, no Python involved. Its format (script, checks,
named references to the scene's objects) is in
[`assets/README.md`](../assets/README.md); anything beyond that
stays a Python scenario.

## Builder

```python
from indigo.builder import Level
from indigo.geom.textures import checker

lvl = Level()                                   # level_id 10: that level's overlay
tile = lvl.texture(checker((150, 150, 150), (110, 110, 110)))
lvl.floor(0x8000, 0x8000, 0x18000, 0x18000, 0x1000, tile)
lvl.spawn_on(0x10000, 0x10000, 0x1000)
built = lvl.build()                              # .slot (LevelSlot), .pete
```

`quad`, `floor`, `surface` (any height field), `ramp`, `wall` and `box`
(a ledge or platform) add rendered faces and the collision triangles under
them together. `trigger(type, *data)` adds a trigger region and returns the
ground code that puts a surface's triangles in it. `actor(type, pos, state,
**fields)` places an actor the host overlay implements (record bytes default
to the engine's usual values; `pointers` relocates words in its state block that
point into it, e.g. a path), `gem(x, y, z, value)` a gem,
`vis_zone(zone, sees)` puts the geometry that follows in a visibility zone
(world chunks are built per zone; while the camera is over a zone's ground
only the zones it sees draw), `portal(ring, normal, level_id, through)` a
portal with its guide actor (it returns the ground code for the ring's
opening, which both the player and the camera must touch; a scenario's
`more_levels` put the destination on the disc), `lift(...)` a platform
that rises and sinks forever (world chunks of its own with detail and LOD
vertex keyframes, plus a collision morph of its triangles, so it carries
the player), `animated_texture(frames)` a texture cycling through frames, and
`moving(keys, segments)` (a `with` block) makes the geometry added inside
it a mover like the lift but with any affine keys and timing (`lift` is one),
`add_face` / `add_collision_tri` add a single drawn face or solid triangle,
`add_uv_face(face, source, uvs)` a triangle textured through UVs from an
image added with `source` (`geom/uvbake.py` bakes a 64 x 64 + 32 x 32
texture per pair of triangles for the renderer's fixed subdivision; how the
renderer derives its UVs is in that module's docstring),
`add_model(slot, model)` an actor model the level carries
(`geom.models.box_actor`: a box per frame, squashing through each
animation, with a hittable collision sphere). `build` generates the rest: world chunks, collision cells,
both texture pages (world textures plus the player's skin and the flame, shadow
and sprite textures the archive's texture words point at, from
`assets/textures/engine/{player,flame,shadow,sprite}.png`, box-filtered
to 32 x 32 and 16 colours; `Level.engine_textures` swaps the last three per
level), a plain sky, 80
tone samples (sound ids 0..79 map to them), the runtime archive (spawn point,
texture words, dynamic-pool room; no actors), and `pete`: the player
(`assets/models/player/player.gltf` via `src/indigo/player_asset.py`; a box
player from `geom/player.py` when the asset is absent) carrying all 46
animations with the frame counts the game's `g_abSpyroAnimDescTable` gives
(+1, as the engine expects; `game.PLAYER_ANIM_FRAMES`), so the level's animation stream is empty, plus a
model in every resident slot the code uses (`assets/models/resident`
via `src/indigo/resident_assets.py`, an octahedron where a slot has no asset). `pete` may not grow
past the disc's 237,568 bytes: it loads below the stack, above the level's
work area. `indigo check` also writes `build/disc/player-actions.png`,
one frame of each of the player's actions, for review.

## glTF import

```python
from indigo.gltf_import import import_level

imp = import_level(Path("level.gltf"))  # .gltf (data URIs / files) or .glb
lvl = imp.level                         # a builder Level: add to it, then build
x, y, z = imp.points["Enemy"]           # empties by name, in world units
lvl.add_model(114, imp.model("EnemyModel", ["Squash", None, ...]))
```

The importer reads glTF 2.0 with no dependencies (accessors via `struct`, PNG
textures via `src/indigo/png.py`) and turns a scene into builder calls: meshes
into world geometry (big triangles cut on a 2 m world grid to the collision
limits, so neighbours share their cuts and no seams open), empties
into the spawn point, gems, actors and named points, actions into moving
platforms and actor model animations, materials into textures and ground
codes. The scene conventions (roles, custom properties, units, limits) are
the authoring guide's: [`assets/README.md`](../assets/README.md).
`indigo edit <level>` opens a level in Blender with an export
operator that writes it back with the right settings; `indigo play
<level> --watch` plays it in the native build and relaunches on every save.

## Engine constraints found

Implicit rules the hand-written readers impose; the geometry encoders
enforce them.

**Collision**

- A cell is the half-open box `[lo, lo + 4096)` the probes' `pos >> 12`
  implies: a triangle must be listed in every cell it meets, including one
  whose lower face it only touches, but not one whose upper face it only
  touches. Triangles a collision morph moves must be listed in every keyframe
  pose's cells.
- The cell lists are indexed by 16-bit values, so a level has fewer than
  65535 list entries in all: a big floor of small tiles overflows them.
- A ground code is an index into the trigger regions (low 6 bits), not a
  surface type: plain ground has no ground code.
- Floors wind clockwise seen from above, in collision and render meshes alike.
- The spawn point is the player's centre, `PLAYER_RADIUS` (0x164) above the floor.
- Replacing the collision drops the collision morphs, which address
  triangles by index.

**World chunks**

- At most 255 chunks (one drawn flag per chunk in a 0x100-byte table).
- LOD meshes: at most 64 vertices and 64 colours, and vertices + colours +
  2 per face at most 255 (that count is the byte giving where the detail mesh
  starts); quads in strip order. Detail quads go round the quad.
- Vis zones and the chunk keyframe animations name chunks by index, and vis
  zones name sky chunks too: replacing either drops them.
- Chunk vertex keyframes replace the chunk's whole vertex list (detail and
  LOD separately); a step shows key A blended `blend`/256 of the way to key
  B. A collision morph rewrites a contiguous run of triangles, so a lift's
  triangles must stay together (one mover may straddle the end of the
  ground-coded prefix). Chunk
  vertices are unsigned offsets from the chunk origin, so a moving chunk is
  rebased onto the lowest corner any key reaches.
- Zeroed detail-face aux bits, far colours equal to near colours and a
  simplified LOD all render correctly.

**Wisp rescues**

- A statue's cutscene (level dragon chunk `cutsceneId`) is read into RAM at
  the start of the data-ext chunk, up to the statue's own model
  (`g_apActorMeshTable[0xFA]`), over the level's other actor models; the
  game reloads the chunk when it ends. A cutscene that does not fit is read
  in two parts, the voice uploaded in between, so the builder puts the
  statue's and its shards' models last and pads the chunk's start until the
  largest cutscene fits in one read.
- The freed wisp (type 510) and the player's stand-in (type 511) draw with
  the chunk's two models (`g_apActorMeshTable[510]` / `[511]` alias
  `g_pDragonRescueStatueModelData` / `MirrorModelData`) and play their first
  animation once, frame `timer / 4` at `progress_per_tick` 0x20; the camera
  takes one 0x18-byte key per two ticks; the voice uploads to the top of SPU
  RAM, above the level's samples.

**Portals and skies**

- A portal needs its guide actor (type 398): with none, the trigger starts the
  load with the camera still colliding against a world being streamed over,
  which crashes. The guide's camera path must cross the opening, and the load
  starts when the camera touches the portal's trigger region.
- The level transition waits for its sky tilt to wind down, which only
  happens while the active sky has chunks: a portal's destination sky needs
  some (the builder gives every portal a generated dome).
- `pete` is shared by every level on the disc, so the player's skin must sit at the
  same VRAM spot in each: the builder packs the engine's textures first.

**Textures and samples**

- The two texture pages (VRAM x 512–1023) also hold the player's textures: each
  level carries its own copy.
- A world texture's CLUT owns a 16-row band: its palette, then 15 rows fading
  to grey 128. `RenderWorldChunks` draws a far face it does not subdivide with
  the LOD record's first pair and adds 0..15 to that pair's CLUT row as the
  face nears the subdivision distance (`t0 << 22` on the UV word, around
  0x80027060); past it, the second pair with no offset. The original disc
  stacks its palettes at rows 448, 464, 480 and 496 for this. A palette packed
  alone on its row makes distant faces sample the palettes below it, or texel
  data once the row wraps past 511: a wrong, noisy texture that comes right up
  close. Model CLUTs are read as is, so `geom/textures.py` packs 16 of them to
  a band column.
- Sound samples open with a silent block; one-shots end with an end block
  and a trailer, loops with loop-start / loop / loop-end flags.

**Models**

- Every face of the player's model must be textured; an untextured face crashes
  `RasterizeSpyroModel`.
- The player model's absolute vertex ops pack x/y/z with shared bits: x's low bit is y's
  sign and y's low bit is z's sign.
- `pete` must store its real payload size when its models change size (the
  loader sizes its read buffer from the slot).
- Every actor in the archive needs its model in the level's data.
- The player's animations may all live in `pete`: `InstallSpyroAnimStream` keeps
  the resident ones (headers above the work-area top) and installs the
  level's stream over the rest, and an empty stream is fine.
