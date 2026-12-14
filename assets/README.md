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

The sidebar tab also edits the active object's **Role** and the active
material's **Ground**, **Solid** and **Drawn** as dropdowns and checkboxes (they
write the custom properties below), and **Check scene** lists custom
properties the importer would reject or silently ignore: unknown keys, wrong
types, values out of range, ground on a surface that is not solid. Export runs
the same check and warns.

`indigo play` builds the level's disc (`build/play/<name>/`) and runs the
native build (the `native` input, see the README) windowed, straight into the level. With
`--watch` it rebuilds and relaunches whenever a file of the level or an
engine texture changes; a level that fails to build prints why and waits for
the next save. The game's settings (resolution, aspect, fps, input) come from
`spyro.toml` at the repo root (gitignored; the first `indigo play` copies it from
the committed `spyro.example.toml`). Extra arguments go to the game and override it
(`--frames 600`, `--set video.fps=60`, ...).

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

## Custom properties

Every setting below is a Blender custom property. They live in the
Properties editor, each under its own tab's **Custom Properties** panel:

- **Scene**: the Scene tab (the cone and spheres icon).
- **Object**: the Object tab (the orange square), for the active object.
- **Material**: the Material tab (the red sphere), for the material in the
  selected slot of the active object.

To add one, click **New** in that panel (it adds a Float named `prop`), then
its gear icon (Edit Property): set **Type**, **Property Name** and the value,
and OK. Types in the tables below map to Blender's like this:

| Table | Blender type |
| --- | --- |
| `int`, `float`, `bool`, `string` | Integer, Float, Boolean, String |
| `int[3]`, `int[]` | Integer Array, **Array Length** 3 (or however many values) |
| `names` | String, the names comma-separated (`Idle, Walk, Hit`) |
| `string or int` | String or Integer |

Blender's Python console is quicker for many: `C.object["indigo"] = "spawn"`,
`C.object.active_material["indigo_trigger_data"] = [1, 0]`. Unknown keys on an
actor are an error; elsewhere a mistyped key is silently ignored, so check
the spelling (the sidebar's **Check scene**, above, catches both).

The tables here are generated from `src/indigo/conventions.py`, which the
importer reads too: change a property there and run `indigo docs` (a test fails
while they disagree). Edit the prose around them by hand.

## Scene properties

<!-- BEGIN conventions:scene -->
| Property | Type | Default | Meaning |
| --- | --- | --- | --- |
| `indigo_level` | int | `10` | the host level id, whose overlay runs the actors |
| `indigo_sky` | int[3] | `[96, 128, 192]` | sky colour, `[r, g, b]` 0..255 |
| `indigo_scale` | float | `1024` | world units per metre |
| `indigo_origin` | int[3] | `[0x10000, 0x10000, 0x2000]` | where the scene's origin lands, `[x, y, z]` world units |
| `indigo_tex_flame` | string |  | a PNG (relative to the scene) replacing the engine's flame texture in this level |
| `indigo_tex_shadow` | string |  | a PNG (relative to the scene) replacing the engine's shadow texture in this level |
| `indigo_tex_sprite` | string |  | a PNG (relative to the scene) replacing the engine's sprite texture in this level |
<!-- END conventions:scene -->

The player's skin is not per level: it comes only from
`textures/engine/player.png`, because the player's model is shared by every level
and points at a fixed spot in VRAM.

## Objects

Each object's role comes from its custom property `indigo`, or failing that
from its name (case-insensitive; Blender's `.001` suffixes are ignored):

<!-- BEGIN conventions:roles -->
| `indigo` | Name | Object | Becomes |
| --- | --- | --- | --- |
| (none) | any other mesh | mesh | world geometry: drawn and solid |
| `render` | `...-nocol`, `..._nocol` | mesh | drawn, not solid |
| `collision` | `...-col`, `..._col` | mesh | solid, not drawn |
| `model` |  | mesh | an actor model (not world geometry), named by actors |
| `spawn` | `spawn...` | empty | the player's start, standing here facing the empty's +X |
| `gem` | `gem...` | empty | a gem on the floor here, worth its `value` |
| `actor` |  | empty | an actor (below) |
| `point` | any other empty | empty | a named place, for paths and `scenario.toml` |
<!-- END conventions:roles -->

<!-- BEGIN conventions:object -->
| Property | Type | Default | Meaning |
| --- | --- | --- | --- |
| `indigo` | string | its name | the object's role (below); one of `"render"`, `"collision"`, `"model"`, `"spawn"`, `"gem"`, `"actor"`, `"point"` |
| `value` | int | `1` | on a `gem`: what it is worth; one of `1`, `2`, `5`, `10`, `25` |
| `indigo_zone` | int | `0` | a mesh's visibility zone (0, 1, ... with no gaps): while the camera is over a zone's ground, only the zones it sees are drawn |
| `indigo_sees` | int[] | its own zone | the zones drawn from this mesh's zone (the union over the zone's meshes) |
<!-- END conventions:object -->

**Actors** face the empty's +X. Their properties:

<!-- BEGIN conventions:actor -->
| Property | Type | Default | Meaning |
| --- | --- | --- | --- |
| `type` | int |  | the actor type id (required) |
| `model` | string | the type's (below) | what the type draws with: a model asset (`actors/walker`) or an `indigo = "model"` mesh in the scene (`WalkerModel`) |
| `anims` | names | the model asset's `model.toml` | the action per model animation (`""` keeps the rest pose), padded with rest poses to the type's animation count |
| `anim_count` | int | the type's (below), else as many as `anims` | the model animations the type plays |
| `path` | names |  | a path actor's route: the objects it walks between |
| `state` | string | the type's (below) | any other actor's state block, as hex bytes |
| `key` | string | the scene's only key | a locked chest's key: the key actor's name |
| `cutscene` | bool | `true` | a wisp statue's: false frees the wisp at once, without one |
| `wisp` | string | `"actors/wisp"` | a wisp statue's freed wisp: a model asset, whose `model.toml`'s first action plays through the cutscene |
| `camera` | string | a swing round the wisp | a wisp statue's cutscene camera: an animated empty, looking along its +X through its action |
| `banner` | int | `0` | a wisp statue's banner: which of the host game's names it shows |
<!-- END conventions:actor -->

Record fields by name override the type's defaults (below), which override
the level's; unknown names are an error. The fields and their defaults:

<!-- BEGIN conventions:actor-fields -->
`kill_group` `127`, `probe_dist` `0`, `anim` `0`, `next_anim` `0`, `frame` `0`, `next_frame` `0`, `frame_progress` `0`, `frame_rate` `32`, `anim_flags` `0`, `group` `255`, `rot_x` `0`, `rot_y` `0`, `rot_z` (its facing), `ot_bias` `4`, `mode` `0`, `sub_mode` `0`, `gate_chunk` `255`, `render_list` `0`, `tint0` `0`, `tint1` `0`, `tint2` `0`, `tint_mode` `0`, `cull_radius` `24`, `drawn` `0`, `update_dist` `64`, `drop_kind` `255`, `voice_row` `127`, `sound_range` `16`, `pool_index` `0`, `scale` `0`, `flags` `0`, `ground_code` `0`.
<!-- END conventions:actor-fields -->

Types the importer knows (others take only what the scene gives, `state` as
hex bytes):

<!-- BEGIN conventions:actor-types -->
| `type` | Kind | What | Animations | `model` | Host levels | Field defaults |
| --- | --- | --- | --- | --- | --- | --- |
| 14 | extra life | a 1-up lying here: touching it adds a life | 1 | `actors/extra_life` | any | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `tint_mode` `12` |
| 114 | path enemy | walks its path; flame or charge it | 10 |  | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `96`, `ground_code` `-0x80000000` |
| 173 | key | touched, the player carries it to the level's locked chest | 0 | resident | 10..15, 20..25, 30..35, 40..45, 50..55, 60..64 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000` |
| 174 | locked chest | opens when the player walks up facing it carrying its key (a supercharge bursts it too); drops `drop_kind` | 1 | `actors/locked_chest` | 11, 12, 20, 21, 23, 24, 30, 40, 43, 44, 52, 54, 61 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `87` |
| 194 | flammable chest | flame or charge breaks it; drops `drop_kind` | 1 | `actors/wood_chest` | 10..14, 20..24, 30..34, 40..44, 50..54, 60..64 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `85` |
| 195 | metal chest | flame only rattles it; a charge breaks it; drops `drop_kind` | 1 | `actors/metal_chest` | 11, 13, 14, 20..24, 30..34, 40..44, 50..54, 60..64 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `85` |
| 250 | wisp statue | touched, frees its wisp: a cutscene (below), and the rescue count goes up | 1 | `actors/wisp_statue` | 10..14, 20..24, 30..34, 40..44, 50..54, 60..62 | `kill_group` `125`, `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `sound_range` `9` |
| 421 | life chest | lifts its lid now and then to show its 1-up; any hit breaks it and drops `drop_kind` | 2 | `actors/life_chest` | 10..13, 20..23, 30, 31, 33, 40..44, 50..54, 61, 62 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `14` |
<!-- END conventions:actor-types -->

`model` names what the actor's type draws with: a model asset
(`model = "actors/walker"`, below) or an `indigo = "model"` mesh in the same
scene (`model = "WalkerModel"`). `anims = ["Idle", "Walk"]` names the action
for each model animation (`""` keeps the rest pose), overriding an asset's
list; it is padded with rest poses to the type's animation count (10 for the
path enemy). All actors of one type must name the same model. A model's
vertices are relative to its own origin, facing +X. A known type without a
`model` draws with its own (the table's), and the models of what its code
spawns come along: a chest's shards (`actors/plank`, `actors/chip`), the
life chest's 1-up (`actors/extra_life`, `actors/life_chest_rider`).

### Chests, keys and 1-ups

Place an empty with `indigo = "actor"` and just a `type`: everything else
(state, fields, models) is the type's. Each drops `drop_kind` when it breaks:
an actor type, `0x53`..`0x57` for a gem worth 1..25 or `14` for a 1-up
(`255` rolls Sparx food or a butterfly, whose models a level does not carry:
avoid it).

- **Flammable chest** (`type = 194`): flame or charge breaks it.
- **Metal chest** (`type = 195`): flame only rattles it; a charge (or
  supercharge) breaks it.
- **Key** (`type = 173`) and **locked chest** (`type = 174`): touching the
  key picks it up; walking up to the chest carrying it, facing it while it
  faces you (turn the empty's +X towards the approach), flies the key into
  the lock and bursts the chest (a supercharge bursts it at once). With one
  key in the level every locked chest takes it; with more, give the chest
  `key = "<the key's name>"`. The game tracks one key per level.
- **Life chest** (`type = 421`): every few seconds it rattles and lifts its
  lid to show its 1-up; any hit breaks it and drops the 1-up.

### Wisp statues

A **wisp statue** (`type = 250`) is a wisp, a little flame-crested spirit,
curled up in stone on a plinth (`actors/wisp_statue`). When the player
touches it the wisp is freed and the rescue count goes up, with a cutscene:
the player is swept round to stand in front of the statue (its +X faces
them), the statue bursts into crystal shards (`actors/statue_shard`), the
freed wisp grows in its place, turns to the player and plays its action
while the camera moves, then it flies off and the counter ticks up. X skips
the middle part. Its properties:

- `wisp`: the freed wisp's model asset (default `actors/wisp`). The first
  action in its `model.toml`'s `anims` plays once through the cutscene,
  starting the moment the wisp appears: make its first frame the statue's
  pose. The cutscene lasts the action's length, at least 3 s.
- `camera`: an empty with an action, named; the camera follows it through
  that action, looking along its +X (keyframe it in Blender like any object;
  give the action the length you want the cutscene to last). Without one the
  camera swings round from behind the player's left shoulder to the front of
  the wisp, pulling back as it goes.
- `cutscene = false`: no cutscene; touching the statue counts the rescue and
  it vanishes.
- `banner`: which of the host game's names the banner shows.

A level holds at most 6 statues with cutscenes. Each carries its wisp's
model, its camera path, a short chime for the wisp's voice and a stand-in
for the player (their `idle` action, from `models/player`); the statue's
model is placed after room for the biggest of them in the level's model
data, as the game streams a cutscene in over the models before it.
`levels/wisps` has one statue of each kind. Two host levels rewrite a
statue's cutscene in code: in level 10 the second cutscene statue plays the
third cutscene once any of levels 11..13 or 15 has been left, and level 60
plays the second cutscene, from a camera of its own, at every statue once
level 63 has been. The builder refuses those levels without the cutscenes
they may play. `banner` is 0..78, and a `wisp` asset bakes at the cutscene's
15 fps (its `model.toml`'s `fps`).

Every actor runs in its host level's overlay (`indigo_level`), and only some
overlays have the code for each type: the table's host levels. The importer
refuses a type the host cannot run. Level 10 (the playground's) has no
locked or metal chest; level 11 runs all of them (`levels/objects`), but not
the path enemy.

## Actor models

`models/actors/<name>/model.gltf` holds one mesh (skinned to an armature,
with shape keys, or plain) and its actions; `model.toml` says how the game
uses them:

```toml
anims = ["Idle", "Idle", "Idle", "Walk", "Idle", "Walk", "Idle", "Hit", "Hit", "Hit"]
hit_radius = 400   # collision sphere, world units; omitted: from the extent;
                   # 0: no collision (nothing touches or hits it)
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

Custom properties on a material (the Material tab):

<!-- BEGIN conventions:material -->
| Property | Type | Default | Meaning |
| --- | --- | --- | --- |
| `indigo_ground` | string or int | a material named `Hazard...` / `Booster...`: that ground | its triangles' ground: `"hazard"` (below) or a trigger region type |
| `indigo_trigger_data` | int[] | the ground's (below); none for a type number | the trigger region's data |
| `indigo_collide` | bool | `true` | false: drawn, not solid |
| `indigo_render` | bool | `true` | false: solid, not drawn |
<!-- END conventions:material -->

<!-- BEGIN conventions:grounds -->
| `indigo_ground` | Trigger type | Default data | Data |
| --- | --- | --- | --- |
| `"hazard"` | 0 | `[0, 0]` | `[instant death, kind]`. Instant death 0: entering costs one health and the player has about a second to jump out (Cross) before it kills them; nonzero: entering kills. Kind 0, 1 or 2 only picks the splash and death effects (actor types 477 / 405, 363 / 364, 507 / 508). |
| `"booster"` | 4 | `[]` | none: a booster pad (below) |
<!-- END conventions:grounds -->

### Water, lava and other hazards

Water, lava, acid and the like are **hazard ground**: give the pool's
material `indigo_ground = "hazard"` (a String), or just name the material
`Hazard...` (`HazardWater`, `hazard_lava`). Every triangle with that material
becomes a trigger region the player is caught in, as in the real levels'
water. Nothing about the look is special: draw the surface with any colour or
texture you like.

The ground code lives on the collision triangles, so a hazard surface has to
stay solid: an `indigo_collide = false` material, or an object with
`indigo = "render"` (or a `-nocol` name), draws the water but the player falls
through it and is never caught. To draw one surface and catch the player on
another, give the hazard material to a `collision` mesh (`indigo =
"collision"` or a `-col` name) just above or level with the drawn one.

`indigo_trigger_data` (an Integer Array, Array Length 2) picks how it hurts:
`[0, 0]`, the default, costs one health and gives the player about a second
to jump out; `[1, 0]` kills on contact. Use a separate material per
behaviour: each distinct ground is its own trigger region (at most 63 per
level).

### Booster pads

A **booster pad** speeds a charge into a supercharge: give a downhill ramp's
material `indigo_ground = "booster"`, or name the material `Booster...`. A
charge (Square) held on it gains speed as it drops, and once it is fast
enough it becomes a supercharge, which carries on along the flat for as long
as Square is held and breaks what it hits. Speed comes from the drop, not the
pad: a charge reaches a supercharge after about 2.2 m of it, so give the ramp
at least that (`levels/objects` drops 3 m over 6 m). Flat booster ground does
nothing on its own. As with hazards, the ground has to be on solid
triangles.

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
`health`, `lives`, `key` (0 none, 1 carried, 2 its chest opened, 3 the
chest's reward taken), `vis_zone`, `state` (a `SPYRO_ST_*` name such as
`"IDLE"`), `airborne` (true / false), `x_between` / `y_between` / `z_between`
(the player's centre, inclusive). Over the whole run (a probe every 25
VSyncs): `seen_states` (states some probe was in, `["SUPERCHARGE"]`), `gone`
(actors despawned by the end: broken, collected, killed) and `intact`
(`[["MetalChest", 325]]`: still there at that VSync's probe). Every run also
has to reach gameplay, not crash or hang, and end with the player standing
on the `end_z` floor.

## Engine limits

- **Collision triangles** span at most 4080 units on each axis; the importer
  cuts bigger ones on a 2 m world grid (more triangles, same shape). Faces
  sharing an edge with a cut triangle are cut at the same points, so no seams
  open. Keep the mesh's own vertices merged too: a vertex in the middle of a
  neighbour's edge (a T-junction) shows as a crack in game.
- **Textures**: the level's two texture pages hold 960 32 x 32 slots and 256
  palettes (one per texture). The engine textures take the first four slots,
  each model texture a block of them (a 256 x 256 one takes 64), the world
  tiles one each and each baked UV texture five. A level over budget fails
  with the slots needed and its biggest users.
- **World textures**: at most 128 per level (whole-face tiles plus baked UV
  textures).
- **Actor models**: at most 255 vertices (a flat-shaded box exports 24) and 511 distinct colours; vertices
  within about +-1023 x 2^7 units of the model's origin (the importer picks
  the finest scale that fits).
- **Overlapping coplanar faces** z-fight: cut a hole in the floor under a
  pool rather than laying the pool on top.

## The player

`models/player/player.gltf` is the player, shared by every level on a disc. It
holds three mesh objects named `body`, `head` and `tail` (the engine's three
body parts; skin them to one armature), feet at the origin, facing +X, and
one action per animation, named after the game's animation ids, lowercased
(open-spyro's `include/spyro_state.h`; id 7 has no name), in id order:
<!-- BEGIN conventions:player-anims -->
`idle`, `walk`, `run`, `stop`, `turn_around`, `jump`, `fall`, `anim_7`, `hurt_tint`, `face_target`, `sidestep_l1`, `sidestep_r1`, `charge`, `charge_bonk`, `teeter`, `hurt`, `glide`, `glide_drop`, `lift`, `fidget_0`, `slide`, `charge_air`, `jog`, `knockback`, `glide_slow`, `supercharge_air`, `hurt_pinned`, `scripted_walk`, `hurt_long`, `knockback_2`, `hazard`, `death`, `death_pinned`, `fly`, `fly_climb`, `fly_dive`, `scripted_hold`, `fidget_1`, `fidget_2`, `fidget_3`, `fidget_4`, `fidget_5`, `fidget_6`, `fidget_7`, `fidget_8`, `supercharge`.
<!-- END conventions:player-anims -->

The starter player animates 13 of them; the rest hold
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
0.5 m from its origin; at most 255 vertices and faces. No textures. Shading
follows Blender's: a face shaded flat is lit by its normal and tinted by the
game (gems by value), ignoring colours, as the disc's gems, keys and letters; a
face shaded smooth is unlit, each corner its vertex colour times the base
colour. `model.toml` may set
`shadow` (drop-shadow size, default 16). The five gems are assets.

## Asset rules

Everything here is original, made for this repo. Nothing from the original game's
data is ever committed, traced or copied into an asset.

The assets in this directory are dedicated to the public domain under
[CC0 1.0](LICENSE); use them for anything, no credit required.
