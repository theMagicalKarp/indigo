# Synthetic-disc assets

Everything the synthetic disc carries that you would want to edit lives here
as plain files: glTF scenes (`.gltf` JSON + `.bin` buffers + `textures/*.png`),
PNG textures and small TOML files. Open them in Blender (or any glTF tool),
edit, save, play. No Python change is needed for a content change.

```
levels/<name>/
  level.gltf, level.bin, textures/*.png   the scene
  scenario.toml                           what `indigo check` plays on it
endings/<name>/
  scene.gltf, scene.bin, textures/*.png   what the game's end plays (below)
  credits.txt                             what its credits say
world/<id>/level.gltf (+ .bin, textures/)  a level of the world disc (below)
world/world.toml, links.toml              the world's other levels; the ways between them
models/actors/<name>/
  model.gltf, model.bin, textures/*.png   an actor model and its actions
  model.toml                              its animation list, hit radius
models/player/player.gltf (+ .bin, textures/)  the player, shared by every level
models/resident/<name>/model.gltf             gems, keys, icons: shared by every level
textures/engine/{player,flame,shadow,sprite,particle}.png
textures/engine/sheen.png                     192 x 128: what shining materials (`indigo_sheen`) reflect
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
| `indigo_sky_dome` | bool | `false` | true: a generated dome of sky chunks round the camera, shaded from `indigo_sky` (under any `sky` meshes); false: the flat colour alone, or the `sky` meshes over it. A level another one leads to (`scenario.toml` `levels`) needs one or the other: a level transition waits on drawing the arriving level's sky chunks |
| `indigo_scale` | float | `1024` | world units per metre |
| `indigo_origin` | int[3] | `[0x10000, 0x10000, 0x2000]` | where the scene's origin lands, `[x, y, z]` world units (z: at least 7 m above the host's death plane; a flight level's x and y: its flight bounds' centre). A hub (10, 20, ..., 60) or level 11, 21 or 22 placing a balloon takes none: it is placed so its spawn stands where a balloon flight sets the player down |
| `indigo_flight_time` | int | `30` | a flight level's clock at the start, seconds (1..59); time bonuses add to it, and at 0 the run ends |
| `indigo_tex_flame` | string |  | a PNG (relative to the scene) replacing the engine's flame texture in this level |
| `indigo_tex_shadow` | string |  | a PNG (relative to the scene) replacing the engine's shadow texture in this level |
| `indigo_tex_sprite` | string |  | a PNG (relative to the scene) replacing the engine's sprite texture in this level |
| `indigo_tex_particle` | string |  | a PNG (relative to the scene) replacing the engine's particle texture in this level |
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
| `portal` |  | mesh | a portal's opening (below): drawn both sides and solid; running into it takes the player to its `level` |
| `sky` |  | mesh | drawn as the sky round the camera, by its vertex colours: only its vertices' directions from the scene's origin count (below) |
| `spawn` | `spawn...` | empty | the player's start, standing here facing the empty's +X |
| `gem` | `gem...` | empty | a gem on the floor here, worth its `value` |
| `actor` |  | empty | an actor (below) |
| `area` |  | empty | another scene, `levels/<scene>`, included with its origin here (below) |
| `point` | any other empty | empty | a named place, for paths and `scenario.toml` |
<!-- END conventions:roles -->

<!-- BEGIN conventions:object -->
| Property | Type | Default | Meaning |
| --- | --- | --- | --- |
| `indigo` | string | its name | the object's role (below); one of `"render"`, `"collision"`, `"model"`, `"portal"`, `"sky"`, `"spawn"`, `"gem"`, `"actor"`, `"area"`, `"point"` |
| `value` | int | `1` | on a `gem`: what it is worth; one of `1`, `2`, `5`, `10`, `25` |
| `indigo_zone` | int | `0` | a mesh's visibility zone (0, 1, ... with no gaps): while the camera is over a zone's ground, only the zones it sees are drawn |
| `indigo_sees` | int[] | its own zone | the zones drawn from this mesh's zone (the union over the zone's meshes) |
| `indigo_glow` | int[3] | no glow | a mesh's colours fade to this one, `[r, g, b]` (128 its texture's own brightness), the farther its animation takes it from its first key |
| `indigo_glow_with` | string | it moves, glowing by its own animation | on a mesh with an `indigo_glow` that stays put: the moving object it glows with, or itself, its own animation then only making it glow |
| `level` | int |  | on a `portal`: the level id it leads to (required) |
| `sky` | int[3] | `[96, 128, 192]` | on a `portal`: the destination's sky colour, `[r, g, b]`, shown (as a dome) as the player goes through when the disc lacks the destination; else the portal shows that level's own sky |
| `scene` | string |  | on an `area`: the scene of `levels/` it includes (required) |
| `pace` | int | `0` | on a point of a path runner's or the warlord's `path`: how fast (world units a frame, a multiple of 4) it runs there; 0 its own speed |
| `leap` | string | none | on a point of a path runner's or the warlord's (his escape's) `path`: the jump it takes off for it with: `low`, `mid` or `high` |
<!-- END conventions:object -->

**Actors** face the empty's +X. Their properties:

<!-- BEGIN conventions:actor -->
| Property | Type | Default | Meaning |
| --- | --- | --- | --- |
| `type` | int |  | the actor type id (required) |
| `model` | string | the type's (below) | what the type draws with: a model asset (`actors/walker`) or an `indigo = "model"` mesh in the scene (`WalkerModel`) |
| `anims` | names | the model asset's `model.toml` | the action per model animation (`""` keeps the rest pose), padded with rest poses to the type's animation count |
| `anim_count` | int | the type's (below), else as many as `anims` | the model animations the type plays |
| `path` | names |  | a path actor's route: the objects it walks between. A cycling flight target's: up to four routes, `;` between them (`"A, B; C, D"`), flown in turn. A loot thief's: two (its way in; the loop it flies) or four (its ring; the cross path from the ring's first point to its last; the spur from its first out to where the thief hovers; the spur from its last). The masked healer's: four (his first place; the way to his second; the way to his third; two points the camera watches those from). The storm wizard's: four (the way to his second place; the way to his third; his round at the second; his round at the third). The jester's: seven, one a hop, each ending where he rests (of up to 3, 3, 1, 3, 1, 2 points and, the last, any number) |
| `state` | string | the type's (below) | any other actor's state block, as hex bytes |
| `key` | string | the scene's only key | a locked chest's key: the key actor's name |
| `cutscene` | bool | `true` | a wisp statue's: false frees the wisp at once, without one |
| `wisp` | string | `"actors/wisp"` | a wisp statue's freed wisp: a model asset, whose `model.toml`'s first action plays through the cutscene |
| `camera` | string | a swing round the wisp | a wisp statue's cutscene camera: an animated empty, looking along its +X through its action |
| `banner` | int | `0` | a wisp statue's banner: which of the host game's names it shows |
| `height` | int | `0x2000` | a whirlwind's: how far above its empty it lifts the player, world units (more than 0xd64) |
| `radius` | int | `1024` | a whirlwind's: how near its empty (across) the player is lifted, world units |
| `armored` | int | `0` | a breakable wall's: 1 for the armored kind, which only a supercharge breaks. A hatch's: 1 the sealed kind, holding a mine (only a charge opens it); one of `0`, `1` |
| `loop` | int | `0` | a path walker's: 1 walks its `path` as a ring, wrapping at its ends; 0 turns back there; one of `0`, `1` |
| `drives` | string |  | a flame trigger's, flame switch's, sequenced prop's, war drum's, singing path walker's, reward burst's, humming bell's, vault key's, hub path gate's, villager's, boulder thrower's, gatekeeper's, lantern's or flame flight target's: an animated mesh object; the animation moving it stands still until the actor starts it |
| `sequence` | string | the scene's only sequenced prop | a pressure switch's: the sequenced prop it cues |
| `slot` | int | 0 for a war drum; none for a roaming ram; 3 for a humming bell | a war drum's: the trigger slot its beats set, 0..9 (the damage ground with that `[slot]` hurts while it is set); also the id of the animation it drives, so no other animation may have it (an undriven one's is 1 + its index). A roaming ram's: the slot that traps it inside its `trap`. A humming bell's: the id of the animation it drives: 3, 4, 5 or 7 |
| `trap` | string |  | a roaming ram's: a mesh object; while its `slot` is set, a ram inside the mesh's bounds (across) is trapped there, and knocked away once the slot clears |
| `wait` | int | `2` | a war drum's: frames before its first beat |
| `reload` | int | 114 for a war drum, 80 for a bomb lobber, 80 for a burst gunner | a war drum's: frames between beats, after each beat's 0x64. A bomb lobber's: frames between its lobs. A burst gunner's: frames between its bursts |
| `post` | int | 0 for a shepherd, 3 for a guard captain | a shepherd's: what it does at its post: 0 guards (swings at a player just above it), 1 runs its `path` with its `group`, then guards, 2 loiters (chases a player who comes near facing it), 3 guards level ground, 4 throws crooks and sends its `partner`, 5 leaps on its `partner`, 6 patrols with its `partner`, 7 patrols, 9 watches (chases a player who lands near), 10 covers its `partner` and `friend`. A guard captain's: 0 stands by its `partner` (a shepherd), 1 is a lookout, 2 carries a leaping shepherd, 3 fights, 4 patrols once its `partner` falls, 5 waits for its `partner` (a villager) |
| `superflame` | int | `0` | a superflame giver's: how long its superflame lasts: 0 0x384 frames, 1 for good, 2 0x30C frames, 3 for good and granted from farther; one of `0`, `1`, `2`, `3` |
| `range` | int | 16 for a swooper, 12 for a charging guard, 0 (none) for a shooter, 12 for a bolt guard, 6 for a two-path runner, 0 for a bolt sentry, none for a lob gunner, 8 for a hooded guard, 8 for a horn lookout, 12 for a guard captain, 0x2ee0 for a boulder thrower, 0x2000 for a lunging guard, 0x1c00 for a fleeing walker | a swooper's: how near (in 1024 units, about metres) the player must come before it dives at them. A charging guard's: how near before it charges them. A shooter's: how near before it wakes and walks its `path` toward them. A bolt guard's: how near before it runs its `path`. A two-path runner's: how near a route's end before it runs it. An unguarded bolt sentry's: how near before it summons its guards. A lob gunner's: beyond how far (world units) it lobs at its `path`'s points instead of the player. A hooded guard's: how near a player rouses it. A horn lookout's: how near before it calls its guard. A lookout guard captain's: how near before it rouses its group. An advancing boulder thrower's or lunging guard's: how near (world units) before it walks its `path`. A fleeing walker's: how near (world units) a player sends it scurrying at them |
| `dive` | int | `-1` | a swooper's: how it dives: -1 weaving to a random side each time, 0 or 1 weaving to one side, 2 straight at the player's height; one of `-1`, `0`, `1`, `2` |
| `stance` | int | `0` | a charging guard's: what it does until it charges: 0 stands facing the player, 1 patrols (walks between random points of its `path`, 2 or more), 2 holds (charges once the player nears its path's second or third point, circling its first). A post guard's: 0 picks the post (its path's two points) nearer the player, 1 patrols its path, 2 watches, 3 ambushes with its `partner` |
| `sing` | int | `120` | a singing path walker's: frames it sings when hit (and 0x50 more) before the animation it `drives` plays back |
| `partner` | string | none: a path guard stands at its path's first point, an escort leads | a power pod's: the automaton it feeds. A boulder thrower's or gatekeeper's (with a `catcher`): the next one up once it is flung. a path guard's: the other path guard of its ring pair, which names it back; the two circle their paths' first point. A formation escort's: the lead escort of its formation (two wings name each lead). An ambushing post guard's: the other ambusher, which names it back. A lookout bog gunner's: the toppling prop beside it; a patrolling one's: the charging guard behind it. A roaming ram's: the lookout bog gunner it runs to rouse. A rock thrower's: the superflame giver it walks after. A shepherd's: the shepherd or guard captain it sends, rides, walks with or covers. A guard captain's: the shepherd it keeps by, or the villager that wakes it. A paired singer's (`role` 2): the other, which names it back. A paired villager's (`role` 2): the villager it talks in turn with, or captain it wakes, which names it back. A lunging guard's: the comet cannon it cues |
| `frees` | string | the scene's only formation escort | a sinking block's: the formation escort it cages, freed when it is struck |
| `leader` | string | a formation escort's: the scene's only whirlwind | a formation escort's: the whirlwind its formation rings, off until the formation breaks away. An escorting carrier's: the carrier it escorts. A charging guard's: the bog gunner it walks after |
| `awake` | int | `0` | a charging ram's: 1 starts it awake, watching; a player facing it within 0x2000 units makes it rear and charge; one of `0`, `1` |
| `guard` | int | `0` | a shooter's role: 0 dozes until the player comes near, 1 stands guard behind its shield from the start; a lunger's guard kind: 1..3 take the spot a flame finds it as home |
| `hits` | int | `1` | a lunger's: the flames it takes before the one that knocks it away, each making it recoil and leap; one of `0`, `1` |
| `balloon` | string | the scene's only balloon | a balloonist's: the balloon he flies the player off in |
| `bonus` | int | the type's: 1 for a ring, 2 for a flame target, else 3 | a flight target's time bonus: the seconds it adds to the clock when taken; one of `1`, `2`, `3` |
| `parent` | string |  | a follower's: the actor (any type) holding its prize until it goes |
| `checkpoint` | string |  | a wisp statue's: the checkpoint it stands on, which takes no touch until the wisp is freed and is then where the player comes back |
| `armer` | string | the scene's only wisp statue | a save host's: the wisp statue whose rescue arms it |
| `anchor` | string | the scene's only checkpoint | a save host's: the checkpoint the player stands still at to open the save menu |
| `respawns` | int |  | a respawner's: the type of actor it brings back home once gone and far from the player |
| `period` | int | 300 for a respawner, 90 for a humming bell, 160 for a power pod | a respawner's: frames between its rounds; a humming bell's: frames between its hums; a power pod's: frames it stays open |
| `link` | string |  | a patrol ward's: the actor (any) whose going ends its ring round its `path`'s first point. A soldier's: its post (a breakable prop), which it runs to and hides in (`role` 5, 6), or its fireball cannon (`role` 2, 3, 6, 8). A fireball cannon's: its crew (a soldier naming it back). A post grabber's or alarm sentry's: the lantern it keeps by. A comet cannon's: the actor whose fall frees it to the player. A hatch carrier's: its hatch. A mount's or carried thrower's: the floating barrel or mine it holds, and the barrel's or mine's: its holder, each naming the other. A superflame giver's: the rock thrower that must be gone before it grants |
| `rival` | string | none | a dueling soldier's (`role` 3): the soldier it duels; a gunner's (`role` 8): the gunner taking turns with it. A fireball cannon's: the cannon it duels (which names it back) |
| `friend` | string | none | a villager's: the actor (any) it sparkles at, and turns to (`role` 1). A covering shepherd's (`post` 10): the second it covers |
| `talk` | int | `8` | a chatting villager's (`role` 0): how near (in 1024 units) it talks |
| `flee` | int | `3` | a villager's (`role` 1, 2): how near (in 1024 units) the player sends it running |
| `view` | int | `0` | a villager's: how near (in 1024 units) a player facing it while it talks pulls the camera in |
| `captain` | string | none | a fence guard's: the fence captain that wakes it (once the player enters its `trigger` mesh's bounds), after the guards before it in the scene |
| `names` | int | `10` | a portal name's: the level id whose name it spells |
| `sound` | int | `0` | an ambient sound's: 0 a brook, 1 birds, 2 a bird flying along its `path`, 3 frogs, 4 chimes, 7 a waterfall, 8 a portal's hum, 9 a whirlwind; one of `0`, `1`, `2`, `3`, `4`, `7`, `8`, `9` |
| `lock` | string | the scene's only vault lock | a vault key's: the lock (type 185) it opens |
| `held_by` | string | the scene's only one | a vault key's: the lane runner, loot critter or loot thief to beat for it |
| `emerges` | string |  | a loot thief's: an animated mesh object; the thief comes out once its animation has started |
| `opens` | int | `0` | a hub path gate's: the path its animation is: 0 (to level 62), 1 (to 63) or 2 (to 64) |
| `awaits` | string |  | an exit-gated prop's: the actor (any: a gem, an enemy) that must be gone before it starts. The warlord's: the vault key whose taking sends him running |
| `rides` | int | `0` | a chunk operator's: 1 rides the moving floor under it (which it `drives`), keeping it going; one of `0`, `1` |
| `escorts` | int | `0` | a carrier's: 1 (left) or 2 (right) escorts its `leader`; 0 leads; one of `0`, `1`, `2` |
| `freezes` | int | `0` | The jester's: 1 holds the player while he hops |
| `catcher` | string |  | a boulder thrower's or gatekeeper's: the automaton flinging it |
| `calls` | bool | `false` | a villager's (level 31 only): true has its `friend` sound as the animation it `drives` starts from a halt; one animation of a level, whoever drives it |
| `circles` | string |  | a boulder thrower's: the gatekeeper it circles (two at most do), which sends it at the player |
| `restart` | string |  | an armed gunner's (one with a `trigger`): one mesh object or two (`,` between them); the level starting (or starting again after a lost life) with the player within one's bounds, it walks its `path` at once |
| `captive` | string |  | a sorcerer's: the villager it holds, casting at it from its `path`; the villager names it back (`captor`) |
| `captor` | string |  | a villager's: the sorcerer holding it, which names it back (`captive`) |
| `circling` | int | `0` | a superflame giver's: 1 circles its `path`'s first point until its `link` is gone or lets it go; one of `0`, `1` |
| `shot_by` | string |  | a roaming ram's: the bolt guard that shoots it (its rams in scene order), as the player comes within the guard's `range` |
| `hops` | names |  | a boulder thrower's or gatekeeper's: two mesh objects; it stands at the first or the second point of its `path`, whichever's bounds the player is in (across) |
| `ready` | int | `0` | a boulder thrower's or gatekeeper's with a `catcher`: 1 walks up to him at once, 0 once the one naming it its `partner` was flung |
| `gives` | string |  | The warlord's: the follower whose prize drops as he is first flamed |
| `doorway` | string |  | The warlord's: a mesh object; he waits at his escape's door until the player is in its bounds (across) |
| `alert` | int | `0` | a boulder thrower's or gatekeeper's: 1 rouses its whole `group` once roused itself; one of `0`, `1` |
| `advance` | int | `0` | a boulder thrower's or lunging guard's: 1 walks its `path` once the player comes within `range` (world units); one of `0`, `1` |
| `wake` | int | `0` | a snowball thrower's: how near (in 1024 units) the player wakes it; a fence guard's: 1 awake from the start, 0 asleep; a boulder thrower's or gatekeeper's: 1 roused from the start, 0 idle until its group is |
| `steady` | int | `0` | a lantern's: 1 keeps it dark until struck (else it lights and goes out by turns); one of `0`, `1` |
| `target` | string |  | a cannon's: the actor (any) its shot strikes as a supercharge at its path's end. A bolt caster's: the actor (any) it casts at while the player is away. A humming bell's or chunk operator's: the actor (any) its sparks stream to. A runner spawner's: the actor (any) its runners pop on, nudging it |
| `gem` | string | none | a catapult's: the gem it flings to where the gem was placed |
| `turn` | int | `32` | a path guard's: which way a ring pair circles its point (-32 the other way); one of `32`, `-32` |
| `delay` | int | 0; 1 for a power pod; 60 for a vault timer | a path guard's: frames it holds its first throw once the player is near; a power pod's: seconds before it first opens; a vault timer's: how many ticks into the lift the ending starts, the last 16 fading out |
| `owner` | string | none: always on (a tethered guard: free) | a whirlwind's: the key, wisp statue or gem worth 1 it stays off until taken or freed; a tethered guard's: the actor (any) it stands frozen until gone |
| `idle` | int | `0` | a whirlwind's: 1 keeps it off until the player comes near, and it idles again a while after each lift; one of `0`, `1` |
| `watch` | int | `0x1d4c` | a sorcerer's: how near its watch point (its `path`'s first point; world units) the player sets it casting |
| `guarded` | int | `1` | a bolt sentry's: 1 has its guards out from the start; 0 summons them once the player comes within its `range`; one of `0`, `1` |
| `sweep` | int | `20` | a sweep gunner's: how fast it sweeps its fire (-0x14 starts the other way) |
| `rouses` | string | a horn lookout: the scene's only hooded guard; a guard lookout: none | a horn lookout's: the hooded guard it rouses with its horn; a guard lookout's: the idle two-path runner it calls back to its post |
| `car` | string | the scene's only flying car | a car target's: the flying car (or engine) it rides |
| `ward` | string | the scene's only patrol ward | a squire's: the patrol ward it follows round its ring |
| `carries` | string | none | a loot critter's: the actor (any; not the scene's first) it carries on its back |
| `holders` | string | none | a flock leader's: the first gem holder of the chain it sheds one a hit |
| `hoard` | string | none | a flock leader's: the first gem holder of the chain its last hit sheds at once |
| `next` | string | none: the chain ends | a gem holder's: the next holder in its chain |
| `phase` | int | `0` | a bobbing flight target's: ticks into its bob it starts at (0..0x1DF); a bobbing platform's: its bob's start (0xFF the top, 0x80 the bottom); a fleeing walker's: the furthest of its paths A, B, C (1..3) the player has reached as it starts (0: none) |
| `tramples` | int | `0` | a charging guard's: the actor type (besides lurkers) its charge tramples |
| `speed` | int | `0` | a charging guard's: its charge's speed |
| `lurk` | int | `0` | a charging guard's: 1 is gone at once with the player near as it starts; one of `0`, `1` |
| `trigger` | string | none: a gunner stays put; a bolt guard runs at its `range` | a burst, sweep or lob gunner's, bolt guard's or rock thrower's: a mesh object; once the player enters its bounds (across) it walks (runs) its `path`. A bounded soldier's (`role` 4, 10): a chase ends once it enters the bounds. A fence guard's with a `captain`: once the player enters its bounds the captain wakes it (in turn). A fence captain's: once the player enters its bounds its guards go back to sleep. A boulder thrower's: once the player enters its bounds it walks its `path`. A vault key's: where the player uses it, facing its `lock` |
| `cue` | int | `0` | a bolt sentry's: 1 leaps down its `path`, 2 patrols it, once the player comes; one of `0`, `1`, `2` |
| `rider` | string | the scene's only platform rider | a bobbing platform's: the platform rider on it (which names it back as its `platform`) |
| `platform` | string | the scene's only bobbing platform | a platform rider's: the bobbing platform it rides |
| `big` | int | 1 | a bobbing platform's: 1 bobs 4 m, 0 a quarter of a metre. A lunging guard's: 1 the big kind (lunging from far), 0 the small; one of `0`, `1` |
| `role` | int | `0` | a bog gunner's: 0 guards, 1 patrols its `path` with its `partner` (a charging guard), 2 is a lookout by its `partner` (a toppling prop). A soldier's: 0 patrols its `path`, 1 stands guard, 2 runs to its cannon (`link`), 3 duels its `rival`, 4 patrols within its `trigger`'s bounds, 5 wanders and runs to its post (`link`), 6 wanders and runs to its cannon (a type 216: its post), 8 mans its cannon, 9 keeps near home, 10 guards within its `trigger`'s bounds, 11 shoves. A villager's: 0 chats with the player, 1 faces its `friend`, 2 talks in turn with its `partner`. A singing path walker's: 0 sings alone, 2 with its `partner`, 4 opens the first of its two gates still shut |
| `reach` | int | 0x1388 for a rock thrower, 0x1770 for a boulder thrower, 0 for a lunging guard, 0x6000 for a gatekeeper | a rock thrower's or boulder thrower's: how near (world units) a player in its sight sets it throwing. A lunging guard's: how near (world units) the player cues its `partner`, a comet cannon (0: never). A gatekeeper's that throwers circle: how near it sends them |
| `sends_toward` | int | any way | a gatekeeper's that throwers circle: it sends them only at a player this way from it, in degrees counterclockwise from the scene's +X |
| `burst` | int | `1` | a reward burst's: 0: struck, it just goes, driving no animation |
| `command` | int | `0` | a tether keeper's: what it bids the guard it `keeps` once freed: 4 swat it, 5 watch it, 6 rise; one of `0`, `4`, `5`, `6` |
| `keeps` | string | none | a tether keeper's: the tethered guard (bound to an `owner`) it commands |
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
| 1 | portal name | unseen: once the camera comes within 11 m it spells out the name of the level it `names` in floating letters (the resident letter models) on an arc round it, facing the way it faces, and spells it again whenever the camera crosses from its front (within 56 of its facing, 8-bit) to its back (past 71) or back; place one by a portal | 0 | none | 10, 20, 30, 40, 50, 60 | `render_list` `32`, `update_dist` `16`, `frame_rate` `0`, `cull_radius` `0` |
| 5 | static prop | stands there, playing its model's animation round and round | 1 | `actors/bush` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 6 | static prop | stands there, playing its model's animation round and round | 1 | `actors/reeds` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 9 | exit whirlwind | stepped into, lifts the player up and back to the hub (level `indigo_level` / 10 * 10), which the disc must carry | 1 | `actors/exit_whirl` | 11..14, 21..24, 31..34, 41..44, 51..54, 61, 62, 64 | `render_list` `32`, `cull_radius` `48`, `update_dist` `96` |
| 10 | path patroller | waits until the player comes within 0x1400 units (level with it), then flees round its `path` (a ring) to the neighbouring node leading away from them, and waits there; the others of its `group` (numbered from 0) waiting at the same node flee with it. Any hit knocks it away (its last animation plays out) and it drops `drop_kind` | 4 | `actors/path_patroller` | 10, 11 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 11 | timed emitter | unseen: gives off a drifting mote now and then (every 0..0xE frames) where it stands | 0 | none | 10, 30, 31 | `render_list` `32`, `update_dist` `16`, `frame_rate` `0`, `cull_radius` `0` |
| 13 | follower | unseen: a prize its `parent` (any actor: a chest, a breakable rock, a boulder, an enemy) holds. Once the parent goes (broken, opened, knocked away) the followers it holds drop their `drop_kind` in turn, 9 frames apart, each with a higher tone, landing on the ground below where each stands (within 0x1000 units; else scattered about): a parent holds as many prizes as it has followers, besides its own `drop_kind` | 0 | none | 11, 12, 14, 20..24, 30..32, 34, 40, 41, 43, 44, 50..54, 60..64 | `kill_group` `125`, `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0`, `drop_kind` `85` |
| 14 | extra life | a 1-up lying here: touching it adds a life | 1 | `actors/extra_life` | any | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `tint_mode` `12` |
| 15 | companion food | a pickup lying here; every 20 collected make a 1-up | 1 | `actors/companion_food` | 10..15, 20..25, 30..35, 40..45, 50..55, 60..64 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `tint_mode` `1` |
| 18 | pressure switch | a pad on the floor: stepped on, it cues its `sequence` (one of the 5 switches each prop needs); stepping on one again resets them all. The pads blink while the prop's animation plays | 2 | `actors/pressure_switch` | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 23 | patrol ward | without a `path` it stands guard, facing the player, and walks at one within 0x2000 units (and 0x320 up or down), going home once they look away a while or it strays 0x2800; with a `path` it walks it, turning about at each point; with a `link` too it circles its path's first point (as far out as the second) until the linked actor goes, then walks the path. Any of them shoves a player within 0x800 ahead with its shield, knocking them back (a health). A charge knocks it spinning and it lies dazed, stirring now and then; a flame burns it (dazed or not) and it bursts, and so does a dazed one once the player is 0x2800 away. Any hit drops `drop_kind` | 10 | `actors/patrol_ward` | 13 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 28 | bog gunner | guards, turned to the player; the first time they come within `range` (in 1024 units; not charging) it advances on them for 0x78 frames or until within 0x3E8, then blasts; at a player within 0x514 it blasts every 0x78 frames, its model's `[hurt]` sphere hurting them. A lookout idles until a player comes within 0x640 while its partner prop stands, starts and guards; a roaming ram naming it its `partner` has it nudge the prop over, turn to it a while, then guard. A charge or supercharge knocks it away (into water it sinks) and it bursts, dropping `drop_kind` | 10 | `actors/bog_gunner` | 42 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 33 | egg thief | carries a dragon egg (at its model's first vertex): stands taunting or, with a `path` (a ring), runs round it away from the player; a hit frees the egg, which flies to the player and counts | 5 | `actors/egg_thief` | 11, 13, 20..22, 30..33 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `34`, `cull_radius` `32` |
| 35 | bolt guard | turns to face the player; with them within 0xfa0 units (and 0x320 up or down) it winds up and fires a pair of bolts (type 494) from its attach points 0 and 1 every 8 frames for 0x28, each flying 0x2904 straight ahead and hurting the player it meets, then waits 0xb4. With a `path`, once the player comes within `range` (in 1024 units; 0xBB8 up or down), or enters its `trigger` mesh's bounds (across), it first runs the path, stopping at its end or with them within 0xc00, and with it every other in its `group`. Naming it their `shot_by`, roaming rams are its marks: the player within `range`, it shoots them in turn, unless they come within 0x1400. Only a charge or supercharge hurts it: it shatters (shards, type 93), tumbles away and bursts, dropping `drop_kind`; flame only makes it glow | 7 | `actors/bolt_guard` | 41 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 36 | path walker | waits until the player comes within 0x1800 units (level with it), then paces its `path`, at each node heading for the neighbour leading away from the player, and waits again once they are out of range. Any hit kills it (its last animation plays out) and it drops `drop_kind` | 3 | `actors/path_walker` | 30..33 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 42 | static prop | stands there, playing its model's animation round and round | 1 | `actors/toadstool` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 45 | big charging ram | grazes, turning to face the player, and butts a player within 0x5dc units, shoving them away (its model's `[hurt]` sphere knocks them back); then it rests a while. A charge or supercharge knocks it away, dropping `drop_kind`; flame only bounces off | 5 | `actors/big_ram` | 54 | `render_list` `144`, `tint_mode` `1`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 46 | charging ram | grazes, turning to face the player, and butts a player within 0x708 units, shoving them away (its model's `[hurt]` sphere knocks them back); then it rests a while. Awake (`awake` 1) it watches instead and, once a player within 0x2000 faces it with it in the camera's view, rears and charges, butting them once it catches up; it walks home once they look away a while or it is 0x2800 from home. A flame or supercharge knocks it away, dropping `drop_kind`; a charge only bounces off | 7 | `actors/charging_ram` | 54 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 48 | automaton | a boss of two rounds, each lasting while its power pods (type 65: `group` 2, then 3) stand; no hit hurts him. The camera follows him while a player within 0x6400 units (0x578 up or down) is not charging. He turns to the player and, at random, flings a boulder thrower naming him its `catcher` at one 0x2000..0x6400 off, sprays power shots (type 82) ahead or lobs bolts (70) at where they stand; the shots hurt and knock his own pods out too. The first round over, his `group` 0 throwers are knocked away and he runs his `path` to its end, rousing `group` 1; the second beats him and he drops `drop_kind`. The animations he `drives` (up to two objects, `;` between them) play as each round ends | 14 | `actors/automaton` | 44 | `kill_group` `126`, `render_list` `32`, `cull_radius` `64`, `update_dist` `38`, `ot_bias` `4`, `gate_chunk` `255`, `ground_code` `-0x80000000` |
| 49 | exit-gated prop | unseen: once the player has left level 11, 12, 13 or 14 by its exit and the actor it `awaits` is gone (collected, killed), it plays the animation it `drives` to its last key while they are within 0x4000 units, and back once they are past 0x4800; again as they return. With level 14 visited it starts at its last key | 0 | none | 10 | `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0` |
| 50 | post grabber | keeps by its lantern (`link`): while the lantern is dark, a grabber watching the player from its post; one on the ground in front of it within 0x1800 units (not charging) it rushes and, within 0x5dc, seizes, holding them up before it, and throws them back out, knocking them back (a health), then walks back to its post. Only one of its `group` engages at a time. Once the lantern is lit it stands down as a lookout (type 51, drawn with `actors/grabber_lookout`), which snaps at a player in front of it within 0xc00 and any hit knocks away; once the lantern goes dark again it emerges a grabber, shoving the player clear. A flame or supercharge knocks a grabber away (not while it holds the player). Either bursts, dropping `drop_kind` | 6 | `actors/post_grabber` | 51 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 52 | bomb lobber | turns to face the player; while on screen with the player within 0x2800 units (and 0xA00 up or down) it lobs a bomb (type 55, from its model's first attach point, on its lob's frame 6) at where they stand, once every `reload` frames; a bomb reaching the player hurts them. A flame knocks it away, dropping `drop_kind`; a charge only bounces off | 3 | `actors/bomb_lobber` | 51, 52 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 53 | alarm sentry | keeps by its lantern (`link`), turned to the player; one in front of it within 0x1400 units (0x800 up or down) draws its fire, a flying ember (type 155) skimming at them (a health) now and then. While the lantern is dark nothing hurts it; once it is lit the sentry rouses (type 54, drawn with `actors/roused_sentry`), firing as before, and a charge or supercharge knocks it spinning away to burst where it lands, dropping `drop_kind`. Once the lantern goes dark again it settles back | 4 | `actors/alarm_sentry` | 51 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 61 | sinking block | a cage standing on the floor; any hit frees the escort it `frees` (which flies off along its path) and it sinks into the floor (its last animation plays out), then is gone | 2 | `actors/sinking_block` | 52 | `kill_group` `125`, `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 62 | chasing path guard | walks its `path` round and round from its first point or, without one, stands where it is placed, turning to face the player. Once a player on screen, in its line of sight and within 0x800 units (and 0x800 up or down) is in front of it, it chases them, lunging once it faces them; it gives up after 0x78 frames or out of sight, and walks back to its path (the nearest point) or where it stood. Any hit knocks it away (it bursts once its last animation plays out or it lands) and it drops `drop_kind` | 5 | `actors/chasing_guard` | 52 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 64 | static prop | stands there, playing its model's animation round and round | 1 | `actors/torch` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 65 | power pod | feeds the automaton (its `partner`): it opens after `delay` seconds, four rings (type 210) rising over it and, in his round (`group` 2 his first, 3 his second), shots (82) flying to him, for `period` frames, then stays shut a second for each pod of its group still standing. Shut or opening, a charge breaks it (shards, type 93); a thrower he flings, or his own shots, break it at any time. It drops nothing | 3 | `actors/power_pod` | 44 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ot_bias` `2` |
| 66 | tethered guard | crouches, turned to the player; with them within 0x1770 units (and 0x5DC up or down) it rises and guards, looking about now and then, and at one within 0xfa0 slams down at them (its model's `[hurt]` sphere crushing and pinning them, holding a moment after a pin); it lowers once they are 0x1b58 off. With an `owner` it stands frozen (unhurt) until that actor goes, then stirs. A flame or supercharge knocks it away and it bursts, dropping `drop_kind` | 10 | `actors/tethered_guard` | 33 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 74 | static prop | stands there, playing its model's animation round and round | 1 | `actors/torch` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 78 | car target | rides its `car`'s first attach point, turned as it turns (where it stands is ignored). A flame strikes it: it bursts into 9 shards (types 359..361) and blasts all within 4096 units as a supercharge would, so its car (and any car, engine or car target near) goes too; taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 1 | `actors/car_target` | 15, 55 | `render_list` `63`, `cull_radius` `80`, `update_dist` `255` |
| 80 | static prop | stands there, playing its model's animation round and round | 1 | `actors/column` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 88 | formation escort | hovers where it stands, caged, until the sinking block that `frees` it is struck; then it flies its `path` (32 updates from point to point), and from its last point rings its `leader` whirlwind (1536 units out, 512 above its empty), in its formation's place. A formation is a lead (no `partner`) and two wings naming it as their `partner`, all three with one `leader`, which stays off until the formation breaks: once both wings hold their places and the player comes within 6144 units of the whirlwind, the three spiral up and away, bursting into streaks, and the whirlwind starts. The three are an activation `group` of their own: all move while the player is near any of them | 1 | `actors/escort` | 52 | `kill_group` `126`, `drop_kind` `0`, `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 91 | comet cannon | lobs a comet (type 104, drawn as a fading trail, dropping sparks, type 77) at a lunging guard that cues it, blasting it. Once its `link` is gone, flamed from behind it lobs a comet ahead, at the best target in a narrow cone within 0xAFFF units (anything a hit reaches); a comet blasts all it passes within 0x258. With the player at its side it holds the camera on itself | 4 | `actors/fireball_cannon` | 50 | `render_list` `32`, `cull_radius` `56`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 92 | lunging guard | faces the player; the big kind (`big` 1) lunges at one within 0x1F40 units (0x190 up or down), striking (its model's `[hurt]` sphere crushing them) once close, then rests; the small kind lunges at one within 0x5dc, butting them back. Pacing (`advance` 1), once the player comes within `range` it walks its `path` to its end (stopping with them within 0xC00). With a `reach`, once the player comes within it its `partner` (a comet cannon) lobs a comet at it, and the comet's blast turns it the other kind (a small one bursts and swells big, a big one dwindles and bursts small). Any hit knocks it away (a big one shrugs off a charge), it spins away and bursts, dropping `drop_kind` | 8 | `actors/lunging_guard` | 50 | `render_list` `32`, `cull_radius` `64`, `update_dist` `28`, `ground_code` `-0x80000000` |
| 100 | boulder thrower | idles until roused (`wake` 1: watching from the start), by its `group` (once one with `alert` 1 is roused) or a gatekeeper's. Watching, it turns to the player and, with them in sight within `reach` (0x1F4 up or down), picks up a boulder (type 57) and hurls it, rolling along the ground at them; it bursts on the player (knocking them back), a wall or after 0x78 frames; it rests 0x78 frames (type 102: 0x50) between throws. Advancing (`advance` 1), or once the player enters its `trigger` mesh's bounds, it walks its `path` to its end, throwing at a player within 0x1400. Any hit knocks it away (type 102: not a flame alone), dropping its boulder, and it bursts, dropping `drop_kind`. With a `catcher` it does none of that: once `ready` (in `group` 1, once the automaton's second round starts) it walks its `path` from the first point ahead of it (facing one within 90 degrees, or it never finds its way) round to its first, turns to him, leaps into his hands and is flung at the player, knocking them back; it breaks power pods in its way. One that `circles` a gatekeeper waits by it; the player near, it walks round it to the side they are on, and at the gatekeeper's swing hurtles at them. With `hops` (two meshes) it stands at the first or second point of its `path`, whichever mesh's bounds the player is in. As one with `alert` 1 is roused, the animation it `drives` (if any) plays to its end | 8 | `actors/boulder_thrower` | 43 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 101 | gatekeeper | idles until roused (`wake` 1: at once), by its `group`: roused it rises and, with `alert` 1, rouses its whole `group` too (type 170 does neither). Then it watches the player and, within 0x1c00 units, stalks them, swiping at one within 0xd48 (and 0xC8..0x577 above its feet) on frames 6..9 of its swipe, knocking them back, then resting 0x78 frames; past 0x2400 it watches again. A flame or supercharge knocks it away and it bursts, dropping `drop_kind`. While a boulder thrower or two `circles` it, it only watches: with the player facing it within `reach`, it swings, sending each at them in turn. A `catcher`, `hops` and what it `drives` are as a boulder thrower's | 9 | `actors/gatekeeper` | 43 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 102 | boulder thrower | idles until roused (`wake` 1: watching from the start), by its `group` (once one with `alert` 1 is roused) or a gatekeeper's. Watching, it turns to the player and, with them in sight within `reach` (0x1F4 up or down), picks up a boulder (type 57) and hurls it, rolling along the ground at them; it bursts on the player (knocking them back), a wall or after 0x78 frames; it rests 0x78 frames (type 102: 0x50) between throws. Advancing (`advance` 1), or once the player enters its `trigger` mesh's bounds, it walks its `path` to its end, throwing at a player within 0x1400. Any hit knocks it away (type 102: not a flame alone), dropping its boulder, and it bursts, dropping `drop_kind`. With a `catcher` it does none of that: once `ready` (in `group` 1, once the automaton's second round starts) it walks its `path` from the first point ahead of it (facing one within 90 degrees, or it never finds its way) round to its first, turns to him, leaps into his hands and is flung at the player, knocking them back; it breaks power pods in its way. One that `circles` a gatekeeper waits by it; the player near, it walks round it to the side they are on, and at the gatekeeper's swing hurtles at them. With `hops` (two meshes) it stands at the first or second point of its `path`, whichever mesh's bounds the player is in. As one with `alert` 1 is roused, the animation it `drives` (if any) plays to its end | 8 | `actors/boulder_thrower` | 44 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 105 | static prop | stands there, playing its model's animation round and round | 1 | `actors/flower` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 109 | carrier | hovers near a player within 0x3000 units of where it stands or of its paths. Once they fall below height 0x9358 (1.41 m under the scene's zero, unless it sets `indigo_origin`) it grabs them, carries them home and on along its `path`'s first route, drops them at its end and flies home. Its later routes (up to three, `;` between them) lead home from elsewhere: it takes the one passing nearest the player. An escort trails its `leader`, flying beside the player while it carries them | 3 | `actors/carrier` | 32 | `render_list` `32`, `cull_radius` `32`, `update_dist` `127` |
| 110 | save host | hidden until its `armer` (a wisp statue) is freed, with the player once 0xa00 units from its `anchor` (a checkpoint, usually the statue's); then, with the player within 0x2000 (and 0x800 up or down), it pops in where it was placed (spinning and shrinking in), and hovers there, bobbing, gliding now and then to a point near the anchor on the player's side. A player standing still within 0x400 of the anchor (and 0x200 up or down) once it has settled opens the save menu (save the game, replay the rescue, continue), and it pops out; it pops out too once they are 0x2400 away. Place it above its anchor (the originals' stand 0x400 over it) | 1 | `actors/save_host` | 10..14, 20..24, 30..34, 40..44, 50..54, 60..62 | `kill_group` `125`, `render_list` `32`, `cull_radius` `0`, `update_dist` `16`, `drop_kind` `255`, `ground_code` `-0x80000000` |
| 113 | rearing critter | rears up and shoves the player back; flame or charge knocks it away, and it drops `drop_kind` (255: companion food, a butterfly or a 1-up) | 11 | `actors/ram` | 11 | `render_list` `32`, `ground_code` `-0x80000000` |
| 114 | path enemy | walks its path; flame or charge it | 10 |  | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `96`, `ground_code` `-0x80000000` |
| 115 | hammer guard | stands turned to the player; with them within 0x2000 units (and 0x5DC up or down) it raises its hammer and watches, and slams it down at one within 0xBB8: its model's `[hurt]` sphere pins them (a health), and it gloats. It lowers its hammer once they are 0x2400 away. Only a flame or supercharge knocks it away, and it bursts, dropping `drop_kind` | 9 | `actors/brute` | 12 | `render_list` `32`, `cull_radius` `40`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 121 | sentry | watches the player from its post; once they come within 0x2800 units (and 0x5DC up or down) it circles in on their flank and, within 0xed8 and lined up, lunges, knocking them back (a health) within 0x5dc unless they are charging, and swings the camera round to it; then it skids to a stop and walks home. It gives up when the player turns away or it strays 0x2800 from home. One sentry of a scene engages at a time. Any hit knocks it spinning away and it bursts, dropping `drop_kind` | 5 | `actors/sentry` | 11 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 122 | lantern | lights up and goes out by turns, every 0x78 frames, its glow growing and fading (with `steady` 1 it stays dark). Any hit lights it with a burst of flame (type 124), and it stays lit 0x1c2 frames, then a last flame puts it back to its turns. The animation it `drives` (if any) plays to its end as it lights, and back as it goes out. Nothing breaks it | 7 | `actors/lantern` | 51 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 126 | singing path walker | turns to watch a player within 0x2000 units; within 0x1000 it walks round its `path` (a ring, a leg every 16 frames), and once they are out of reach it rests at the next point, facing them. Any hit makes it sing, unhurt: once its struck animation plays out it plays the animation it `drives` to its end, sings `sing` frames and 0x50 more, then plays it back and settles, taking hits again. Two of a pair (`role` 2) share the animation: one singing plays it to its middle key, the other joining in within the song to its last, and it plays back as the first song ends, ending both. A two-gate singer (4) plays the first of its two animations, or, that one moved, the second. Both of these sing 0x1c2 frames | 13 | `actors/singer` | 50, 54 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 127 | static prop | stands there, playing its model's animation round and round | 1 | `actors/crystals` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 128 | static prop | stands there, playing its model's animation round and round | 1 | `actors/statue` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 129 | charge-reactive prop | solid; a charge plays its reaction animation once | 2 | `actors/charge_prop` | 12, 51 | `render_list` `32`, `ot_bias` `2` |
| 130 | big lunging guard | faces the player; the big kind (`big` 1) lunges at one within 0x1F40 units (0x190 up or down), striking (its model's `[hurt]` sphere) once close, then rests; the small kind lunges at one within 0x4b0, butting them back. Pacing (`advance` 1), once the player comes within `range` it walks its `path` to its end (stopping with them within 0xC00). With a `reach`, once the player comes within it its `partner` (a comet cannon) lobs a comet at it, and the comet's blast turns it the other kind (a small one bursts and swells big, a big one dwindles and bursts small). A charge or supercharge (a big one shrugs off a charge) knocks it away, it spins away and bursts, dropping `drop_kind` | 8 | `actors/big_lunging_guard` | 50 | `render_list` `32`, `cull_radius` `64`, `update_dist` `28`, `ground_code` `-0x80000000` |
| 134 | rock thrower | watches the player and, with them in its sight within `reach` (and not much above it), throws a rock (type 135) at them every 0x28 frames or so: the rock skims the ground straight on and bursts into rubble (types 458, 459) on striking a wall or the player (knocking them back) or after 0x5B frames. With a `trigger` (a mesh object) and a `path`, once the player enters the mesh's bounds it walks the path, turning to them at its end. With a `partner`, a superflame giver, it walks after it, throwing nothing, until the player enters its `trigger`'s bounds. Any hit knocks it away, dropping its rock, and it bursts, dropping `drop_kind` | 5 | `actors/rock_thrower` | 53 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 136 | breakable wall | stands across the way it faces (its four parts, type 132, block and take the hits up to 0.8 m above its empty); any hit, or with `armored` only a supercharge, blows it into rubble | 2 | `actors/breakable_wall` | 53 | `kill_group` `125`, `render_list` `32`, `cull_radius` `40` |
| 137 | charging guard | until it charges, keeps its `stance`: stands facing the player (0), walks between random points of its `path` (1) or holds still (2); with a `leader` it walks after it, and patrols once it has charged. Standing, following or patrolling, it charges a player on the ground within `range` (in 1024 units; a patroller's or follower's from its path's first point) and 0x320 up or down; holding, once the player comes within 0x5DC of its path's second or third point, circling its first. Lined up within 0xED8 it rams, knocking the player back and hurting them, turns about and walks home, resting a while; it gives up when blocked, when the player turns away or 0x4000 from home. One charging guard of a scene charges at a time; with `tramples` set, its charge strikes lurkers and actors of that type within 0x7d0 ahead as a supercharge would. Only flame hurts it: it is knocked away and drops `drop_kind` | 5 | `actors/charging_guard` | 40, 42 | `render_list` `32`, `cull_radius` `32`, `update_dist` `96`, `ground_code` `-0x80000000` |
| 138 | static prop | stands there, playing its model's animation round and round | 1 | `actors/crystals` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 141 | static prop | stands there, playing its model's animation round and round | 1 | `actors/crystals` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 142 | superflame giver | floats where it stands, turning to the player; walked up to (facing it, within 2700 units, 3400 with `superflame` 3) while no superflame runs, it flies in front of the player under a close camera, casts, and grants the superflame. The player then turns the way it faced when placed and breathes a superflame; a superflame's breath hits as a supercharge does. With a `link`, a rock thrower, it grants nothing until that is gone; `circling` 1, it goes round its `path`'s first point meanwhile, and not, it walks the path to a new home once the thrower naming it its `partner` is struck or sees the player | 3 | `actors/superflame_giver` | 53 | `render_list` `32`, `cull_radius` `32`, `update_dist` `255` |
| 145 | burst gunner | turns to face the player; with them within 0x1388 units, it in the camera's view and they higher than its feet, it fires a burst of shots (type 156, from attach point 0, spread a little) that knock them back (a health), once every `reload` frames. With a `trigger` (a mesh object) and a `path`, once the player enters the mesh's bounds (across) it walks the path (turning at its end) until they come near; with a `restart` too, it walks at once if the level starts with the player within that. Any hit knocks it away (into water it sinks) and it bursts, dropping `drop_kind` | 5 | `actors/gunner` | 62 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 146 | breakable prop | solid; a flame breaks it (its last animation plays, then it is gone), and so do two supercharges | 3 | `actors/breakable_prop` | 20 | `render_list` `32`, `ground_code` `-0x80000000`, `cull_radius` `56` |
| 147 | sweep gunner | turns to face the player; with them within 0x3400 units (and 0x5DC up or down) it opens fire, a shot (type 156) every other frame, sweeping its aim across them at `sweep` and turning back once it overshoots, until they leave (0x4000); a shot knocks them back (a health). Armed with a `trigger` and a `path`, it walks the path as a burst gunner does. Only a flame or supercharge knocks it away, and it bursts (into water it sinks), dropping `drop_kind` | 6 | `actors/gunner` | 62 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 148 | lob gunner | turns to face the player; at one within 0x9c4 units (0x258 up or down) it swipes (its model's `[hurt]` sphere); farther off it lobs a bomb (type 176) at them every 0x3C frames, which bursts where it lands, knocking a player within 0x8CA back (a health). Beyond `range` (world units; default: never) it lobs at its `path`'s points in turn instead. With a `trigger`, it lobs nothing until the player enters the mesh's bounds, then walks its `path`'s second route (`;` between them) and lobs from its end. Only a flame or supercharge knocks it away, and it bursts (into water it sinks), dropping `drop_kind` | 6 | `actors/lob_gunner` | 62 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 149 | static prop | stands there, playing its model's animation round and round | 1 | `actors/statue` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 150 | jester | a boss of seven hops, each a route of his `path` to the next place. Watching, he throws rocks (type 47) at a player within 0x2800 units whose camera sees him; they hurt. A flame or supercharge sends him on; so does coming within 0x1000 of him, but at his third, fifth and last places, where only a hit does. Hit at the last, he bursts (with no drop). Of the animations he `drives` (up to four objects, `;` between them) the first two start with the level, the third as he is hit at his fifth place, the fourth as he leaves his sixth | 4 | `actors/jester` | 54 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ot_bias` `4`, `gate_chunk` `255` |
| 154 | hatch | holds a floating barrel (`armored` 1: a mine). Any hit (the sealed kind: a charge or supercharge) opens it, releasing its occupant struck alike (a charged mine runs); it closes again once its occupant is gone (lifted or burst) with the player 0x400 and the camera 0xA00 off | 5 | `actors/hatch` | 61 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 157 | flame trigger | flamed, it lights (its last animation holds) and plays the animation it `drives` through, once | 3 | `actors/flame_trigger` | 12 | `render_list` `32`, `ot_bias` `2` |
| 159 | lane runner | watches the player; once they come within 0x1964 units (and 0x578 up or down) it bolts for its `path`'s last point and on round the path, fast at first and slowing as it goes, turning back when the player heads it off, until it arrives at an end, where it watches again (each run starts a little slower). It carries the actor `carries` names. Any hit knocks it away and it bursts, dropping `drop_kind` | 3 | `actors/lane_runner` | 63 | `render_list` `32`, `cull_radius` `40`, `update_dist` `48`, `ground_code` `-0x80000000` |
| 160 | wandering critter A | wanders round its spot and shies from the player; any hit knocks it away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up) | 2 | `actors/critter` | 50..54 | `render_list` `32`, `ground_code` `-0x80000000` |
| 161 | warlord | the last boss. By his home he turns to the player and, once they have been in his `trigger` mesh's bounds and are 0x1800..0x6800 units off (and within 0x3000 of his home), throws volleys of four trail bombs (type 169), each bursting into a shockwave (143) that hurts. Once the player has the vault key he `awaits` and comes facing him within 0x1B58, he makes for the second point of his `path`'s first route, and once they near him runs it to its end, where he swipes at one within 0xE10. Flamed there he plays the first animation he `drives` and runs the second route, waits at its end till the player is in his `doorway` mesh's bounds, plays the second animation and runs the third route. At its end he throws and swipes; flamed there he is beaten, dropping `drop_kind` and the prizes of up to three followers whose `parent` he is, and the game goes on to its ending cutscene and the credits, then to level 60: a scenario's `ending` (`assets/endings/`) and `levels` put them on its disc, and without them the game hangs there | 9 | `actors/warlord` | 63 | `render_list` `32`, `cull_radius` `80`, `update_dist` `80`, `gate_chunk` `255` |
| 162 | cycling flight target | flies its `path`'s 4 routes in turn (`;` between them; fewer repeat), round and round, 10 updates from point to point, banking into its turns; it starts at the point that is itself, if a route names it, else at its first route's first, and from each route's last point flies on to the next route's first. A flame or superflame strikes it: it throws 9 shards (types 359..361), is knocked on, falls and, landing on the ground below, splashes (type 400) and is gone; taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 3 | `actors/cycling_target` | 45 | `render_list` `32`, `cull_radius` `48`, `update_dist` `255` |
| 163 | bobbing flight target | bobs up and down over where it stands (from there to 4 m above, once every 8 s, starting `phase` ticks past the top). A flame or superflame strikes it: it throws off a spinning part (type 232, gone once it lands or after 2 s), is knocked away from the player, falls and, landing on the ground below, splashes (type 400) and is gone{_TALLIED} | 3 | `actors/bobbing_target` | 55 | `render_list` `32`, `cull_radius` `80`, `update_dist` `16` |
| 165 | post guard | keeps its `stance`: picking, once the player comes within 0x1c00 units of one of its two posts (its path's points) and it is not between them, it runs to that post (stopping short with them within 0xC00); patrolling, it runs its path round and, with them within 0x1400, turns to them and shouts (the rest of its `group` too); watching, it waits for them within 0x1800; ambushing, once they come within 0x2000, below it on the ground, it and its `partner` (a moment later) shout and run their paths to the end. Then it hops on the spot facing them, resting crouched (when a flame alone does not hurt it) and readying by turns, and lunges at them within 0x578 (its model's `[hurt]` sphere hurts them), until they are 0x2000 off. A charge, or a flame while it is not resting, knocks it spinning away and it bursts, dropping `drop_kind` | 8 | `actors/post_guard` | 12 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 166 | path charger | walks its `path` back and forth (from its first point on), turning at each end, where it may paw and snort at a player ahead. With the player ahead along the path within 0x1800 units (and not far above it) it charges down the path at them and, reaching them (0x5dc), butts them flying on along it (unhurt); blocked, or the player off the path behind it, it gives up a while. Its armoured brow turns flame aside: only a flame or supercharge from its side or behind hurts it, and it keels over and bursts, dropping `drop_kind` | 8 | `actors/path_charger` | 12 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 170 | gatekeeper | idles until roused (`wake` 1: at once), by its `group`: roused it rises and, with `alert` 1, rouses its whole `group` too (type 170 does neither). Then it watches the player and, within 0x1c00 units, stalks them, swiping at one within 0xd48 (and 0xC8..0x577 above its feet) on frames 6..9 of its swipe, knocking them back, then resting 0x78 frames; past 0x2400 it watches again. A flame or supercharge knocks it away and it bursts, dropping `drop_kind`. While a boulder thrower or two `circles` it, it only watches: with the player facing it within `reach`, it swings, sending each at them in turn. A `catcher`, `hops` and what it `drives` are as a boulder thrower's | 9 | `actors/gatekeeper` | 44 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 171 | flame switch | flamed, it flares and plays the animation it `drives` to its end; flamed again (0x50 frames on) it plays it back. Every flame switch moves every animation flame switches drive | 2 | `actors/flame_switch` | 62 | `render_list` `32` |
| 172 | static prop | stands there, playing its model's animation round and round | 1 | `actors/flower` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 173 | key | touched, the player carries it to the level's locked chest | 0 | resident | 10..15, 20..25, 30..35, 40..45, 50..55, 60..64 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000` |
| 174 | locked chest | opens when the player walks up facing it carrying its key (a supercharge bursts it too); drops `drop_kind` | 1 | `actors/locked_chest` | 11, 12, 20, 21, 23, 24, 30, 40, 43, 44, 52, 54, 61 | `kill_group` `125`, `render_list` `144`, `ground_code` `-0x80000000`, `drop_kind` `87`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 177 | loot thief | hidden until the animation of the object `emerges` names has started (a vault key's, say; one nobody drives has from the start). With a `path` of two routes it flies the first (the camera watching, the player held), then round the second for good, rising towards z 0x61a8 while it heads for the player (so place the scene's `indigo_origin` some 6 m below that). With four (a ring, a cross path and two spurs, as `path` says) it hovers at the spurs' far end until the player comes within 0x2000 units, flies in and laps the ring and cross path, each lap a little slower, and back out once they are 0x3800 off. Flame or supercharge (no plain charge) knocks it down and it bursts, dropping `drop_kind` | 2 | `actors/loot_thief` | 64 | `render_list` `63`, `cull_radius` `80`, `update_dist` `16` |
| 179 | loot critter | faces the player, chattering; once they come within 0x1800 units it flees. With a one-point `path` it runs round that point (0x1800 out) keeping it between them, breaking out the other way when cornered, and stops to watch once they are behind its home; with a longer one it dashes along it away from them, walking on once 0x2800 clear, and stops at an end. It carries the actor `carries` names at its attach point 0. Any hit knocks it flying and it bursts, dropping, with `drop_kind` 0xFF, companion food | 3 | `actors/loot_critter` | 64 | `render_list` `16`, `cull_radius` `32`, `update_dist` `48` |
| 181 | vault key | hangs where it is (a runner whose `carries` names it takes it along) until the actor `held_by` names is beaten; then it spins, and the player takes it by coming within 0x200 units (a loot thief's stays hidden, and is theirs once it is beaten). Once they stand in its `trigger` facing its `lock`, it flies into the lock (Cross skips that) and plays the animation it `drives` to its end | 1 | `actors/vortex_key` | 63, 64 | `ot_bias` `4`, `gate_chunk` `255`, `cull_radius` `32`, `update_dist` `16` |
| 184 | brawler | stands turned to the player; with them within 0x2000 units (and 0x3E8 up or down) it raises its fists and guards, punching one within 0x9C4 every 0x8C frames (its model's `[hurt]` sphere: a health); it lowers its fists once they are 0x2400 away. A flame or supercharge knocks it away: the swooper riding it (type 230) flies off knocked, in a burst of feathers, and it bursts, dropping `drop_kind` | 7 | `actors/brawler` | 21 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 185 | vault lock | stands there: a vault key's `lock`, its keyhole towards +X | 1 | `actors/vault_lock` | 63, 64 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 186 | shooter | a dozer (`guard` 0) dozes, blinking now and then, until the player comes within 0x2800 units (and 0x3E8 up or down) or its `range`; it wakes, turns to them and, with a `range`, walks its `path` toward them until they are within 0x800. Then, as a guard (`guard` 1) does from the start, it turns to the player behind its raised shield, lowers it, aims and, the player in sight within 0x2800 (0x2000 a guard), fires a shot (type 197) from its attach point 0 at them, which knocks them back and hurts them, and raises its shield again. A guard ducks behind it while the player is 0x2000..+0x1C00 away. Its shield turns flame (and any blow but a charge) aside; otherwise any hit knocks it away, dropping `drop_kind` | 13 | `actors/shooter` | 21 | `render_list` `160`, `tint_mode` `1`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 187 | balloonist | walked up to (within 1920 units, facing it while it faces the player, once they have been 4096 units away), it talks and offers a flight in its `balloon` to another hub (level 20, once 10 wisps are rescued; the player picks one): the player boards, the balloon lifts off and the chosen level streams in, where a balloon comes down and sets them on its spawn. A level it may fly to that the disc lacks is a way station: a green with, in a hub, a balloonist who flies them on | 1 | `actors/balloonist` | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 188 | balloonist | walked up to (within 1920 units, facing it while it faces the player, once they have been 4096 units away), it talks and offers a flight in its `balloon` to another hub (level 10; the player picks one): the player boards, the balloon lifts off and the chosen level streams in, where a balloon comes down and sets them on its spawn. A level it may fly to that the disc lacks is a way station: a green with, in a hub, a balloonist who flies them on | 1 | `actors/balloonist` | 20 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 189 | balloonist | walked up to (within 1920 units, facing it while it faces the player, once they have been 4096 units away), it talks and offers a flight in its `balloon` to another hub (levels 10, 20; the player picks one; talked to again short of 5 eggs, he gives a hint, at random: about an egg thief in level 11, 21 or 22 not yet robbed, with a flight there, or about level 40's or 45's, without): the player boards, the balloon lifts off and the chosen level streams in, where a balloon comes down and sets them on its spawn. A level it may fly to that the disc lacks is a way station: a green with, in a hub, a balloonist who flies them on | 1 | `actors/balloonist` | 30 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 190 | balloonist | walked up to (within 1920 units, facing it while it faces the player, once they have been 4096 units away), it talks and offers a flight in its `balloon` to another hub (levels 10, 20, 30; the player picks one): the player boards, the balloon lifts off and the chosen level streams in, where a balloon comes down and sets them on its spawn. A level it may fly to that the disc lacks is a way station: a green with, in a hub, a balloonist who flies them on | 1 | `actors/balloonist` | 40 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 191 | balloonist | walked up to (within 1920 units, facing it while it faces the player, once they have been 4096 units away), it talks and offers a flight in its `balloon` to another hub (levels 10, 20, 30, 40; the player picks one): the player boards, the balloon lifts off and the chosen level streams in, where a balloon comes down and sets them on its spawn. A level it may fly to that the disc lacks is a way station: a green with, in a hub, a balloonist who flies them on | 1 | `actors/balloonist` | 50 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 192 | balloonist | walked up to (within 1920 units, facing it while it faces the player, once they have been 4096 units away), it talks and offers a flight in its `balloon` to another hub (levels 10, 20, 30, 40, 50; the player picks one): the player boards, the balloon lifts off and the chosen level streams in, where a balloon comes down and sets them on its spawn. A level it may fly to that the disc lacks is a way station: a green with, in a hub, a balloonist who flies them on | 1 | `actors/balloonist` | 60 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 193 | wandering critter B | wanders round its spot and shies from the player; any hit knocks it away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up) | 2 | `actors/critter` | 20, 21 | `render_list` `32`, `ground_code` `-0x80000000` |
| 194 | flammable chest | flame or charge breaks it; drops `drop_kind` | 1 | `actors/wood_chest` | 10..14, 20..24, 30..34, 40..44, 50..54, 60..64 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `85` |
| 195 | metal chest | flame only rattles it; a charge breaks it; drops `drop_kind` | 1 | `actors/metal_chest` | 11, 13, 14, 20..24, 30..34, 40..44, 50..54, 60..64 | `kill_group` `125`, `render_list` `144`, `ground_code` `-0x80000000`, `drop_kind` `85`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 198 | charging yak | grazes where it stands, turning to the player; one within 0x1c00 units (and 0x5DC up or down) rouses it, and it watches them, butting one within 0xce4: its model's `[hurt]` sphere pins and hurts them, and a pinned player holds it a moment. It settles back to grazing once they are 0x2000 away. A flame or supercharge knocks it away, dropping `drop_kind` | 10 | `actors/yak` | 23 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 199 | mount | carries its rider (`link`, a floating barrel or mine) raised on its back, facing the player and starting at one within 0x800 units (0x800 up or down). Any hit knocks it away, and so does its rider bursting or running, and it bursts, dropping `drop_kind` | 3 | `actors/mount` | 61 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 200 | hatch carrier | waits by its hatch (`link`) and, each time it waits shut, lifts out its occupant (a barrel or mine) between its hands (attach points 0 and 1), opening it, and throws it tumbling away to its left, 0x1E frames apart; a tumbling barrel pins a player it rolls into. A flame or supercharge knocks it away and it bursts, dropping `drop_kind` | 4 | `actors/hatch_carrier` | 61 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 201 | carried thrower | holds its barrel or mine (`link`) between its hands (attach points 0 and 1): once the player comes within 0x1400 units (0xC00 up or down) it raises it and swings it at one within 0xe00, pinning them (a health), gloating if it lands, and lowers it once they are 0x1600 off. Once its prop bursts or runs it drops it and fights bare-handed, and then a flame knocks it away and it bursts, dropping `drop_kind` | 13 | `actors/carried_thrower` | 61 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 202 | floating barrel | floats where it stands, its centre settled on the ground or water below, solid (a sphere round its centre). A charge or supercharge bursts it at once; flamed, it shakes 1 s first. Bursting, it throws staves and splinters (types 151..153), and its blast knocks a player near it back (a health) and bursts barrels near it, then it is gone. No floor: a player landing on it slides off. Held (`link`, a mount or carried thrower naming it back), it rides its holder, and goes with it | 2 | `actors/floating_barrel` | 61 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 203 | fence guard | awake, it watches the player and, with them in its sight within 0x1194 units (and its `link`, if any, gone), attacks: winding its club round until they come within 0xaf0 (0x7d0 from its flank) and 0x320 up or down, then swinging it down, striking and pinning them; 0xB4 frames between attacks. With a `path` it keeps to the fence between the path's first two points, sliding along it toward the player. Only a supercharge breaks it, into six pieces (type 215) flying apart | 5 | `actors/fence_guard` | 53 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 204 | fence captain | watches the player and wakes its fence guards (those naming it their `captain`) one at a time, in scene order: once the player has entered the next one's `trigger` mesh's bounds (across; 0x7D0 up or down) it sends a wisp (from its attach points 0 and 1) flying to that guard, which wakes on its arrival. A player within 0xdac units (0x418 up or down) draws a volley of three split shots (type 38), after which it walks to another point of its `path`. Once the player enters its own `trigger` mesh's bounds every guard goes back to sleep and it starts over. Any hit knocks it away and it bursts, dropping `drop_kind` | 5 | `actors/fence_captain` | 53 | `render_list` `32`, `cull_radius` `32`, `update_dist` `50`, `ground_code` `-0x80000000` |
| 205 | gem tosser | spins its `gem` (any scene gem; it cannot be taken there) 0x800 units above itself. A charge or supercharge makes it toss the gem toward the player, bouncing to rest where they can take it; it is unhurt | 2 | `actors/gem_tosser` | 23, 24 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 206 | bell | a flame swings it, and it rings, sending out a ripple (type 493), and rings on a while (one ring per 0x50 frames), then settles; any other hit only wobbles it. Solid; nothing breaks it | 5 | `actors/bell` | 21, 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 207 | floating mine | floats as a floating barrel does. A charge sets it running at the best target ahead (anything a hit reaches, within 0x4000 units; unless a carried thrower holds it), bursting on what it strikes; a supercharge bursts it at once, and its blast knocks a player near it back. Held (`link`), it rides its holder. Its empty is its centre: at the floor's height it bursts instead of running | 2 | `actors/floating_mine` | 61 | `kill_group` `127`, `render_list` `144`, `ground_code` `-0x80000000`, `cull_radius` `32`, `update_dist` `16`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 208 | hub path gate | unseen: plays the animation it `drives` to its end once the player has earned the path it `opens`, for good; one already open on a return to the hub plays it as they arrive | 0 | none | 60 | `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0` |
| 211 | snowball thrower | waits, then with the player within `wake` (in 1024 units; default 0x3800 units) circles its post (its `path`'s first point, at the distance it stands from it; speed 0x50) toward them and, with them in sight for 0x1e frames, throws a snowball (type 209, from its attach point 0 on frame 0x17) at them, which hurts them; then circles away, turns its back a while and waits again (or, blocked, aims and throws again). Any hit knocks it away and it bursts, dropping `drop_kind` | 4 | `actors/snowball_thrower` | 23 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 212 | snowball thrower | waits, then with the player within `wake` (in 1024 units; default 0x3800 units) circles its post (its `path`'s first point, at the distance it stands from it; speed 0xb4) toward them and, with them in sight for 0x1e frames, throws a snowball (type 209, from its attach point 0 on frame 0x13) at them, which hurts them; then circles away, turns its back a while and waits again (or, blocked, aims and throws again). Any hit knocks it away and it bursts, dropping `drop_kind` | 4 | `actors/snowball_thrower` | 23 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 213 | circling bird | perches where it stands; with the player within 0x800 units it takes off and circles them for 0x78 frames (0x400..0x5FF out, level with them, calling), then flies home, lands and rests as long. Harmless: its sphere stops nothing. Any hit knocks it out of the air (its last animation plays out), dropping `drop_kind` (a butterfly, as the originals') | 5 | `actors/circling_bird` | 23 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `drop_kind` `16` |
| 214 | soldier | keeps its `role` until the player comes near: a patrol (0) walks its `path`, pausing to look about at each point, and a guard (1) stands; once the player comes within 0x2000 units (0x2800 for a guard, which rouses its whole `group`) it turns, shouts and chases them, shoving one within 0x44c back (its model's `[hurt]` sphere), and walks home once 0x1800 from home. A short-leash one (9) chases a player within 0x1800, giving up 0x1000 from home; a shover (11) only turns to them and shoves. Bounded ones (4 patrols, 10 guards) chase until they enter their `trigger` mesh's bounds (across) or stray 0x3000; struck, their `group` runs for its posts. A to-post one (5) wanders round its spot and, the player near, its `group` shouts and runs for their posts (`link`, a breakable prop): each climbs in, the post wobbling, and hides; once a flame breaks the post it crouches there, popping up at the player whenever they look away. A gunner (8) mans its fireball cannon (`link`), circling it to keep it between itself and the player and, once on screen 0x50 frames, lobs a fireball (type 237) at a player in sight 0x1400..0x3C00 away every 0xB4 frames (its `rival` waiting half that); a cannon runner (2; 6 for a type 214) alerts its group with the player near and runs to man its cannon. A duelist (3) fires its cannon at its `rival`'s in turn, and both turn gunners once the player comes near. Any hit knocks it away and it bursts, dropping `drop_kind`, except in its post (even once the post is gone) | 18 | `actors/soldier` | 20 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 216 | soldier | keeps its `role` until the player comes near: a patrol (0) walks its `path`, pausing to look about at each point, and a guard (1) stands; once the player comes within 0x2000 units (0x2800 for a guard, which rouses its whole `group`) it turns, shouts and chases them, shoving one within 0x44c back (its model's `[hurt]` sphere), and walks home once 0x1800 from home. A short-leash one (9) chases a player within 0x1800, giving up 0x1000 from home; a shover (11) only turns to them and shoves. Bounded ones (4 patrols, 10 guards) chase until they enter their `trigger` mesh's bounds (across) or stray 0x3000; struck, their `group` runs for its posts. A to-post one (5) wanders round its spot and, the player near, its `group` shouts and runs for their posts (`link`, a breakable prop): each climbs in, the post wobbling, and hides; once a flame breaks the post it crouches there, popping up at the player whenever they look away. A gunner (8) mans its fireball cannon (`link`), circling it to keep it between itself and the player and, once on screen 0x50 frames, lobs a fireball (type 237) at a player in sight 0x1400..0x3C00 away every 0xB4 frames (its `rival` waiting half that); a cannon runner (2; 6 for a type 214) alerts its group with the player near and runs to man its cannon. A duelist (3) fires its cannon at its `rival`'s in turn, and both turn gunners once the player comes near. Any hit knocks it away and it bursts, dropping `drop_kind`, except in its post (even once the post is gone) | 18 | `actors/soldier` | 20 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 217 | vault timer | the game's second ending: with all 14000 treasure found, once the player has ridden a lift (a whirlwind, 300) for its `delay`, wherever in the level, the game goes on to its cutscene and the credits, then to level 10, which the scenario's `ending` and `levels` put on the disc | 0 | none | 64 | `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0` |
| 218 | catapult | holds its `gem` (any scene gem) hidden in its cup. A flame swings it (the nearer the player and the more squarely they face it, the harder), and it flings the gem from its cup to where the gem was placed, sparkling as it flies and bouncing to rest there; it swings back and can be flamed again | 1 | `actors/catapult` | 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 222 | ground-tilted prop | on its first frame it settles onto the ground below and tilts to it, standing out along the ground's slope (its facing is the slope's); then it only stands | 1 | `actors/marker_stone` | 11 | `render_list` `32`, `cull_radius` `48`, `update_dist` `16` |
| 223 | ground-tilted prop | on its first frame it settles onto the ground below and tilts to it, standing out along the ground's slope (its facing is the slope's); then it only stands | 1 | `actors/marker_stone` | 11 | `render_list` `32`, `cull_radius` `48`, `update_dist` `16` |
| 224 | ground-tilted prop | on its first frame it settles onto the ground below and tilts to it, standing out along the ground's slope (its facing is the slope's); then it only stands | 1 | `actors/marker_stone` | 11 | `render_list` `32`, `cull_radius` `48`, `update_dist` `16` |
| 225 | fireball cannon | its crew (`link`, a soldier) fires it, turning it on the player; once the crew is down, flamed from behind it smokes 0x3C frames and lobs a fireball (type 237) ahead, at the best target in a narrow cone within 0x6800 units (anything a hit reaches, or a reward burst); a fireball bursts on what it strikes, blasting all within 0x800 as a supercharge would, and hurts a player it meets. With the player at its side it holds the camera on itself | 4 | `actors/fireball_cannon` | 20 | `render_list` `32`, `cull_radius` `56`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 226 | two-path runner | stands guard, turned to the player, swiping at one within 0x44c units (its model's `[hurt]` sphere) every 0x78 frames. With a `path` of two routes (`;` between them) it is armed: once the player comes within `range` (in 1024 units) of a route's last point (the shorter route's length) it runs that route to it, stopping if they catch up within 0x5DC, then guards there. With a `path` of one route it idles until a guard lookout naming it rouses it, then walks back to the route's first point and guards there. Only a charge or supercharge knocks it away, and it bursts, dropping `drop_kind` | 9 | `actors/runner` | 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 227 | superflame giver | floats where it stands, turning to the player; walked up to (facing it, within 2700 units, 3400 with `superflame` 3) while no superflame runs, it flies in front of the player under a close camera, casts, and grants the superflame. The player then turns the way it faced when placed and breathes a superflame; a superflame's breath hits as a supercharge does. With a `link`, a rock thrower, it grants nothing until that is gone; `circling` 1, it goes round its `path`'s first point meanwhile, and not, it walks the path to a new home once the thrower naming it its `partner` is struck or sees the player | 2 | `actors/superflame_giver` | 32 | `render_list` `32`, `cull_radius` `32`, `update_dist` `255` |
| 229 | guard lookout | watches the player within 0x2000 units, fidgeting (else faces its way, idling); a player close below it (within 0x9C4) it swipes away, swinging the camera round to it. With the player within `range` (above it, and 0x5DC up or down) it turns to the idle runner it `rouses` and calls it, once, sending it walking back to its post. Only a flame or supercharge knocks it away, and it bursts, dropping `drop_kind` | 9 | `actors/lookout` | 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 230 | swooper | hovers where it is placed, turned its way; once the player, within `range` (in 1024 units) but 0x7D1 away and 0xBB8 up or down, faces it while it faces them and sees them for 0x28 frames, it dives at them (weaving as `dive` says), hurting them within 0x578 units, and flies home on a hit, a miss or a wall. One swooper of a scene dives at a time. Any hit knocks it away in a burst of feathers (types 288, 289) and it drops `drop_kind` | 5 | `actors/swooper` | 21, 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 231 | tough ram | grazes, rouses, watches and butts as a charging yak does (butting within 0xfa0), but a charge or supercharge staggers it back along the player's heading; the 4th knocks it away, dropping `drop_kind`, and so does a stagger over a drop deeper than 0x800 (its drop then appears where it stood). Flame does nothing | 10 | `actors/tough_ram` | 23 | `render_list` `160`, `tint_mode` `1`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 236 | wandering critter | wanders round its spot and shies from the player, resting now and then; any hit knocks it away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up) | 3 | `actors/critter` | 60..62 | `render_list` `32`, `ground_code` `-0x80000000` |
| 238 | roaming critter | wanders round its spot and shies from the player; any hit knocks it away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up) | 8 | `actors/critter` | 22 | `render_list` `32`, `ground_code` `-0x80000000` |
| 239 | bell | a flame swings it, and it rings, sending out a ripple (type 493), and rings on a while (one ring per 0x50 frames), then settles; any other hit only wobbles it. Solid; nothing breaks it | 5 | `actors/bell` | 21, 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 240 | static prop | stands there, playing its model's animation round and round | 1 | `actors/statue` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 241 | superflame giver | floats where it stands, turning to the player; walked up to (facing it, within 2700 units, 3400 with `superflame` 3) while no superflame runs, it flies in front of the player under a close camera, casts, and grants the superflame (later in its cast, motes reaching farther). The player then turns the way it faced when placed and breathes a superflame; a superflame's breath hits as a supercharge does. With a `link`, a rock thrower, it grants nothing until that is gone; `circling` 1, it goes round its `path`'s first point meanwhile, and not, it walks the path to a new home once the thrower naming it its `partner` is struck or sees the player | 2 | `actors/superflame_giver` | 53 | `render_list` `32`, `cull_radius` `32`, `update_dist` `255` |
| 242 | bell | a flame swings it, and it rings, sending out a ripple (type 493), and rings on a while (one ring per 0x50 frames), then settles; any other hit only wobbles it. Solid; nothing breaks it | 5 | `actors/bell` | 21, 22 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 243 | static prop | stands there, playing its model's animation round and round | 1 | `actors/pennant` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 250 | wisp statue | touched, frees its wisp: a cutscene (below), and the rescue count goes up; the player comes back there after a lost life. With a `checkpoint` (one it stands on) that checkpoint takes no touch until then, flashes through the rescue and is where the player comes back, facing its way | 1 | `actors/wisp_statue` | 10..14, 20..24, 30..34, 40..44, 50..54, 60..62 | `kill_group` `125`, `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `sound_range` `9` |
| 253 | guard captain | keeps its `post`. A fighter (3) stands guard and, with the player within 0x1800 units, draws its sword and spars, striking at one within 0x1000 (0x384 up or down; the blow pins them within 0xED8), resting now and then, and sheathes it once they are 0x1C00 off. A lookout (1) rouses its whole `group` with the player within `range`: each draws and advances along its `path`, fighting at its end or with the player within 0xC00. A sentry (0) holds its heading by its `partner` (a shepherd) until the player comes within 0x1400 or the shepherd falls, then fights; a patroller (4) walks between random points of its `path`'s first four once its shepherd is knocked, fighting a player within 0x1800. One on a ledge (2), a leaping shepherd up on its back, stalks a player within 0x2800 standing above its `path`'s first point, which is then its home; one waiting (5) does once its villager starts to talk. Advancing, it shoulder-bashes a player within 0x7D0, flinging them, then walks home. A flame or supercharge knocks it away and it bursts, dropping `drop_kind` | 13 | `actors/guard_captain` | 31 | `render_list` `32`, `cull_radius` `56`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 270 | villager | talks by playing the animation it `drives` to its last key (its first two keys are silence) and back. A chatter (`role` 0) turns to the player and talks while they are within `talk` (in 1024 units; 0xC00 more unless they charge), stopping 0x800 past it. A facer (1) faces its `friend` and, with the player farther than `flee`, talks and falls silent by turns (0x1E and 0x28 frames); one of a pair (2) waits sparkling at its `friend` until the player comes within 0x3400 or its `partner` goes, then talks, cueing its partner 0x46 frames on. A player within `flee` of a facer (its whole `group`), or near one of a pair whose partner is down, sends it cowering and running between random points of its `path` until they are 0x1388 past `flee`, pausing to catch its breath now and then. A player facing one that talks within `view` pulls the camera in. One with a `captor` turns to it, starts at its casts and talks now and then, until it is freed: then it chats (role 0). Any hit knocks it away and, once its animation is back, it bursts, dropping `drop_kind` | 10 | `actors/villager` | 30, 31 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 271 | shepherd | keeps its `post`, facing the player: a guard (0) swings its crook at a player within 0x898 units and just above its feet, a level guard (3) at one within 0x4B0 and 0x320 up or down; a loiterer (2) stands facing its way and chases a player coming within 0x1C00 while they face it, and a watcher (9) chases one landing within 0x2000; either swings once close and walks home once the player turns away or leads it 0x1800 from home. With a `path`: one (1) runs it with its whole `group` once the player comes within 0x3800, then guards; a patroller (7) walks it round and chases a player within 0x1C00; two of a pair (6) walk theirs, stopping to face each other where they meet, and part to flank a player within 0x1000. Throwing crooks (type 315): a thrower (4) sends its `partner` after a player within 0x3000, then watches; one covering (10) two partners swings at a player within 0x1800, and once either is knocked away watches (9); a leaper (5) leaps on its `partner`, a guard captain at post 2, and rides it after the player until it is knocked away, then comes itself. Flame only makes it glow; a charge knocks it away, dropping `drop_kind` (a gem) | 17 | `actors/shepherd` | 30, 31 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `tint_mode` `2`, `drop_kind` `85`, `ground_code` `-0x80000000` |
| 283 | path guard | walks to its `path`'s first point and stands there; with a `partner` (each of the pair naming the other) the two circle that point instead, on opposite sides. With the player within 0x1000 units (and 0x800 up or down) it throws three split shots (type 38, on its throw's frames 0, 2 and 6), each splitting in four on reaching the player and hurting them, then holds at its path's last point, throwing while they stay near; `delay` holds its first throw that many frames, and a ring pair circles the other way with `turn` -32. Any hit knocks it away (its last animation plays out) and it drops `drop_kind` | 3 | `actors/path_guard` | 30, 33, 34 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 284 | tether keeper | faces a player within 0x1000 units; with one within 0x898, not far above it, it swipes at them (its model's `[hurt]` sphere), resting 0x78 after. Given a tethered guard it `keeps` (one bound to an `owner`) and a `command`, once the guard is freed it turns to it and bids it so: told to swat, the guard turns and swats it away (it bursts, dropping `drop_kind`); told to watch, the guard keeps watch toward it; told to rise, the guard rises and, as it signals, the keeper steps out from its post and back. A charge or supercharge knocks it away and it bursts, dropping `drop_kind` | 8 | `actors/tether_keeper` | 33 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 285 | sentinel | waits; with the player within `reach` and above it (by less than 4 m) it starts, turns to them and casts, three homing wisps (type 295) a cast (dropped right on a player within 0xA00), casting again while they stay; with a `path` it walks the path, stopping to cast at them, and at its end stays. A flame or supercharge knocks it away and it bursts, dropping `drop_kind` | 8 | `actors/sentinel` | 33 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 286 | ambient sound | unseen: plays a background `sound` (`geom/ambience.py`), heard within `range`: the steady ones all the time, the calls every five to ten seconds | 0 | none | 10..14, 20..24, 30..34, 40, 50, 60, 61, 64 | `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0` |
| 293 | path runner | its `path` holds its run, then (`;`) its way home. It runs the first at once or, with a `trigger`, once the player enters that mesh's bounds (watching them until then), at 0xB4 a frame, dropping off ledges. Past the run's end it goes home: at its last node it circles away from the player 0xC80 out, edges back once they have kept off 0x78 frames, and stands facing them until they come within 0x12C0 or charge. Struck there it is knocked away and bursts, dropping `drop_kind`; running, nothing hurts it. A run of 29 nodes or more (11 with a `trigger`) has a goal: the player near as it reaches the 28th (10th), it stands at the run's end instead, going home once they come within `range` facing it | 5 | `actors/path_runner` | 43 | `render_list` `32`, `cull_radius` `48`, `update_dist` `255`, `ground_code` `-0x80000000` |
| 294 | path runner | its `path` holds its run, then (`;`) its way home. It runs the first at once or, with a `trigger`, once the player enters that mesh's bounds (watching them until then), at 0xB4 a frame, dropping off ledges. Past the run's end it goes home: at its last node it circles away from the player 0xC80 out, edges back once they have kept off 0x78 frames, and stands facing them until they come within 0x12C0 or charge. Struck there it is knocked away and bursts, dropping `drop_kind`; running, nothing hurts it. A run of 29 nodes or more (11 with a `trigger`) has a goal: the player near as it reaches the 28th (10th), it stands at the run's end instead, going home once they come within `range` facing it | 5 | `actors/path_runner` | 43 | `render_list` `32`, `cull_radius` `48`, `update_dist` `255`, `ground_code` `-0x80000000` |
| 296 | bobbing platform | bobs up and down over where it stands, turned to the player, once every 0x100 frames (from there to 4 m up with `big`, else a quarter of a metre), its `rider` on its attach point 0, cueing the rider to bounce near the top. A flame or supercharge breaks it and it is gone; it is gone too once its rider is | 2 | `actors/bob_platform` | 52 | `render_list` `32`, `cull_radius` `48`, `update_dist` `16` |
| 298 | platform rider | rides its `platform`'s attach point 0, turned as it turns; near the top of the platform's bob, with the player within 0xC00 units across and below it by less than that, it bounces, its model's `[hurt]` sphere hurting them. A supercharge throws it off (breaking the platform too), and it falls and bursts, dropping `drop_kind`; so does a platform breaking under it | 4 | `actors/platform_rider` | 52 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 299 | flight chest | humming; a flame or a charge breaks it into shards (types 478..480); taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 1 | `actors/flight_chest` | 15, 25, 35, 45, 55 | `render_list` `144`, `cull_radius` `80`, `update_dist` `16`, `tint2` `161`, `tint1` `134`, `tint0` `24` |
| 300 | whirlwind | an updraft, drawn as a plume of particles: walked into, it lifts the player `height` above its empty and sets them gliding the way it faces. With an `owner` it is off (no plume, no lift) until its owner goes: a wisp statue freed, a gem worth 1 collected, or a key taken (then it starts with the player within 0x1c00 units). With `idle` 1 it is off until the player comes within 0x1000 (and 0x400 up or down), starts 0xb4 frames later and stops again 0x78 frames after its last lift. One a formation of escorts names as its `leader` is off (no plume, no lift) until the formation breaks away | 0 | none | 10, 11, 22, 24, 33, 34, 40, 41, 43, 44, 50..54, 61, 62 | `render_list` `32`, `update_dist` `16`, `frame_rate` `0`, `cull_radius` `0` |
| 301 | bolt caster | with the player within 0x1000 units (and 0xC00 up or down) it notices them (once), aims and casts three homing wisps (type 295) that fly at them and knock them back, again while they stay within 0x1800. While they are away it casts at its `target` now and then (any actor; none: it waits). A nudge makes it flinch; a flame or supercharge knocks it away and it bursts, dropping `drop_kind` | 6 | `actors/sorcerer` | 32 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 302 | chunk operator | works the animation it `drives`, streaming sparks to its `target`: with the player within 0x2000 units of its `path`'s last point it plays it to its last key, with them past 0x3000 back to its first; knocked away (a flame, charge or supercharge) it plays it back once more and bursts, dropping `drop_kind`. One that `rides` the floor it drives keeps it going to and fro until it is knocked away. A nudge (a bolt caster's or waypoint runner's) makes it flinch and keep it going too | 5 | `actors/chunk_operator` | 32 | `render_list` `32`, `cull_radius` `32`, `update_dist` `32`, `ground_code` `-0x80000000` |
| 303 | runner spawner | every 0xB4 frames, with none out, sends a waypoint runner (type 304) down its `path`: it pops at the path's end, on its `target` (nudging it) or on a player within 0x280, hurting them. Any hit knocks the spawner away and it bursts, dropping `drop_kind` | 5 | `actors/runner_spawner` | 32 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 305 | fleeing walker | paces its `path`'s first route back and forth, pausing 0x3C frames at each end; a player on the ground within `range` (and 0x140 of its height) sends it scurrying at them, steering off walls, bumping one within 0x540 (a health), until they are off; it stands still 0x78 frames after hurting them. Its later routes are paths A, B and C (`;` between them): the player coming within 0xC00 of path A's end sends it walking back there; of a later path's end (once `phase` has passed it), back to the start of the path before. Only a supercharge knocks it away, sliding along the player's heading, and it bursts, dropping `drop_kind` | 4 | `actors/fleeing_walker` | 32 | `render_list` `160`, `tint_mode` `1`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 308 | banking flight target | flies its `path` round and round, banking into its turns: it starts at the point nearest where it stands and flies on from there, 12 updates from point to point (on level 35 22, level at the height it stands at). A flame or superflame strikes it: it throws 9 sparking embers (types 481..483), is knocked on, falls and, landing on the ground below, splashes (type 400) and is gone; taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 3 | `actors/banking_target` | 15, 35, 45 | `render_list` `32`, `cull_radius` `64`, `update_dist` `255` |
| 312 | cracking boulder | a charge bursts it at once; flamed, it cracks and smokes a while first. Its burst knocks the player back, sets off boulders near it and drops `drop_kind` | 1 | `actors/cracking_boulder` | 21, 31, 32, 34, 40, 44, 50..53, 61, 63, 64 | `kill_group` `125`, `render_list` `144`, `ground_code` `-0x80000000`, `drop_kind` `85`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 314 | alarm post guard | falls back post by post: its `path` holds its walk path, then (`;`) its three posts. At each it keeps between its post and the player, sidestepping round it, while activation group 0, 1 or 2 (by its stage) has an actor standing; once that group is cleared it watches and shoves a player within 0xBB8 back every 0xB4 frames. A flame or supercharge strikes it: at its first post it resumes world animation 0 and walks on to its second; at its second it resumes animation 1 and hands off to its `partner`, which takes its place as it vanishes, and walks on to the third; struck there, it resumes animation 2 and bursts, dropping `drop_kind` | 11 | `actors/alarm_post_guard` | 14 | `render_list` `32`, `cull_radius` `32`, `update_dist` `40`, `ground_code` `-0x80000000` |
| 323 | respawner | unseen, riding on the player: every `period` frames (default 0x12c) it brings each gone actor of type `respawns` (knocked away, its drop dropped) whose home is over 0x6000 units from the player back to life at its home: a path patroller's or path walker's first path point, a roaming ram's first waypoint, a wandering critter's spot | 0 | none | 10..13, 20..23, 32, 33, 43, 44, 50..53, 60..62 | `kill_group` `127`, `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0` |
| 326 | sorcerer | stands turned to the player; once they come within `watch` units of its watch point (its `path`'s first point; default 0x1d4c) or 0x1000 of it, it conjures and casts three homing wisps (type 295) that fly at them and knock them back (a health), and casts again while they stay; angered, it conjures again a while after they leave. A flame or supercharge knocks it away and it bursts, dropping `drop_kind`. With a `group`, one of them seeing the player sets them all conjuring (one too far from them gives up again). One with a `captive` walks its `path` over and over, casting at the villager at its point 9 and resting on the way to point 8, until flamed or a player on the ground comes within 0x2800: that frees the villager, and it is a sentry like the rest | 8 | `actors/sorcerer` | 31 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 328 | floor marker | unseen: each update until it finds one, it looks for a floor within 0x400 units of 0x200 above where it stands; once found it sits at the centre of the floor triangle, staying there | 0 | none | 30..32, 34 | `render_list` `32`, `update_dist` `16`, `frame_rate` `0`, `cull_radius` `0` |
| 329 | seed pod | a closed bud, glinting now and then; any hit opens it (a burst of sparkles) and its prize (`drop_kind`) floats 0x1a4 units above it, bobbing, while it shakes. A player reaching the prize (within 0x1e0 units across and about its height: jump onto the pod) takes it, and the pod bursts into petals (types 67..69); so does a supercharge, at once, or one striking the open pod, which drops the prize. Untaken for 0x56 frames, the prize goes and the pod closes, to be struck again | 2 | `actors/seed_pod` | 13, 20, 21, 23, 24, 30..34, 40..44, 50..54, 61..64 | `kill_group` `125`, `render_list` `144`, `ground_code` `-0x80000000`, `cull_radius` `32`, `update_dist` `255`, `drop_kind` `85`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 331 | checkpoint | touched (the player within 896 units across and 512 up or down of its empty), it is where the player comes back after a lost life, standing on its empty and facing the way it faces; it flashes (its second animation) for 48 frames and takes another touch once the player has been 2560 units away. What the player broke or collected before touching it stays gone | 2 | `actors/checkpoint` | 10..14, 40..44, 50..54, 60..62 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 332 | checkpoint | touched (the player within 896 units across and 512 up or down of its empty), it is where the player comes back after a lost life, standing on its empty and facing the way it faces; it flashes (its second animation) for 48 frames and takes another touch once the player has been 2560 units away. What the player broke or collected before touching it stays gone | 2 | `actors/checkpoint` | 20..24 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 333 | checkpoint | touched (the player within 896 units across and 512 up or down of its empty), it is where the player comes back after a lost life, standing on its empty and facing the way it faces; it flashes (its second animation) for 48 frames and takes another touch once the player has been 2560 units away. What the player broke or collected before touching it stays gone | 2 | `actors/checkpoint` | 30..34 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 335 | lunger | waits where it stands, facing its way; once the player comes within 0x898 units it turns to where they stood and leaps there, homing on them late in its fall: its model's `[hurt]` sphere crushes and pins them, and it holds them pinned and burning a moment once landed. Then it walks home, nudging the player off, turns its way and waits 0x78 frames. A flame or supercharge makes it recoil and leap at once (its second set of animations from then on), `hits` times; the next knocks it away, dropping `drop_kind`. A charge does nothing. With no ground below it, it bursts, dropping `drop_kind` where it stands | 14 | `actors/lunger` | 14 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 336 | animated scenery | plays its first animation round and round, each time at a slightly different speed; flamed, it plays its second through, then holds its third | 3 | `actors/fern` | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 339 | flock leader | faces a player within 0x2800 units; within 0x1400 (and 0x400 up or down) it rouses and runs its looped `path`, at each point turning the way that leads away from them, until they are 0x1400 off. Each hit while its `holders` chain (gem holders, each naming its `next`) lasts drops the next holder's `drop_kind` scattering from it and sends it bolting; the hit after drops each of its `hoard` chain's and its own `drop_kind` in a ring round it and knocks it away, and it bursts | 6 | `actors/flock_leader` | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `drop_kind` `83` |
| 340 | flight ring | an upright ring spinning in the plane across the way it faces; flown through (within 2500 units of its empty and 512 of its plane) it is taken; taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 1 | `actors/flight_ring` | 25, 35 | `render_list` `32`, `cull_radius` `80`, `update_dist` `80` |
| 342 | animated scenery | plays its first animation round and round, each time at a slightly different speed; flamed, it plays its second through, then holds its third | 3 | `actors/fern` | 10 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 348 | static prop | stands there, playing its model's animation round and round | 1 | `actors/pennant` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 349 | spinner | idles, fidgeting, turned to the player; with them within 0x2000 units it rears up and, with them within 0xBB8 (and 0x4B0 up or down), shoves them: its model's `[hurt]` sphere knocks them back, and it gloats; it drops back down once they are 0x2400 away. Any hit spins it away and it bursts, dropping `drop_kind` | 11 | `actors/spinner` | 14 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 350 | sequenced prop | unseen: once its 5 pressure switches are all down it plays the animation it `drives` (2 s or longer) to its end, once; with level 15 visited it is there as the hub loads | 0 | none | 10 | `render_list` `32`, `update_dist` `255`, `frame_rate` `0`, `cull_radius` `0` |
| 351 | gem holder | unseen and still: a `drop_kind` held in a flock leader's chain (`holders` or `hoard`), which goes when the leader sheds it | 0 | none | 10, 14, 24, 34 | `render_list` `32`, `update_dist` `16`, `frame_rate` `0`, `cull_radius` `0`, `drop_kind` `83` |
| 353 | flight target | an upright target facing the way it faces; flown through (within 1400 units of its empty and 512 of its plane) it bursts into 13 shards (types 374..386); taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 1 | `actors/flight_target` | 15, 25, 35, 45 | `render_list` `160`, `cull_radius` `80`, `update_dist` `80`, `tint2` `160` |
| 354 | static prop | stands there, playing its model's animation round and round | 1 | `actors/tree` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 355 | static prop | stands there, playing its model's animation round and round | 1 | `actors/tree` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 356 | static prop | stands there, playing its model's animation round and round | 1 | `actors/tree` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 370 | hooded guard | stands turned to the player; one in view within `range` (in 1024 units; 0x800 up or down) rouses it and it chases them, speeding up, and rushes once lined up within 0xC00, butting a player in its way back (a health) unless they charge. Then it brakes, turning toward its `path`'s nearest point, catches its breath and stands guard, swiping its club at a player within 0x578 (its model's `[hurt]` sphere). Run off a ledge, it falls, dropping `drop_kind` on its path. A charge, or a flame from behind while it is not chasing, knocks it away and it bursts, dropping `drop_kind` | 8 | `actors/hooded_guard` | 24 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 371 | masked healer | a boss of three rounds, each at a place of his `path`. In the first (the player within 0x2328 units) he keeps to their side of it, charges and strikes; in the second (within 0x1964) he slams his staff down on a player within 0x16A8; in the third he sweeps it round, to be jumped. His blows hurt the player. Flame or supercharge hurts him only from behind, or while his slam is raised: he sheds the next gem of his `holders`, plays the round's animation of those he `drives` (up to three objects, `;` between them), and runs on to the next place, the camera on him. The third such hit beats him: he bursts, dropping `drop_kind` | 20 | `actors/masked_healer` | 24 | `render_list` `160`, `cull_radius` `48`, `update_dist` `64`, `tint_mode` `1`, `ot_bias` `2`, `gate_chunk` `255`, `sound_range` `32`, `ground_code` `-0x80000000` |
| 372 | horn lookout | watches the player, fidgeting; once they come within `range` (in 1024 units; 0x5DC up or down) while the hooded guard it `rouses` is idle, it turns to the guard and blows its horn, and the guard gives chase. A player close below it (within 0x9C4) it swipes away, swinging the camera round to it. Only a flame or supercharge knocks it away, and it bursts, dropping `drop_kind` | 9 | `actors/lookout` | 24 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 390 | spin chest | a drum its lid (type 392) sits on, turning slowly. Each flame spins the lid faster (by 0x64, at most every 0x10 frames; it slows by 1 a frame), with a rising whir; spun past 0xe0 (about three flames in a row), or supercharged, the chest bursts into shards (types 309..311), dropping `drop_kind`, and the lid flies off at the hittable actor best lined up ahead of the player (0x1000..0x3000 units from it), else straight away from them, and bursts on what it hits, striking every actor within 0x400 as a flame and a charge | 1 | `actors/spin_chest` | 13, 21, 30..33, 40..43, 52, 53, 64 | `kill_group` `125`, `render_list` `144`, `ground_code` `-0x80000000`, `cull_radius` `32`, `update_dist` `255`, `drop_kind` `86`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 391 | patch rider | unseen: each update until it finds one, it casts a ray from 0x800 units ahead of it (the way it faces, level) back to where it stands and takes the world triangle the ray hits (one facing the way it faces: stand it behind or within a wall it faces out of); from then on it holds its place against that triangle's centre (riding it as it moves) and, every 4th update, gives off a slowing spark ahead | 0 | none | 10 | `render_list` `32`, `update_dist` `32`, `frame_rate` `0`, `cull_radius` `0` |
| 395 | squire | waits where it stands, facing a player within 0x2000 units and, now and then, taunting one within 0x800. Once its `ward` (on its feet) comes within 0x1000 it turns the way the ward faces and runs round its `path`'s first point (as far out as the second: name the ward's ring path) after it, stopping when back within 0xdd of where it stood, or when the ward is knocked. Any hit knocks it spinning into the air, and it bursts, dropping `drop_kind`. A ring ward naming it as its `link` rings until it goes | 10 | `actors/squire` | 13 | `render_list` `16`, `cull_radius` `32`, `update_dist` `16` |
| 397 | flame flight target | an unlit brazier; flamed, it lights (becoming type 399, the `actors/flame_target_lit` model), and plays the animation it `drives` (if any) through, once; taking it tallies it on the flight HUD and pays out its time bonus (`bonus`), which flies to the clock | 1 | `actors/flame_target` | 25, 55 | `render_list` `32`, `cull_radius` `96`, `update_dist` `16` |
| 401 | breakable rock | flame or charge only shakes it; a supercharge shatters it and drops `drop_kind` | 1 | `actors/breakable_rock` | 20, 22, 30, 33, 41, 43, 51, 53, 61, 62, 64 | `kill_group` `125`, `render_list` `144`, `ground_code` `-0x80000000`, `drop_kind` `85`, `tint0` `24`, `tint1` `134`, `tint2` `161` |
| 402 | cannon | the shot of a cannon (its barrel is the scene's to model): flamed, it smokes from 0x14C along its first leg for 0x5a frames, then sparks and recoils until 0xb4, then fires: it flies its `path` from point to point (4 updates a leg, in a curve) and at its end strikes its `target` (any actor: a breakable rock shatters) as a supercharge, and is gone. Once its target has gone it is gone too | 1 | `actors/cannonball` | 22, 41, 51, 64 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 403 | lurker | turns to face the player; with one close ahead (within 0xc80 units, 0x5DC up or down, in the camera's view) it lashes its tongue (type 31) at them, hurting them, then rests 0xB4 frames. With a `path` it hops between the path's points, to one nearer a player 0xFA1..0x2000 away, or to a random one while they are farther. Any hit knocks it away and it bursts, dropping `drop_kind` (landing in water, it sinks) | 5 | `actors/lurker` | 42 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 407 | flying engine | a flying train's engine: flies its `path` round and round (snapping onto its first point, then 16 updates from point to point; a train's engine and cars each name the one path starting from the point it stands on), puffing smoke from its fourth attach point every 4th update. A supercharge (in flight, a car target's burst) blasts it: it throws 6 sparking embers (types 481, 482) and a burning piece (type 362) and is gone | 1 | `actors/flying_engine` | 15, 55 | `render_list` `32`, `cull_radius` `80`, `update_dist` `255` |
| 408 | flying car | a flying train's car: flies its `path` as an engine does (without the smoke), carrying a car target on its first attach point. A supercharge blasts it as it does an engine | 1 | `actors/flying_car` | 15, 55 | `render_list` `32`, `cull_radius` `80`, `update_dist` `255` |
| 412 | hopping critter | wanders round its spot and shies from the player, pausing now and then; any hit knocks it away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up) | 3 | `actors/critter` | 12 | `render_list` `32`, `ground_code` `-0x80000000` |
| 413 | grazing critter | wanders round its spot and shies from the player, grazing now and then; bursts into fluff; any hit knocks it away, dropping `drop_kind` (255: companion food, a butterfly or a 1-up) | 3 | `actors/critter` | 13 | `render_list` `32`, `ground_code` `-0x80000000` |
| 416 | balloon | bobs where it stands (0x100 units up and down); a hub's balloonist flies the player off in it. A hub scene placing one is placed by its spawn, where a balloon flight to it sets the player down (`indigo_origin`) | 1 | `actors/balloon` | 10, 11, 20..22, 30, 40, 50, 60 | `render_list` `32`, `cull_radius` `60`, `update_dist` `16` |
| 417 | reward burst | unseen: a fireball cannon's mark. Struck by the fireball a cannon lobs at it, it bursts into sparks (types 454..456), counts as killed (its followers drop their prizes) and plays the animation it `drives` through, once | 0 | none | 20 | `kill_group` `126`, `render_list` `32`, `update_dist` `255`, `drop_kind` `16`, `frame_rate` `0`, `cull_radius` `0` |
| 421 | life chest | lifts its lid now and then to show its 1-up; any hit breaks it and drops `drop_kind` | 2 | `actors/life_chest` | 10..13, 20..23, 30, 31, 33, 40..44, 50..54, 61, 62 | `kill_group` `125`, `render_list` `32`, `ground_code` `-0x80000000`, `drop_kind` `14` |
| 453 | quiet roaming ram | grazes at a waypoint of its `path`; with the player within 0x1388 units it picks the waypoint whose bearing is farthest from theirs and trots there. Any hit knocks it tumbling away and it bursts, dropping `drop_kind` | 5 | `actors/roaming_ram` | 43 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 461 | war drum | beats now and then: each beat sets trigger slot `slot` for 0x64 frames, arming the damage ground with that `[slot]`, and plays the animation it `drives` to its last key, holding there, then back. Flame or charge knocks it away (dropping `drop_kind`); its slot then stays clear | 4 | `actors/war_drum` | 40, 41 | `render_list` `32`, `cull_radius` `32`, `update_dist` `96`, `drop_kind` `85`, `ground_code` `-0x80000000` |
| 466 | roaming ram | grazes at a waypoint of its `path`; with the player within 0x1388 units it picks the waypoint whose bearing is farthest from theirs and trots there. Any hit knocks it away, dropping `drop_kind`. With a `slot` and a `trap` (a mesh: its bounds across), while a war drum sets the slot and it is inside the trap it struggles there, and once the slot clears it is knocked away, dropping `drop_kind`. With a `partner` (a lookout bog gunner) it runs its `path` once, as the player comes within 0x1800, and at its end rouses the partner. One `shot_by` a bolt guard is its mark, and its bolts knock it away (dropping nothing) | 5 | `actors/roaming_ram` | 40..42, 44 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 467 | bolt sentry | its three guards (type 343) stream from its rod's tip to its hand (with `guarded` 0, once the player comes within `range`, in 1024 units, it summons them first). With the player within 0x1c00 units (and 0x44C up or down) it rouses and watches, and at one within 0xfa0 draws a bolt (type 494, glowing: type 32) and zaps them with it (a health), gloating after a hit; it lowers its hand once they are 0x2000 away. With a `cue` it waits on it first: leaping down to its path's second point, or patrolling its path to the end (throwing at a player ahead). Only a flame or supercharge from within 0xe10 knocks it away, and it bursts, dropping `drop_kind` | 11 | `actors/bolt_sentry` | 41 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 475 | bell post | a charge rings its bell (its second animation, once); a flame scorches it (its third, into its fourth, held), after which any hit rings it (its fifth). Nothing breaks it | 5 | `actors/bell_post` | 40 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 476 | grabber | lurks sunk where it stands, turned to the player; with them within 0x2400 units (and in the camera's view) it may rise and rush at them, the nearer the likelier, seize them (hidden in its grip), carry them a moment and throw them clear, knocking them back (a health; with no companion left the hold kills them), then go back to its lair. One grabber of a scene holds the player at a time. Only a flame or supercharge knocks it away (letting them go), leaving a husk that sinks, and it bursts, dropping `drop_kind` | 11 | `actors/grabber` | 42 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16`, `ground_code` `-0x80000000` |
| 484 | static prop | stands there, playing its model's animation round and round | 1 | `actors/toadstool` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 485 | static prop | stands there, playing its model's animation round and round | 1 | `actors/toadstool` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 486 | static prop | stands there, playing its model's animation round and round | 1 | `actors/lamp_post` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 487 | toppling prop | stands; any hit plays its fourth animation (to frame 0x13), and it holds its fifth for good. (The originals' partner cues its second, to frame 0xE, then its third.) | 5 | `actors/fence` | 42 | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 495 | storm wizard | a boss of three rounds. The player is held for 0x78 frames as the level starts. He hovers 0x578 up, facing a player within 0x2800 units, and sinks to drop a storm patch (type 37), which creeps towards them and calls a bolt (39) down that hurts them. In rounds two and three he flies round a route, dropping one at each point. A flame or supercharge in his sight ends the round: he sheds the next gem of his `holders`, plays the animation he `drives` (the first round's end only) and flies on; the third beats him and he drops `drop_kind`. Inside his `trigger` he is heard from farther off | 8 | `actors/storm_wizard` | 34 | `render_list` `32`, `cull_radius` `32`, `update_dist` `64`, `ot_bias` `4`, `gate_chunk` `255`, `ground_code` `-0x80000000` |
| 497 | humming bell | hums, streaming sparks to its `target`: every `period` frames it plays the animation it `drives` on to its next end (to its last key, then back to its first, and so on). A flame or supercharge strikes it: it rings out and bursts, dropping `drop_kind`, plays the animation back to its first key if it stands at its last, and is gone | 4 | `actors/humming_bell` | 34 | `render_list` `32`, `cull_radius` `32`, `update_dist` `255` |
| 499 | static prop | stands there, playing its model's animation round and round | 1 | `actors/pine` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 500 | static prop | stands there, playing its model's animation round and round | 1 | `actors/reeds` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 501 | static prop | stands there, playing its model's animation round and round | 1 | `actors/bush` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 503 | static prop | stands there, playing its model's animation round and round | 1 | `actors/pine` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
| 504 | static prop | stands there, playing its model's animation round and round | 1 | `actors/pine` | any | `render_list` `32`, `cull_radius` `32`, `update_dist` `16` |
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

**Static props**: many of the originals' types are only drawn, no overlay
updating them. Each has a model of its own here, so it places by `type`
alone: trees (354..356), pines (499, 503, 504), bushes (5, 501), crystals
(127, 138, 141), pennants (243, 348), torches (64, 74), lamp posts (486),
statues (128, 149, 240), columns (80), reeds (6, 500), flowers (105, 172)
and toadstools (42, 484, 485). Give one a `model` (an asset or an
`indigo = "model"` mesh) to have it draw anything else, as any type no
level's overlay updates can: it plays the model's first animation round and
round, and its sphere (the asset's `hit_radius`, 0 for none) blocks the
player:

```text
Tree    indigo = "actor", type = 354
Pillar  indigo = "actor", type = 486, model = "actors/marker_stone"
```

### Chests, keys and 1-ups

Place an empty with `indigo = "actor"` and just a `type`: everything else
(state, fields, models) is the type's. Each drops `drop_kind` when it breaks:
an actor type, `0x53`..`0x57` for a gem worth 1..25, `14` for a 1-up, `15`
for companion food or `16` for a butterfly (`255` rolls: mostly companion
food, now and then a butterfly while the companion is hurt, rarely a 1-up).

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

### The companion, butterflies and companion food

**The companion**, the fairy at the player's side, is the player's health:
gold (3), blue, green, then gone, losing a colour per hit; a hit with it gone
is fatal. The game spawns it in every level, so every level carries its model
(`actors/companion`), and the models of what a death drop may roll: a
**butterfly** (`actors/butterfly`), **companion food**
(`actors/companion_food`) and the 1-up. A butterfly appears where something
dies while the companion is hurt (or always, for `drop_kind = 16`); the
companion chases it down and eats it for a health (a butterfly with the
companion gone brings it back, green). **Companion food** (`type = 15`, or
`drop_kind = 15`) is a pickup the companion fetches when the player is near;
every 20 make a 1-up.

### Critters

Critters are the fodder that drops them: any hit knocks one away and it
drops its `drop_kind` (default `255`, the roll above; `16` always drops a
butterfly). Each type runs only in its host levels:

- **Rearing critter** (`type = 113`, level 11; `actors/ram`): faces the
  player, rears up as they come near and shoves them back if they get close.
  Charge it.
- **Wandering critters** (`type = 236`, levels 60..62; `412`, level 12;
  `413`, level 13; `actors/critter`): wander round their spot, shy away from
  the player and pause now and then (236 rests, 412 hops about, 413 grazes and
  bursts into fluff). Each type plays its own of the model's actions.

### Egg thieves

An **egg thief** (`type = 33`, `actors/egg_thief`) carries a dragon egg (the
resident `dragon_egg` model) at its model's first attach point (`attach` in
`model.toml`, below). Without a `path` it stands taunting the player; with
one (a ring of named points) it waits until the player comes within 8 m and
then runs round the ring away from them. A hit knocks it down and frees the
egg, which flies to the player and counts (the player stands still while it
does; X hurries it). Its `drop_kind` (`34`, the egg) must not be `255`: a
thief with `255` carries no egg and drops companion food instead.

### Enemies

Enemies run only in their host levels and, killed, drop their `drop_kind`
like critters (the gem drops `0x53`..`0x57`, or `255` for the roll above).

- **Path walker** (`type = 36`, levels 30..33; `actors/path_walker`): a
  hooded gnome standing at the start of its `path` (two or more named
  points). With the player within 6 m and about level with it, it paces the
  path, at each node making for the neighbour that leads away from them; it
  turns back at the path's ends, or with `loop = 1` walks it as a ring. Any
  hit (a flame or a charge) kills it.
- **Roaming ram** (`type = 466`, levels 40..42, 44; `actors/roaming_ram`):
  grazes at the first point of its `path` (its waypoints). With the player
  within about 5 m it trots off to the waypoint whose bearing is farthest
  from theirs (if it is more than a quarter turn away), and grazes there. Any
  hit knocks it away. Give it a `slot` and a `trap` (a mesh object) to tie it
  to a war drum: while the drum's beat sets the slot, a ram standing inside
  the trap's bounds (seen from above) struggles on the spot, and when the
  slot clears it is knocked away, dropping its `drop_kind`.
- **Bomb lobber** (`type = 52`, levels 51, 52; `actors/bomb_lobber`): stands
  turning to face the player and, while on screen with them within 10 m,
  lobs a bomb (`actors/lobbed_bomb`, type 55) at where they stand every
  `reload` frames (default 80). The bomb leaves its model's first attach
  point (`attach` in `model.toml`) on frame 6 of its lob, flies straight and
  hurts the player if it reaches them. Only a flame (or a supercharge)
  knocks the lobber away; a charge bounces off it.
- **Shepherd** (`type = 271`, levels 30, 31; `actors/shepherd`): a herdsman
  with a crook, keeping its `post` and turning to face the player. A guard
  (`post = 0`, the default) swings its crook at a player who comes within
  about 2 m and stands no more than 2 m above its feet; a level guard (`3`)
  at one within about 1.2 m and level with it. A loiterer (`2`) stands facing
  the way it faces and chases a player who comes within 7 m, a watcher
  (`9`) one who lands within 8 m; either swings once close and walks home
  when the player turns away or leads it 6 m from home. Flame only makes it
  glow; a charge (or a supercharge) knocks it away, dropping its
  `drop_kind`, which must be something (a gem by default, not `255`). Its
  `Swing` action must last past frame 0x1C, where its swing ends.
- **Path patroller** (`type = 10`, levels 10, 11; `actors/path_patroller`):
  a hen pecking at the first point of its `path` (a ring of two or more
  named points). With the player within 5 m and about level with it, it
  runs for the neighbouring point leading away from them and waits there
  (within 3 m of it). Give a flock the same `path` and `group` (numbered
  from 0 up, one per flock): when one notices the player, the others
  waiting at the same point run too. Any hit knocks it away.
- **Path guard** (`type = 283`, levels 30, 33, 34; `actors/path_guard`): a
  robed druid that walks to the first point of its `path` and stands there.
  Give two guards each other as `partner` (and paths with the same first
  point) and they circle that point on opposite sides instead, as far out
  as the farther of them starts. With the player within 4 m and about level
  with it, it throws split shots (`actors/split_shot`, type 38) that hurt
  the player on reaching them, then walks to its path's last point and
  throws from there while they stay near. Any hit knocks it away. Its
  `Throw` action must last past frame 6, where its third shot leaves.
- **Swooper** (`type = 230`, levels 21, 22; `actors/swooper`): a vulture
  hovering where it is placed (its empty is where it flies, not the ground
  under it), turned the way the empty faces. When the player, within `range`
  metres (16 by default) but over 2 m away, faces it while it faces them
  and can see them for a moment, it dives at them (weaving, or straight with
  `dive = 2`), hurting them if it reaches them, then flies home. All the
  swoopers of a scene take turns: one dives at a time. Any hit knocks it
  away in a burst of feathers (`actors/feather`, types 288 and 289). Its
  `Launch` action must last past frame 0xB, which it holds still until.
- **Singing path walker** (`type = 126`, levels 50, 54; `actors/singer`):
  a round little friar dozing where it is placed. With the player within
  8 m it turns to watch them, and within 4 m it walks round its `path` (a
  ring of named points, the first where it stands: it can jump there as it
  sets off), one leg every 16 frames however long, and rests at the next
  point once they back off. It is not
  hurt: any hit makes it sing, and it `drives` a world animation (a gate, a
  platform) like a flame switch, playing it to its end once its `Struck`
  action plays out and back after `sing` frames (120 by default) and 0x50
  more. It takes hits again once its `Settle` action plays out. Each mode
  plays the action of its index (13 of them; 5, 6, 7 and 11 unused).
- **Charging guard** (`type = 137`, levels 40, 42; `actors/charging_guard`):
  an armoured horn-beast keeping its `stance` where it is placed: standing
  and turning to face the player (0, no `path` needed), patrolling between
  random points of its `path` (1, two or more), or holding (2, a path of
  three or more). With the player on the ground within `range` metres (12
  by default; a patroller's from its path's first point) and about level
  with it, it charges them, or a holder once they come within 1.5 m of its
  path's second or third point (it then circles its first). Lined up and
  near, it rams them, knocking them back and costing a health, then turns
  about and walks home, resting a while before it charges again. It gives
  up when it runs into something, when the player turns away or once 16 m
  from home. Only one charging guard of a scene charges at a time. A charge
  does not hurt it: only flame knocks it away. Its `TurnBack` action must
  end turned about (the code turns it half round once it ends).

### Portals and the exit

A **portal** is a mesh with `indigo = "portal"`: its faces are the opening,
drawn on both sides and solid, and its outline (one loop of edges, the ring
the game draws the destination's sky in) faces the way the faces do, which
is the way in. Its properties: `level`, the level id it leads to (required),
and `sky`, a colour for the destination's sky shown as the player goes
through when the disc lacks that level (a dome of it): when the disc carries
the level, the portal shows that level's own sky, dome and meshes, as the
original portals do. Running into the opening sends the player through and loads that level, which
the disc must carry: name its asset level in `scenario.toml`'s `levels`. The
arriving level's scene must have sky chunks, a dome (`indigo_sky_dome = true`)
or a modelled sky (below), as the transition waits on drawing them; it then has
the same sky booted directly.

The **exit whirlwind** (`type = 9`, `actors/exit_whirl`) is the way back to
the hub: stepping into it shows "return home", lifts the player high above
it and then loads the hub of the host level's world (`indigo_level` / 10 *
10: level 10 from 11..15). Place its empty on the floor: the actor sits 0.5 m
below it, so the player standing there is inside its lift. The disc must
carry the hub too (`levels` again); a disc whose exit has no hub fails to
build. `levels/hub` and `levels/meadow` are a pair: the hub's portal leads to
the meadow, whose exit leads back.

### Skies

Every level has its sky colour (`indigo_sky`), the background where nothing
else is drawn. Over it the scene may draw a sky: `indigo_sky_dome = true`
gives a generated dome shaded from that colour, and meshes with `indigo =
"sky"` model one (`levels/skies`: a gradient dome with clouds over it). A sky
mesh is drawn round the camera wherever it goes, behind everything else:
only the directions of its vertices from the scene's origin count, so model
it round the origin at any size (a UV sphere 200 m across does). Each corner
shows its vertex colour (the material's Color Attribute, which Blender
exports as `COLOR_0`) times the material's base colour, at full strength,
shaded smoothly across each triangle. The farthest mesh (by its vertices'
mean distance from the origin) is drawn first and nearer ones over it, so
clouds nearer than the dome cover it; a mesh's own triangles should not
overlap, as they are not sorted. With the dome too, the dome is drawn first.

What a sky cannot do: textures (a textured material is refused),
translucency or moving (an animated sky mesh is refused); the game draws
skies untextured, opaque and fixed. Fog is the game's own: it fades the sky
with the world in its fades, with nothing for a scene to set. The importer
splits a sky into the chunks the game draws, each reaching at most 24° from
its middle as seen from the origin, so it cuts a triangle reaching further
than that into an even grid of pieces that fit, its colours blended across
them (the pieces' edges stay where the triangle's were, so no cracks open
beside its neighbours). Pieces count towards the 4096 triangles a sky may
have, so a fine mesh is cheaper than a coarse one cut: a UV sphere's 32
segments and 16 rings need no cutting.

### Flight levels

A scene hosted by a flight level (`indigo_level` 15, 25, 35, 45 or 55, each
world's fifth) is one: the player starts flying at the spawn empty (they may
land, and take off again with X), and the build adds the flight HUD, its clock
starting at `indigo_flight_time` seconds and counting down while targets remain.
Its targets are the **flight ring** (`type = 340`), the **flight target**
(353), the **flight chest** (299), the **flame flight target** (397), the
**cycling flight target** (162, level 45 only), the **bobbing flight
target** (163, level 55 only) and the **banking flight target** (308, levels
15, 35 and 45): each type is one class on the
HUD (in that order, at most four types), a row of 8 icons lit as its targets
are taken, so a level holds at most 8 of each. Taking one pays out
its time bonus (`bonus`, 1..3 seconds: the stopwatch flies to the clock). All
four classes full ends the run in triumph; the clock reaching 0 ends it too,
in the flight results (which a scenario should not reach: only the original
game's levels follow it). The flying player is steered back toward the
world's flight bounds' centre once farther across than its radius (world 1
93.5 m, 2 71.3 m, 3 85.9 m, 4 68.6 m, 5 90.6 m); the scene's origin defaults
to that centre, and a build with the spawn or an actor out there fails.
A cycling flight target's `path` holds up to four routes, `;` between them
(`"A1, A2, A3; B1, B2; C1; D1, D2"`): it starts at the first route's first
point and flies each route in turn, a leg from point to point every 10
updates, on from each route's last point to the next one's first (fewer routes
repeat in turn). Flamed, it pays out, throws shards, is knocked on and falls;
it needs a floor below to land on (where it splashes and is gone). A bobbing
flight target bobs from where it stands to 4 m above and back, starting at the
top; flamed, it throws off its pinwheel (type 232), pays out, is knocked away
and falls, likewise needing a floor below. A banking flight target flies its
`path` round and round, banking into its turns, from the point nearest where it
stands: a leg every 12 updates, or on level 35 every 22 and level at the height
it stands at. Flamed, it pays out, throws sparking embers (types 481..483), is
knocked on and falls, likewise needing a floor below. Riding targets (78) are
not supported.

Every actor runs in its host level's overlay (`indigo_level`), and only some
overlays have the code for each type: the table's host levels. The importer
refuses a type the host cannot run. Level 10 (the playground's) has no
locked or metal chest; level 11 runs all of them (`levels/objects`), but not
the path enemy. Each host also has a death plane, a world height the player
cannot land below (higher in 21..24, 30..33, 43 and 50..54). The scene's origin
defaults to at least 7 m above it, so keep floors less than 7 m below the
origin; a level whose spawn is below it fails to build.

## Actor models

`models/actors/<name>/model.gltf` holds one mesh (skinned to an armature,
with shape keys, or plain) and its actions; `model.toml` says how the game
uses them:

```toml
anims = ["Idle", "Idle", "Idle", "Walk", "Idle", "Walk", "Idle", "Hit", "Hit", "Hit"]
hit_radius = 400   # collision sphere, world units; omitted: from the extent;
                   # 0: no collision (nothing touches or hits it)
solid = false      # the sphere is hit but stops nothing (default true)
fps = 15           # baking rate
mesh = "Walker"    # the mesh object; omitted: the file's only mesh
attach = ["Hold"]  # empties (parent them to a bone) the game reads as attach points

[hurt]             # a sphere that hurts the player touching it
at = "Hold"        # its centre: one of the attach empties
radius = 180       # world units
anims = ["Attack"] # the actions whose frames carry it
event = "hit"      # "hit" (the default), "knockback" (knocked back), "pinned" or
                   # "crush" (pinned from above)
start = 0          # the first frame (at fps) carrying it; default 0
stop = 9           # the frame it ends before; default: the animation's end
```

`anims` has one action per model animation index the actor type plays (for
the path enemy, its `PENEMY_*` modes in `include/actor_modes.h`: idle,
fidget, face partner, return, spot, flee, hide, flamed, charged, fall). One
model can serve several actor types. `walker` is the path enemy: Idle, Walk,
Hit. `attach` names empties whose positions, through every frame, the game
reads as the model's attach points 0, 1, ... (an egg thief holds its egg at
point 0). `hurt` gives the frames of the named actions a second collision
model, the hit sphere plus a sphere round one attach point that hurts the
player it touches (a weapon: the chasing path guard's spear tip through its
lunge, a charging ram's horns through its butt, knocking them back); it never blocks them, and hits on it do not count as hits on the
actor.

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
| `indigo_ground` | string or int | a material named `Hazard...` / `Booster...` / `Rebound...`: that ground | its triangles' ground: `"hazard"` (below) or a trigger region type |
| `indigo_trigger_data` | int[] | the ground's (below); none for a type number | the trigger region's data |
| `indigo_collide` | bool | `true` | false: drawn, not solid |
| `indigo_render` | bool | `true` | false: solid, not drawn |
| `indigo_sheen` | bool | `false` | a model's material: true shines (`textures/engine/sheen.png` by facing, times its colour) and glows red in flame, on an actor of the secondary draw list (`render_list` 128 on, a `tint_mode`) |
| `indigo_tint` | bool | `false` | a model's material: true draws it in the actor's tint, not its own colour, lit by its facing, on an actor of the secondary draw list with no `tint_mode` (a seed pod, tinted by what it drops; a chest, rock or boulder, scorched red by flame) |
<!-- END conventions:material -->

<!-- BEGIN conventions:grounds -->
| `indigo_ground` | Trigger type | Default data | Data |
| --- | --- | --- | --- |
| `"hazard"` | 0 | `[0, 0]` | `[instant death, kind]`. Instant death 0: entering costs one health and the player has about a second to jump out (Cross) before it kills them; nonzero: entering kills. Kind 0, 1 or 2 only picks the splash and death effects (actor types 477 / 405, 363 / 364, 507 / 508). |
| `"booster"` | 4 | `[]` | none: a booster pad (below) |
| `"rebound"` | 5 | `[]` | none: touching it bounces the player off (as a charge into a wall does), with a puff (actor type 234, the `actors/rebound_puff` model asset); only host levels 11, 13, 14, 22, 41, 54 clear the puff away |
| `"damage"` | 7 | `[0]` | `[slot]`, 0..9: standing on it hurts while the level's trigger slot `slot` is set, which only a beating war drum with that `slot` does (type 461, host levels 40 and 41); otherwise it is plain ground |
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

### Rebound walls and other trigger grounds

A **rebound** surface (`indigo_ground = "rebound"`, or a material named
`Rebound...`) bounces the player off whatever way they touch it, as running a
charge into a wall does, with a puff of dust. Only host levels 11, 13, 14, 22,
41 and 54 clear the puffs away, so the importer refuses it elsewhere.

Trigger types 1 (lift) and 2 (ground latch) are not worth placing: nothing
reads a latch's flag, and lift ground holds the player in the lift state
without lifting them (the whirlwind and the exit lift the player themselves).
Use a whirlwind (actor type 300) for an updraft.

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
frames = 500                 # VSyncs to run (60 per second; at most 3200)
script = [[40, "up", 285]]   # (start VSync, buttons, hold VSyncs)
end_z = "Ledge.top"          # the floor the player ends on; default: the spawn's
levels = ["hub"]             # more asset levels on the disc: where portals and exits lead
ending = "farewell"          # the ending (below) the warlord or a vault timer goes on to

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
chest's reward taken), `rescued` (wisps), `eggs` (dragon eggs recovered),
`food` (companion food toward the next 1-up), `level` (the level the player is
in: a run may end in another), `vis_zone`, `state` (a `SPYRO_ST_*` name such as
`"IDLE"`), `airborne` (true / false), `superflame` (true / false: a
superflame still runs), `tally` (a flight level's targets taken per HUD
class, `[2, 1]`), `clock` (`[low, high]`: a flight level's whole seconds
left), `sky_chunks` (`true`: the sky drawn has the chunks the level's sky was
built with; or a number), `x_between` / `y_between` / `z_between`
(the player's centre, inclusive). Over the whole run (a probe every 25
VSyncs, every 50 in one longer than 1600): `seen_states` (states some probe was in, `["SUPERCHARGE"]`),
`seen_gamestates` (likewise, `GS_*` names such as `"DRAGON_RESCUE"`),
`seen_levels` (level ids it was in), `gone`
(actors despawned by the end: broken, collected, killed) and `intact`
(`[["MetalChest", 325]]`: still there at that VSync's probe). Every run also
has to reach gameplay, not crash or hang, and end with the player standing
on the `end_z` floor (in a flight level, or flying).

## The world disc

One disc with all 35 of the game's levels. A level is `world/<id>/level.gltf`,
its own scene; an id without one runs the scene of `levels/` that
`world/world.toml` names, which must be hosted by that id (`indigo_level`):

```toml
ending = "farewell"
complete = [1]  # worlds held to the game's wisps, gems and eggs

[levels]
15 = "trains"
21 = { scene = "spinners", exit = [-2, 2.5, 0], balloon = [-2, -2.5, 0] }  # added there (Blender's metres)
```

`exit` adds an exit whirlwind to a scene without one, and `balloon` a balloon, which
places the level where a flight lands: the hubs, and 11, 21 and 22, need one. Every
level gets a sky dome unless it models a sky.

`world/links.toml` has a script for each way between levels: `[portals]` from the
hub's spawn through the portal to a level, `[returns]` from that level's spawn back
to the hub, where the player must come out of that level's portal, and `[balloons]`
from level 60's balloonist to each other hub. A portal behind a gate names the level
its run has to `start` in, whose exit opens the gate on the way through the hub.

A world that `complete` lists (by number: 1 is levels 10 to 15) has to hold exactly
the wisps, gems and eggs the game counts each of its levels by, or the build fails and
says what is missing or over. Counted are wisp statues (250), egg thieves with their
egg (33), gems lying about, and each actor's `drop_kind` when that is a gem. A flight
level's 300 are what its targets pay: 60 for each class of 8, and 60 for all four.
`indigo world build` prints what every level holds.

`world/tour.toml` plays the game itself, a world at a time: `[legs.1]`'s `script` starts
in level 10 and goes by its portals and exits, never a warp, to level `to`, and its
`[legs.1.check]` (`rescued`, `gems`, `eggs`, `lives`, `seen_levels`) says what it found. A leg starts a
fresh game, or, with `found = [1, 2, 3]`, one that found all there is in those worlds, `but`
for the levels it lists. `[legs.7]` starts in level 60 again, for the vault's ending.

A level needs ground 2.5 m behind its spawn, where the player glides down as they
arrive.

A scenario that no level includes is listed in `world.toml`'s `[local]` with why, as only
its own disc plays it: `slopes = "built in Python: tests the builder"`.

### Areas

A level's own scene can include others of `levels/`: an empty with `indigo = "area"`
and `scene = "boars"` puts `levels/boars` there, its origin at the empty. Editing
`boars` then changes the level too. The world disc's levels hold nearly all
the scenes of their id this way, along a road.

- The empty is only moved, never turned or scaled, and has no children. Whole metres
  keep an area's faces cut as they are in its own scene.
- The scene must be hosted by the level's id, and be in the level once. It can have no
  visibility zones, engine textures or areas of its own.
- Its objects are named after it: `boars/Boar`. Names inside it still work, and what an
  actor leaves to "the scene's only" one is its area's only one. Activation groups are
  numbered on, and animations take other ids where they must.
- A scene's walls are solid from inside only, so a player who runs in from outside is
  shut in, unless they can jump them (1 m, not 2 m). `open_side = "-x"` leaves out those
  along that edge.
- The level keeps its own spawn, exit and sky; an area's are left out. An area's
  portals are shut: a level's portals are its own.
- Two areas whose actors need the same animation id (two flame switches', or war drums
  of one `slot`), or that both have a boss or a vault timer, cannot share a level: the
  build says which.
- Actors of one type share a model, so two areas cannot give a type different ones.

`indigo world areas` plays each area's `scenario.toml` in the level, starting at the
area's own spawn. Where it goes otherwise there, `world/<id>/areas.toml` says how, by
area, with any of `scenario.toml`'s keys (each replaces the scene's, `[check]` whole):

```toml
[meadow]  # the level's exit is elsewhere
check = { seen_states = ["HAZARD"], level = 11 }
```

A script that hangs on a random draw may need another timing: other actors draw too.
`indigo world build` prints what each level uses of the limits on a level.

```sh
indigo world build      # one blank disc: build/world/synthetic.cue, and what its levels use
indigo world check      # boot it headless into each level
indigo world check 35   # or into some
indigo world links      # play every portal, way back and balloon flight in links.toml
indigo world links 12   # or some levels'
indigo world areas      # play the scenario of every scene the levels include
indigo world areas 11 --area meadow
indigo world tour       # play the game a world at a time, each from its hub to the next
indigo world test       # all four, on one build
indigo world play 60    # play it, starting in level 60 (default 10)
```

## Endings

The warlord's fall (161) and a vault timer (217) go on to a cutscene, the
credits and then a hub: level 60, or level 10 once all 14000 treasure is
found. A `scenario.toml` naming one of `endings/` as its `ending` puts it on
the disc, and `levels` must bring the hub.

`scene.gltf` is a level scene (materials, `indigo_sky_dome` or `sky` meshes)
without a spawn or actors:

- an empty named `Camera`, looking along its +X, moves through its action, and
  the cutscene lasts as long as it does; the credits run over the same path,
  slowed down
- every mesh an action moves or poses (its own, a parent's, a skeleton's or
  shape keys) is one of the cast: a model like any other, at most 255
  vertices, baked at 15 frames a second. All the scene's actions play at once
- every other mesh is world

`credits.txt` is groups of up to four lines, a blank line between them, each
line at most 28 letters, digits, spaces and `! , . - : '`.

## Engine limits

- **Collision triangles** span at most 4080 units on each axis; the importer
  cuts bigger ones on a 2 m world grid (more triangles, same shape). Faces
  sharing an edge with a cut triangle are cut at the same points, so no seams
  open. Keep the mesh's own vertices merged too: a vertex in the middle of a
  neighbour's edge (a T-junction) shows as a crack in game.
- **Drawn faces** reaching behind the camera are not drawn, so a big one would
  vanish from some angles with the player standing on it. The importer cuts
  rectangles over 5 m to some 4 m (UV-mapped ones at whole repeats of their
  image, which must repeat within 5 m). Other shapes, anything an animation
  moves and a rectangle beside a face that cannot be cut alike stay whole:
  keep those small where a player gets near.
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
- **Sky meshes**: 4096 triangles in all, counting the pieces of those cut
  to fit (any reaching over 24° from their middle seen from the origin);
  vertex colours only.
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
`shadow` (drop-shadow size, default 16). The five gems and the dragon egg are
assets. A flight level carries more simple models, all flat-lit, from
`models/flight/`: the HUD's tally icons (`tally_ring`, `tally_target`,
`tally_chest`, `tally_flame`, `tally_cycler`, `tally_bobber`, `tally_banker`, tinted per
class), the time bonuses
(`time_bonus_1` .. `_3`, gold) and the results' `caret`.

## Asset rules

Everything here is original, made for this repo. None of the original game's art,
levels, text or audio is ever committed, traced or copied into an asset.

The assets in this directory are dedicated to the public domain under
[CC0 1.0](LICENSE); use them for anything, no credit required.
