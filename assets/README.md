# Synthetic-disc assets

Everything the synthetic disc carries that you would want to edit lives here
as plain files: glTF scenes (`.gltf` JSON + `.bin` buffers + `textures/*.png`),
PNG textures and small TOML files. Open them in Blender (or any glTF tool),
edit, save, play. No Python change is needed for a content change.

```
levels/<name>/
  level.gltf, level.bin, textures/*.png   the scene
  scenario.toml                           what `indigo check` plays on it
models/actors/<name>/
  model.gltf, model.bin, textures/*.png   an actor model and its actions
  model.toml                              its animation list, hit radius
models/player/player.gltf (+ .bin, textures/)  the player, shared by every level
models/resident/<name>/model.gltf             gems, keys, icons: shared by every level
textures/engine/{player,flame,shadow,sprite}.png
```

Every `levels/<name>/` with a `scenario.toml` is a scenario called `<name>`:
`indigo check <name>` builds its disc and plays it headless.

## The edit loop

```sh
indigo edit playground          # Blender, with the level loaded
indigo play playground --watch  # the game, rebuilt on every save
indigo edit mylevel             # a new level: a ground plane and a spawn point
indigo edit assets/models/player  # any asset directory or .gltf
```

`indigo edit` starts Blender on the level and adds **Export to indigo**
(File > Export, and the sidebar tab "indigo" in the 3D view). It writes
the scene back to the same path with every setting the importer needs, so
use it rather than Blender's own glTF export. Blender is found as `$BLENDER`,
`blender` on the PATH or `/Applications/Blender.app`.

`indigo play` builds the level's disc (`build/play/<name>/`) and runs the
native build (the `native` input, see the README) windowed, straight into the level. With
`--watch` it rebuilds and relaunches whenever a file of the level or an
engine texture changes; a level that fails to build prints why and waits for
the next save. Extra arguments go to the game (`--frames 600`, ...).

### Exporting by hand

If you export from Blender yourself: **glTF Separate** (`.gltf + .bin +
textures`), textures folder `textures`, **+Y Up**, **Include > Custom
Properties**, **Apply Modifiers**, animation mode **Actions**. A scene
exported without custom properties fails to build ("no indigo custom
properties"), since every role below lives in them.

## Units and axes

Blender's axes: +Z up, +X forward (the direction the player faces at a spawn
point with no rotation). 1 metre = 1024 world units; The player is about 0.7 m
across and stands 0x164 units (0.35 m) above the floor it is on. The scene's
origin lands at world (0x10000, 0x10000, 0x2000). Scene custom properties
change the frame: `indigo_scale` (units per metre), `indigo_origin`
([x, y, z] world units).

## Scene properties

Set on the scene (Scene properties > Custom Properties):

| Property | Meaning |
| --- | --- |
| `indigo_level` | the host level id, whose overlay runs the actors (default 10) |
| `indigo_sky` | sky colour, `[r, g, b]` 0..255 |
| `indigo_tex_flame`, `indigo_tex_shadow`, `indigo_tex_sprite` | PNGs (relative to the scene) replacing those engine textures in this level |

The player's skin is not per level: it comes only from
`textures/engine/player.png`, because the player's model is shared by every level
and points at a fixed spot in VRAM.

## Objects

Each object's role comes from its custom property `indigo`, or failing that
from its name (case-insensitive; Blender's `.001` suffixes are ignored):

| `indigo` | Name | Object | Becomes |
| --- | --- | --- | --- |
| (none) | | mesh | world geometry: drawn and solid |
| `render` | `...-nocol` | mesh | drawn, not solid |
| `collision` | `...-col` | mesh | solid, not drawn |
| `model` | | mesh | an actor model (not world geometry), named by actors |
| `spawn` | `spawn...` | empty | the player's start, standing here facing the empty's +X |
| `gem` | `gem...` | empty | a gem on the floor here; `value` 1, 2, 5, 10 or 25 |
| `actor` | | empty | an actor (below) |
| `point` | any other empty | empty | a named place, for paths and `scenario.toml` |

**Actors**: `type` (the actor type id), facing the empty's +X. Record fields
by name (`rot_z`, `update_dist`, `drop_kind`, ... `archive.ACTOR_BYTE_FIELDS`,
plus `flags` and `ground_code`) override the type's defaults
(`src/indigo/actor_kinds.py`); unknown names are an error. A path actor (type 114,
the path enemy) takes `path`: a list of object names it walks between (or one
comma-separated string). Otherwise `state` gives its state block as hex bytes.

`model` names what the actor's type draws with: a model asset
(`model = "actors/walker"`, below) or an `indigo = "model"` mesh in the same
scene (`model = "WalkerModel"`). `anims = ["Idle", "Walk"]` names the action
for each model animation (`""` keeps the rest pose), overriding an asset's
list; it is padded with rest poses to the type's animation count (10 for the
path enemy). All actors of one type must name the same model. A model's
vertices are relative to its own origin, facing +X.

## Actor models

`models/actors/<name>/model.gltf` holds one mesh (skinned to an armature,
with shape keys, or plain) and its actions; `model.toml` says how the game
uses them:

```toml
anims = ["Idle", "Idle", "Idle", "Walk", "Idle", "Walk", "Idle", "Hit", "Hit", "Hit"]
hit_radius = 400   # collision sphere, world units; omitted: from the extent
fps = 15           # baking rate
mesh = "Walker"    # the mesh object; omitted: the file's only mesh
```

`anims` has one action per model animation index the actor type plays (for
the path enemy, its `PENEMY_*` modes in `include/actor_modes.h`: idle,
fidget, face partner, return, spot, flee, hide, flamed, charged, fall). One
model can serve several actor types. `walker` is the path enemy: Idle, Walk,
Hit.

A model is textured through its UVs: the base-colour image of its material
(one image per model, up to 256 x 256, reduced to 16 colours) is packed into
the level's texture pages and every face samples its own UVs. UVs must stay
within 0..1: a model cannot wrap or tile its texture. Faces of a material
without an image take its colour.

## Materials

The base colour (factor x texture x vertex colour) colours each face.
Untextured materials draw their colour over white.

**With UVs** (a UV map on the mesh), the material's image is mapped through
them and wraps (repeats) outside 0..1, so a tiling texture can run across a
whole floor. The engine cannot take UVs itself: the build bakes a texture
per triangle (64 x 64 near, 32 x 32 far, 16 colours) that the renderer's
fixed subdivision draws correctly at every distance. Two triangles that
share an edge with continuous UVs (a quad's halves) share one baked texture,
and identical layouts share too, so faces that repeat one UV layout (a
floor on a grid, one tile per square or per 2 x 2 squares) cost one texture
for the lot. A level holds at most 128 world textures (the face's texture
index is 7 bits); a layout that never repeats, such as UVs rotated against
the grid across a big area, runs out and fails with the count. Keep UVs
aligned with the geometry's grid, or use fewer, larger faces.

**Without UVs**, the image is box-filtered to 32 x 32 and covers each face
whole: model the level in tiles (a 2 m grid reads well).
**Backface Culling** off makes a material double-sided.

Custom properties on a material:

| Property | Meaning |
| --- | --- |
| `indigo_ground = "hazard"` | its triangles hurt the player (also: a material named `Hazard...`) |
| `indigo_ground = <int>` | its triangles are in a trigger region of that type; data in `indigo_trigger_data` |
| `indigo_collide = false` | drawn, not solid |
| `indigo_render = false` | solid, not drawn |

## Animation

A mesh that an action moves (its own transform, or a parent's) becomes a
moving platform: its geometry and collision follow the action, looping over
its length. Prefer **Linear** keyframe interpolation: keys are sampled at
least every 0.25 s and blended linearly, and Bezier keys can come back with
different handles after Blender re-imports the file.

Model animations (`anims`) are baked at 15 frames per second from object
transforms, armatures (skins) and shape keys. Key every channel you animate
at each key (an unkeyed channel exports as the pose Blender was left in).

## scenario.toml

```toml
what = "one line for the report"
frames = 500                 # VSyncs to run (60 per second)
script = [[40, "up", 285]]   # (start VSync, buttons, hold VSyncs)
end_z = "Ledge.top"          # the floor the player ends on; default: the spawn's

[check]
gems = 31
x_between = ["Ledge.min", "Ledge.max"]
```

Buttons: `up`, `down`, `left`, `right`, `cross` (jump / glide), `square`
(charge), `circle` (flame), `triangle`, `l1`, `r1`, `l2`, `r2`, `l3`, `r3`,
`start`, `select`; join several with `+` (`cross+up`). Without a `script`
the run plays the default one (jump, glide, run, charge, flame, turn).

**Named references**: `<object>.min` / `.max` (or `.bottom` / `.top`) are a
mesh object's world-space bounds on the axis the key reads; a bare
`<object>` is any object's origin; numbers are world units. `end_z` is a
floor: a reference there adds the player's standing height.

**Checks** read the last probe of the run: `gems` (total collected),
`health`, `vis_zone`, `state` (a `SPYRO_ST_*` name such as `"IDLE"`),
`airborne` (true / false), `x_between` / `y_between` / `z_between` (the player's
centre, inclusive). Every run also has to reach gameplay, not crash or hang,
and end with the player standing on the `end_z` floor.

## Engine limits

- **Collision triangles** span at most 4080 units on each axis; the importer
  splits bigger ones (more triangles, same shape).
- **Textures**: the level's two texture pages hold 960 32 x 32 slots and 256
  palettes (one per texture). The engine textures take the first four slots,
  each model texture a block of them (a 256 x 256 one takes 64), the world
  tiles one each and each baked UV texture five. A level over budget fails
  with the slots needed and its biggest users.
- **World textures**: at most 128 per level (whole-face tiles plus baked UV
  textures).
- **Actor models**: at most 511 vertices and 511 distinct colours; vertices
  within about +-1023 x 2^7 units of the model's origin (the importer picks
  the finest scale that fits).
- **Overlapping coplanar faces** z-fight: cut a hole in the floor under a
  pool rather than laying the pool on top.

## The player

`models/player/player.gltf` is the player, shared by every level on a disc. It
holds three mesh objects named `body`, `head` and `tail` (the engine's three
body parts; skin them to one armature), feet at the origin, facing +X, and
one action per animation, named after the game's animation ids, lowercased:
`idle`, `walk`, `run`, `stop`, `turn_around`, `jump`, `fall`, `hurt_tint`,
`face_target`, `sidestep_l1`, `sidestep_r1`, `charge`, `charge_bonk`,
`teeter`, `hurt`, `glide`, `glide_drop`, `lift`, `fidget_0`, `slide`,
`charge_air`, `jog`, `knockback`, `glide_slow`, `supercharge_air`,
`hurt_pinned`, `scripted_walk`, `hurt_long`, `knockback_2`, `hazard`,
`death`, `death_pinned`, `fly`, `fly_climb`, `fly_dive`, `scripted_hold`,
`fidget_1` .. `fidget_8`, `supercharge` (open-spyro's
`include/spyro_state.h`; id 7 has no name: `anim_7`). The starter player animates 13 of them; the rest hold
the rest pose until someone animates them (the build says which). A name
that matches no id is an error.

Each action is sampled to the game's frame count for its id, over the
action's length, so its speed in the game is the game's, not the action's.
Limits: at most 238 vertices after welding, every vertex within 1 m of
its centre (0.35 m above its feet) in every frame, one texture (up to 256 x 256, 16 colours;
without one, every face shows the whole `textures/engine/player.png`), and
`pete` (the player plus the resident models) within the disc's 237,568 bytes:
each distinct frame costs about 4 bytes per vertex. `indigo check` writes
`build/disc/player-actions.png`, one frame of every action, to review.

## Resident models

`models/resident/<name>/model.gltf` replaces one of the small models every
level shares (generated octahedra otherwise): `<name>` is the actor type,
lowercased without `ACTOR_TYPE_` (`gem_1`, `gem_2`, `gem_5`, `gem_10`,
`gem_25`, `dragon_egg`, `key`, `hud_lives_icon`, `hud_gem_icon`,
`hud_dragon_icon`, `glyph_bang`, ...), or `digit_0` .. `digit_9` and
`letter_a` .. `letter_z`. One mesh, standing on its origin, facing +X. These
are tiny: a vertex is a signed byte, 4 world units, so a model reaches at most
0.5 m from its origin; at most 255 vertices and faces. No textures: each
corner takes its vertex colour times the base colour. `model.toml` may set
`shadow` (drop-shadow size, default 16). The five gems are assets.

## Asset rules

Everything here is original, made for this repo. Nothing from the original game's
data is ever committed, traced or copied into an asset.

The assets in this directory are dedicated to the public domain under
[CC0 1.0](LICENSE); use them for anything, no credit required.
