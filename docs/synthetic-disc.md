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
slots, so it plays a blank disc as is. These are local, for playing or debugging
one scenario: what CI builds, and the release workflow (on a `v*` tag) attaches to
the GitHub release, is [the world disc](#the-world-disc).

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
output directory (the native build takes at most 64 shots, so a run lasts at
most 1600 VSyncs). CI runs it in the native jobs on macOS and Linux and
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
| `hub`      | 10 + 11    | asset levels (`assets/levels/hub/`, `meadow/`): the hub's portal (a Blender `portal` mesh) streams in the meadow and the player lands in it |
| `updraft`  | 11         | asset level (`assets/levels/updraft/`): a whirlwind (type 300, its plume of particles) lifts the player and sets them gliding onto a ledge, where a rebound wall bounces them back |
| `breakables` | 53       | asset level (`assets/levels/breakables/`): a booster ramp into a supercharge that shatters a breakable rock (type 401, its gem collected), a charge that blows a breakable wall (type 136) into rubble, and a cracking boulder (type 312) flamed: it smokes, bursts, and its gem is collected |
| `urns`     | 20         | asset level (`assets/levels/urns/`): a clay urn (breakable prop, type 146) stops the player; flamed, it breaks (its `Break` animation) and the player walks on through |
| `pads`     | 10         | asset level (`assets/levels/pads/`): running over five pressure switches (type 18) cues a sequenced prop (type 350), which sinks the stone gate ahead (the animation it `drives`); the player runs on through |
| `lamps`    | 12         | asset level (`assets/levels/lamps/`): a flamed lamp (flame trigger, type 157) lights and sinks the gate behind the player, who runs back through and charges a toadstool (charge-reactive prop, type 129) |
| `braziers` | 62         | asset level (`assets/levels/braziers/`): three flames on a brazier (flame switch, type 171) sink, raise and sink the gate behind the player, who runs back through |
| `drums`    | 41         | asset level (`assets/levels/drums/`): the player stands on a damage plate (`"damage"`, `[1]`) unharmed until a war drum (type 461, `slot = 1`) beats and spikes grow out of the plate, which glows with them (the animation it `drives`), then is hurt once |
| `superflame` | 53       | asset level (`assets/levels/superflame/`): a flame leaves an armored breakable wall standing; a superflame giver (type 241) behind the player flies in and grants the superflame, the player turns back and breathes it, blowing the wall apart, then superflames a breakable rock (type 401), which shatters (its gem collected) |
| `checkpoint` | 11       | asset level (`assets/levels/checkpoint/`): past a gem the player touches a checkpoint (type 331), which flashes, then runs on into deadly water (hazard ground, instant death); a life is lost and the level reloads with the player standing at the checkpoint, the gem still collected |
| `flight`   | 25         | asset level (`assets/levels/flight/`): a flight level; the player starts flying (the flight HUD's clock and tally), through two rings (type 340) and a target (type 353, it bursts), then flames a flight chest (type 299) and a flame flight target (type 397, it lights); each pays out its time bonus (types 345..347) onto the clock, and the tally reads 2, 1, 1, 1 |
| `walkers`  | 31         | asset level (`assets/levels/walkers/`): a path walker (type 36) paces off along its path as the player runs up; charged, it dies (its `Dying` animation) and its gem is collected |
| `rams`     | 40         | asset level (`assets/levels/rams/`): a roaming ram (type 466) trots off down the lane as the player runs up; charged, it is knocked away and its gem collected; in a pen beside the lane a war drum's beat (`slot = 1`, raising a flag) traps the other ram (`trap = "Pen"`), which is knocked away once the slot clears |
| `lobbers`  | 51         | asset level (`assets/levels/lobbers/`): a bomb lobber (type 52) lobs bombs (type 55) at the player walking up, and one hurts them; flamed, it is knocked away and its gem collected |
| `shepherds` | 30        | asset level (`assets/levels/shepherds/`): a shepherd (type 271, guard post) flamed glows but stands; charged, it is knocked away and its gem collected |
| `patrollers` | 11       | asset level (`assets/levels/patrollers/`): a flock of three path patrollers (type 10, `group = 0`) flees along its path together as the player runs up; charging through it knocks two away (their gems collected) while the third runs on |
| `guards`   | 30         | asset level (`assets/levels/guards/`): a ring pair of path guards (type 283, each the other's `partner`) circles a well; the player runs up, a guard throws split shots (type 38) and one hurts them; charged, that guard is knocked away and its gem collected while its partner rings on; an unseen floor marker (type 328) settles on the floor triangle beside the spawn |
| `swoopers` | 21        | asset level (`assets/levels/swoopers/`): a swooper (type 230, `dive = 2`) hovering ahead dives at the player, who faces it, and hurts them; charged, it is knocked away and its gem collected |
| `singers` | 54         | asset level (`assets/levels/singers/`): a singing path walker (type 126) walks its ring as the player runs up; charged, it sings (unhurt) while the gate it `drives` sinks, the player runs through, and the gate rises once its song ends |
| `chargers` | 40         | asset level (`assets/levels/chargers/`): a charging guard (type 137, standing) charges the player walking up and rams them (a health), then walks home; charged, it stands unhurt; flamed, it is knocked away and its gem collected, while a patrolling guard (`stance = 1`) walks its beat at the far end |
| `cyclers`  | 45         | asset level (`assets/levels/cyclers/`): a flight level; a cycling flight target (type 162) loops its four small routes about the player's line ahead; flamed, it is struck (throwing shards, types 359..361), pays its time bonus onto the clock, falls to the lake and splashes (type 400), gone; a second one, starting at the third point of its third route, flies its four wider routes off to the side, intact |
| `bobbers`  | 55         | asset level (`assets/levels/bobbers/`): a flight level; a bobbing flight target (type 163) bobs across the player's line ahead; flamed, it is struck, throws off its pinwheel (type 232), pays its time bonus onto the clock, falls to the lake and splashes (type 400), gone; a second one bobs off to the side, starting at the bottom of its bob (`phase` 240), intact |
| `bankers`  | 15         | asset level (`assets/levels/bankers/`): a flight level; a banking flight target (type 308) circles its small ring about the player's line ahead, banking into its turns; flamed, it is struck (throwing sparking embers, types 481..483), pays its time bonus onto the clock, falls to the lake and splashes (type 400), gone; a second one circles its wider, rising and falling ring off to the side, intact |
| `gliders`  | 35         | asset level (`assets/levels/gliders/`): a flight level; the player flies through a ring (type 340), flames a banking flight target (type 308) circling ahead, slower than level 15's and level, and flies through a flight target (type 353); each tallies in its own class; a second banking target circles wider off to the side, intact |
| `trains`   | 15         | asset level (`assets/levels/trains/`): a flight level; a flying train (an engine, type 407, and two cars, type 408, each carrying a car target, type 78) flies an oval whose near side runs down the player's line toward them; flamed head-on, the first car's target bursts (shards, types 359..361) and its blast bursts the other and wrecks the cars and engine (sparking embers, types 481/482, and burning pieces, type 362); both targets pay their time bonuses and tally |
| `barrels`  | 61         | asset level (`assets/levels/barrels/`): the player charges a floating barrel (type 202) in the shallows, which bursts into staves (types 151..153) and its blast knocks them back (a health); flamed, a second shakes a while and bursts, its blast bursting the one beside it; a fourth floats on the deep water, intact |
| `cages`    | 52         | asset level (`assets/levels/cages/`): the player charges three sinking blocks (type 61) in turn, each freeing the escort (type 88) it cages, and runs on through the whirlwind (type 300), off while its formation is unbroken; the escorts fly to it and ring it, and once all three hold their places they spiral away and it starts: the player turns back into it and is lifted onto the ledge |
| `pursuers` | 52        | asset level (`assets/levels/pursuers/`): a chasing path guard (type 62) standing guard sees the player walking up, chases and lunges, its spear (a hurt sphere) costing a health; flamed, it is knocked away and its gem collected; a second walks its ring path at the far end, intact |
| `horns`    | 54         | asset level (`assets/levels/horns/`): an awake charging ram (type 46) rears and charges at the player walking up facing it, and its butt (a knockback hurt sphere) costs a health; flamed, it is knocked away and its gem collected; charged, a big charging ram (type 45) is knocked away and its gem collected; a grazing ram off the path grazes on, intact |
| `yaks`     | 23         | asset level (`assets/levels/yaks/`): a charging yak (type 198) rouses as the player walks up, butts and pins them (its pinning hurt sphere: a health) and holds; flamed, it is knocked away and its gem collected; a tough ram (type 231) staggers at each hit of a long charge and the fourth knocks it away, its gem collected |
| `lungers`  | 14         | asset level (`assets/levels/lungers/`): a lunger (type 335) leaps at the player walking up, its crushing hurt sphere pinning them (a health), and walks home; flamed there, it recoils and leaps again (its second set of animations), missing the player running on; flamed again, it is knocked away and its gem collected; another far off waits on, intact |
| `shooters` | 21         | asset level (`assets/levels/shooters/`): a dozing shooter (type 186) wakes as the player walks up, raises its shield, lowers it, aims and fires a shot (type 197) that knocks them back (a health); charged, it is knocked away and its gem collected; a guard (`guard = 1`) off to the side keeps behind its shield and aims, intact |
| `followers` | 12        | asset level (`assets/levels/followers/`): a flamed chest (type 194) breaks, dropping its own gem, and the three followers (type 13) it holds drop theirs in turn, each where it stands; all collected, while another chest's follower stays held |
| `pods`     | 13         | asset level (`assets/levels/pods/`): a flamed seed pod (type 329) opens, its gem floating above it; the player jumps onto it and takes the gem, and the pod bursts into petals (types 67..69); another, flamed and left, opens and closes again |
| `spinners` | 21        | asset level (`assets/levels/spinners/`): a spin chest (type 390) flamed five times spins its lid (type 392) ever faster until it bursts, its gem collected; the lid flies off at a shooter guard (type 186) at the far end and knocks it away |
| `saves`    | 11         | asset level (`assets/levels/saves/`): the player frees a wisp from a statue standing on its checkpoint (`checkpoint`); the save host (type 110) pops in over it and, the player standing still there, opens the save menu; they continue, back in play |
| `respawns` | 12        | asset level (`assets/levels/respawns/`): the player charges a hopping critter (type 412) away, its gem collected, and runs on down a 40 m field; once they are 0x6000 from its spot, the respawner (type 323) brings it back there |
| `birds`    | 23         | asset level (`assets/levels/birds/`): a circling bird (type 213) takes off as the player walks up, circles over them, flies home and lands; flamed, it tumbles out of the air, dropping a butterfly; another far off perches on |
| `bolts`    | 41         | asset level (`assets/levels/bolts/`): a bolt guard (type 35) winds up and fires bolt pairs (type 494) at the player walking up (a health); charged, it shatters and its gem is collected; another, cued by the player coming within its `range`, runs its path toward them; walking over a tile, the player cues a third by the far wall (its `trigger` the tile) to run its path |
| `beetles`  | 14         | asset level (`assets/levels/beetles/`): a spinner (type 349) rears up as the player walks up; charged, it spins away and bursts, its gem collected; walking on into another, its shove (a knockback hurt sphere) costs a health |
| `sentries` | 11        | asset level (`assets/levels/sentries/`): a sentry (type 121) circles in on the player and lunges, knocking them back (a health); charged as it recovers, it spins away and bursts, its gem collected; another far off waits on |
| `guard_captains` | 31    | asset level (`assets/levels/guard_captains/`): a fighting guard captain (type 253, `post` 3) draws as the player walks up and strikes, pinning them; flamed, it is knocked away. Walking on, the player rouses a lookout (`post` 1), which draws, advances along its path and fights them |
| `post_grabbers` | 51     | asset level (`assets/levels/post_grabbers/`): a post grabber (type 50) and an alarm sentry (type 53) keep by a lantern lighting and going out by turns: lit, the grabber stands down as a lookout (type 51) and the sentry rouses (type 54); dark, the grabber emerges, rushes the player, seizes them and throws them out, and the sentry settles |
| `boulder_throwers` | 43  | asset level (`assets/levels/boulder_throwers/`): a gatekeeper (type 101, `wake` 1, `alert` 1) rises and rouses its group, a boulder thrower (type 100); walking up, the player draws an advancing thrower down its path, which hurls a boulder (type 57) at them, as the gatekeeper stalks them |
| `lunging_guards` | 50    | asset level (`assets/levels/lunging_guards/`): walking up, the player passes a small big-lunging guard (type 130, `big` 0), which butts them; a big lunging guard (type 92) lunges and strikes them twice; up the field a pacing small guard walks its path down at them |
| `comets`   | 50         | asset level (`assets/levels/comets/`): the player walks up to a small lunging guard (`reach` 0x2000), which cues its comet cannon (type 91): the cannon lobs a comet (type 104) at it, and the blast turns it big |
| `barrel_set` | 61       | asset level (`assets/levels/barrel_set/`): a hatch carrier (type 200) lifts barrels out of its hatch (type 154) and throws them tumbling into the pool beside it; walking up past a mount (type 199) carrying a barrel, the player draws a carried thrower (type 201), which raises its floating mine (type 207) and swings it at them |
| `fleeing_walkers` | 32   | asset level (`assets/levels/fleeing_walkers/`): a fleeing walker (type 305) paces its route; the player walking up within its range sends it scurrying at them, bumping them |
| `portal_names` | 20     | asset level (`assets/levels/portal_names/`): walking up toward a portal name sign (type 1, `names` 21), the player brings the camera near and it spells out level 21's name in floating letters |
| `alarm_post_guards` | 14 | asset level (`assets/levels/alarm_post_guards/`): an alarm post guard (type 314) watches and shoves the player; flamed, it walks on to its second post; flamed there, it hands off to its partner, which takes its place and walks on to the third |
| `path_runners` | 43     | asset level (`assets/levels/path_runners/`): a path runner (type 293) watches until the player crosses its tile, then runs its path, prodding a boulder thrower (type 100) awake as it passes, and on home, where it circles away from the player, creeps back and taunts, until flamed as they come up |
| `chunk_operators` | 32  | asset level (`assets/levels/chunk_operators/`): the player walking up brings a chunk operator (type 302) to sink the gate it `drives`, streaming sparks to a chest beside it; another rides the lift it keeps going |
| `runner_spawners` | 32  | asset level (`assets/levels/runner_spawners/`): a runner spawner (type 303) sends waypoint runners (type 304) down its path into the player, who charges it; another sends its runners at a bolt caster, which flinches |
| `carriers` | 32         | asset level (`assets/levels/carriers/`): walking off a ledge into a pit, the player is caught by a carrier (type 109), which lifts them out and carries them to the far ledge, its two escorts beside them |
| `annex`    | 11         | asset level (`assets/levels/annex/`): the exit whirlwind takes the player to the gated hall; with a level exited, collecting its gem makes its exit-gated prop (type 49) sink the gate, and they walk through |
| `gated_hall` | 10       | asset level (`assets/levels/gated_hall/`): a hub with a portal to the annex; booted directly, no level has been exited, so its gate stays shut |
| `first_flight` | 15 + 10 | asset levels (`assets/levels/first_flight/`, `sunk_gate/`): a flight's clock runs out and its results come up; the player tries again, then leaves for the hub, where they land at the flight's portal: the flight visited, the hub's sequenced prop (type 350) has sunk its gate, and they run through |
| `sunk_gate` | 10        | asset level (`assets/levels/sunk_gate/`): that hub booted directly: no flight visited, its gate stays shut |
| `ambience` | 11         | asset level (`assets/levels/ambience/`): ambient sounds (type 286) about a field: a brook, birds, a bird flying round its path, frogs, and a waterfall too far off to hear (`heard`, `silent`) |
| `garden`   | 10         | asset level (`assets/levels/garden/`): one static prop of each model (`actor_kinds.STATIC_PROPS`) along a walk; the player walks up to a column, which stops them |
| `vault`    | 64         | asset level (`assets/levels/vault/`): a loot critter carries a vault key (type 181); flamed, it leaves it spinning; the player takes it, and by the lock (185) it flies in and sinks the gate they walk through |
| `causeway` | 62         | asset level (`assets/levels/causeway/`): the exit whirlwind takes the player to the nexus; level 62 visited and exited, its two hub path gates open and they walk through both |
| `nexus`    | 60         | asset level (`assets/levels/nexus/`): the last hub; on a fresh game its hub path gates (type 208) keep both gates shut |
| `heist`    | 64         | asset level (`assets/levels/heist/`): two loot thieves (type 177) a turning fan's animation brings out: one flies in and round its loop overhead, the other darts about a little ring; flamed down, it yields a vault key, which opens the gate the player walks through |
| `clinic`   | 24         | asset level (`assets/levels/clinic/`): the whole fight with the masked healer (type 371): the player takes his strike, then flames his back in each of his three rounds; he sheds a gem and sinks a gate a round, and bursts |
| `storm`    | 34         | asset level (`assets/levels/storm/`): the whole fight with the storm wizard (type 495): a storm patch's bolt strikes the player; flamed each time he sinks, he sheds a gem, opens the gate and flies on, and falls the third time |
| `jester`   | 54         | asset level (`assets/levels/jester/`): the whole fight with the jester (type 150): his rock hits the player, who chases him over seven hops, flaming him where he stands his ground, through two gates he sinks, till he bursts |
| `foundry`  | 44         | asset level (`assets/levels/foundry/`): the whole fight with the automaton (type 48) and his power pods (65): he lobs a bolt, catches a gatekeeper (type 170) and flings it through his first two pods, runs up the hall, and falls once the player has charged the other two |
| `warlord_hall`   | 63         | asset level (`assets/levels/warlord_hall/`): the whole fight with the warlord (type 161): his trail bombs, the vault key that sets him running, his run, his escape past the door he waits at, and his fall |
| `warlord_ending` | 63 + 60 | asset levels (`assets/levels/warlord_ending/`, `nexus/`) and an ending (`assets/endings/farewell/`): the same fight, played on past his fall: the ending cutscene (a balloon drifting off, birds), the credits, and the last hub |
| `treasury` | 64 + 60 + 10 | asset levels (`assets/levels/treasury/`, `nexus/`, `hub/`) and the same ending: short of all 14000 treasure, a vault timer (type 217) lets the lift lead back to the last hub |
| `callers`  | 44         | asset level (`assets/levels/callers/`): two boulder throwers (type 102) circle a gatekeeper (170), which sends one, then the other, hurtling at the player as they come near; another gatekeeper hops to the far one of its two posts as the player walks on |
| `bog_watch` | 42        | asset level (`assets/levels/bog_watch/`): a roaming ram (type 466) runs from the player to a lookout bog gunner (28), which nudges its panel over and stands guard; a gunner marches with a charging guard (137) behind it, until the guard charges the player |
| `ram_shoot` | 41        | asset level (`assets/levels/ram_shoot/`): a bolt guard (type 35) shoots three roaming rams (466) one after another as the player comes near; walking on, the player cues another, and both of its group run their paths |
| `escort`   | 53         | asset level (`assets/levels/escort/`): a superflame giver (type 142) circles with a rock thrower (134) walking after it; the player crossing its tile draws the thrower, and once they charge it away the giver grants its superflame |
| `captives` | 31         | asset level (`assets/levels/captives/`): a sorcerer (type 326) walks its path round and round, casting at the villager (270) it holds, who starts at each cast; it rests on the way, raising the post it `drives`; the player coming near, it lets go and stands watching, the villager's floor marker (328) comes over it and it chats |
| `gunner_posts` | 62     | asset level (`assets/levels/gunner_posts/`): a burst gunner (type 145) starting with the player within its `restart` mesh walks to its post at once; a lob gunner (148) waits for the player to cross its tile, then walks its second route and lobs at the points of its first |
| `shepherd_flocks` | 31  | asset level (`assets/levels/shepherd_flocks/`): two shepherds (type 271, `post` 1) run to their posts as the player comes; a pair (6) on patrol closes in from both sides and swings (a health); a patroller (7) leaves its round to chase |
| `shepherd_riders` | 31  | asset level (`assets/levels/shepherd_riders/`): a shepherd (type 271, `post` 5) leaps onto a guard captain (253, `post` 2), who carries it after the player; the captain flamed away, it is thrown clear, comes itself and is charged away |
| `crooks`   | 31         | asset level (`assets/levels/crooks/`): a shepherd (type 271, `post` 10) throws crooks (315) toward the two guard captains (253) it covers, and watches once one falls; another (4) sends its captain, who shoulders the player away (a health) |
| `lookouts` | 31         | asset level (`assets/levels/lookouts/`): a villager (type 270) starts to talk and wakes its `partner`, a guard captain on its ledge (253, `post` 5), who stalks up, shoulders the player away (a health) and walks home |
| `choir`    | 54         | asset level (`assets/levels/choir/`): two paired singing path walkers (type 126, `role` 2) share a gate: the first's song sinks it half way, the second's all the way, and the player runs on over it |
| `duet`     | 50         | asset level (`assets/levels/duet/`): two two-gate singing path walkers (type 126, `role` 4): the first's song sinks one gate, the second's the other, and the player runs on over both |
| `gossips`  | 31         | asset level (`assets/levels/gossips/`): `villagers` in level 31, whose code has a villager with `calls` (type 270) sound at its friend as it starts to talk |
| `fence_break` | 53      | asset level (`assets/levels/fence_break/`): a supercharge off a booster ramp bursts a fence guard (type 203) into its six pieces |
| `volley`   | 53         | asset level (`assets/levels/volley/`): a fence captain (type 204) fires his volley at the player walking up to him (a health), then relocates along his path |
| `goal_runner` | 43      | asset level (`assets/levels/goal_runner/`): a path runner (type 294) passes the goal of its 12-point run with the player near, stands lookout at its end, and goes once they come up |
| `foundry_return` | 44   | asset level (`assets/levels/foundry_return/`): the fight of `foundry`, then his gem, a checkpoint (type 331) and deadly water: back at the checkpoint the automaton (type 48) and his pods are gone and his gates open |
| `storm_return` | 34     | asset level (`assets/levels/storm_return/`): the storm wizard (type 495) is struck once, the player takes his gem, touches a checkpoint (type 333) and dies in deadly water; back there the gate is still down and he is in his second round, where they strike him again |
| `platform_charge` | 52  | asset level (`assets/levels/platform_charge/`): a supercharge off a booster ramp breaks a bobbing platform (type 296), which crumbles; its rider (type 298) drops from it and bursts |
| `duel`     | 20         | asset level (`assets/levels/duel/`): two soldiers (type 214, `role` 3) fire their fireball cannons (225) at each other in turn; the player walks in between, both turn gunners and a fireball (237) strikes the player |
| `hop_thrower` | 44      | asset level (`assets/levels/hop_thrower/`): a boulder thrower (type 102) hops from one point of its path to the other as the player walks from its second mesh into its first |
| `mine_run` | 61         | asset level (`assets/levels/mine_run/`): a charged floating mine (type 207) runs into the barrel (202) a mount (199) carries, which bursts and knocks the mount away; a charge opens a sealed hatch (154), whose mine runs up the field and bursts by a barrel |
| `barrel_brawl` | 61     | asset level (`assets/levels/barrel_brawl/`): a carried thrower (type 201) swings its barrel down on the player and gloats; they flame the barrel, which bursts in its hands, and it fights on bare-handed until flamed |
| `villagers` | 30        | asset level (`assets/levels/villagers/`): a chatting villager (type 270, `role` 0) turns to the player walking by and talks, raising the sign it `drives`; up the field another (`role` 1), facing its friend, cowers as the player comes near and runs off between its path's points |
| `hums`     | 34         | asset level (`assets/levels/hums/`): a humming bell (type 497) streams sparks to its target (a floor marker) and plays the gate it `drives` up and down by turns; the player flames it, and it rings out and is gone, the gate settling back |
| `fireballs` | 20        | asset level (`assets/levels/fireballs/`): up the field a gunner soldier (`role` 8) mans a fireball cannon (type 225), lobbing fireballs (type 237) at the player; nearer, a cannon crewed by a patrolling soldier, which the player flames; crewless, the cannon flamed from behind lobs a fireball at its mark, a reward burst (type 417), which bursts and sinks the gate it `drives` |
| `soldiers` | 20         | asset level (`assets/levels/soldiers/`): a patrolling soldier (type 214) alerts at the player walking up, chases and shoves them (a health); flamed, it is knocked away and bursts. Up the field a soldier (type 216, `role` 5) wandering by its post (`link`, a breakable prop) shouts and runs into it; the player flames the post to pieces, and the soldier crouches where it stood, out of reach |
| `lane_runners` | 63     | asset level (`assets/levels/lane_runners/`): a lane runner (type 159) carrying a gem worth 5 (`carries`) watches the player walk up, then bolts round its path up the field, gem and all |
| `captains` | 53         | asset level (`assets/levels/captains/`): a fence captain (type 204) watches the player walk up the field; stepping onto each stone tile, they rouse the next sleeping fence guard (its `captain`, its `trigger` the tile), which the captain wakes with a wisp |
| `fence_guards` | 53     | asset level (`assets/levels/fence_guards/`): a fence guard (type 203, `wake` 1) stirs and, as the player walks up, winds its club round and swings it down on them, pinning them; another keeping to a fence across the field (its `path`) slides along it into their line; a third sleeps on (`wake` 0) |
| `sentinels` | 33        | asset level (`assets/levels/sentinels/`): a sentinel (type 285, `reach` 0x1800) starts at the player walking up and casts homing wisps (type 295) that strike them; walking up again, the player flames it and it is knocked away; another walks its path up the field, casting |
| `tethered` | 33        | asset level (`assets/levels/tethered/`): the player charges a chest at the start, its gem collected; a tethered guard (type 66) bound to it (`owner`) up the field stirs, freed, and its keeper (type 284, `keeps` it, `command` 4) bids it swat him: it swats the keeper away; walking on, another crouched on the lane rises and slams down at them, crushing and pinning them |
| `rock_throwers` | 53    | asset level (`assets/levels/rock_throwers/`): a rock thrower (type 134) throws a rock (type 135) skimming the ground at the player walking up, which bursts on them (rubble, types 458, 459), knocking them back; charged, it is knocked away and its gem collected; a tile at the start (its `trigger`) armed another up the side, which walks its path toward the lane |
| `bog_gunners` | 42      | asset level (`assets/levels/bog_gunners/`): a bog gunner (type 28, `range` 5) advances on the player walking up and blasts them; charged, it is knocked away and its gem collected; walking on, a lookout by a fence panel (`role` 2, its `partner` a toppling prop, type 487) starts at them and blasts them too |
| `platforms` | 52        | asset level (`assets/levels/platforms/`): a low bobbing platform (type 296, `big` 0) floats over the lane with a rider (type 298) on it; the player walks in under it and, near the top of its bob, the rider stomps down at them; a big one off to the side rides 4 m up and down, starting at the bottom (`phase` 0x80) |
| `tossers` | 23         | asset level (`assets/levels/tossers/`): a gem tosser (type 205) spins a gem worth 10 (its `gem`) overhead; charged through, it tosses the gem toward the player, and walking back they collect it; another, holding nothing, looks on |
| `post_guards` | 12      | asset level (`assets/levels/post_guards/`): a post guard (type 165) waiting between two posts runs out to the one on the lane as the player walks up and hops there; charged, it is knocked spinning away and its gem collected; walking on, a watcher (`stance` 2) starts hopping and two ambushers (`stance` 3, each the other's `partner`) shout and run down toward the lane, hopping at the player; a lunge hurts them |
| `flocks`  | 10         | asset level (`assets/levels/flocks/`): two flock leaders (type 339) with gem holders (type 351); the player charges up the field: a stray in the way rouses too late, and the hit sheds its `hoard` (a holder worth 5) and its own gem round it and knocks it away; the lead ram ahead rouses, and the hit sheds the first of its `holders`, scattering a gem, and sends it bolting round its loop; walking back the player collects all three |
| `critters` | 64        | asset level (`assets/levels/critters/`): two loot critters (type 179); the player walks up the field: one, carrying a gem (`carries`) on its back, flees round its one-point path's home ahead, gem and all, and stops to watch from behind it; the other dashes off along its path by the side, walks on once clear and stops at its end |
| `squires` | 13         | asset level (`assets/levels/squires/`): a ring ward (type 23, its `link` the squire) circles its ring's centre; its squire (type 395, its `ward` the ward), waiting on the ring, sets off as the ward comes by and runs the ring after it, back to its place; charged there it is knocked spinning into the air and bursts, its gem collected, and the ward, passing its place on the ring, leaves it and walks on along its path |
| `wards`    | 13         | asset level (`assets/levels/wards/`): the player charges a patrol ward (type 23) walking its path across their way; its gem collected, it lies dazed and bursts once they are far; a ward guarding the far end walks at them and shoves them back with its shield (a health) |
| `quiet_rams` | 43      | asset level (`assets/levels/quiet_rams/`): a quiet roaming ram (type 453) trots off down the lane as the player comes; charged, it tumbles away and bursts, its gem collected |
| `boars`    | 12         | asset level (`assets/levels/boars/`): a path charger (type 166) paces its lane; turning at its far end with the player ahead, it charges down the lane and butts them flying back along it; flamed from behind, it keels over and bursts, its gem collected |
| `snowballs` | 23        | asset level (`assets/levels/snowballs/`): a snowball thrower (type 211) wakes and throws; charged mid-throw, it is knocked away and bursts, its gem collected; a quicker one (212, `wake` 9) wakes as the player walks on, and its snowball (type 209) costs a health |
| `bells`    | 21         | asset level (`assets/levels/bells/`): flamed, a bell (type 206) swings and rings, sending out a ripple (type 493), rings on and settles; charged, it only wobbles (`seen_anims`); another (239) stands by |
| `posts`    | 40         | asset level (`assets/levels/posts/`): a charged bell post (type 475) rings; another, flamed, is knocked askew and holds so, and flamed again rings askew |
| `ferns`    | 10         | asset level (`assets/levels/ferns/`): animated scenery (types 336, 342) sways; a flamed fern curls up and holds so (`seen_anims`); a timed emitter (type 11) gives off motes; an unseen patch rider (type 391) standing behind a wall, facing in, takes the wall's triangle and sparks out of it |
| `lanterns` | 51        | asset level (`assets/levels/lanterns/`): a steady lantern (type 122, `steady` 1) flamed lights with a burst of flame (type 124) and stays lit; another lights and goes out by turns |
| `fences`   | 42         | asset level (`assets/levels/fences/`): a one-shot prop (type 487), a fence panel, flamed falls flat and stays so |
| `cannons`  | 41        | asset level (`assets/levels/cannons/`): a flamed cannon (type 402, its barrel a drawn-only mesh) smokes, sparks and fires: its shot arcs down its path and shatters its `target`, a breakable rock |
| `catapults` | 22        | asset level (`assets/levels/catapults/`): a flamed catapult (type 218) flings the gem it holds (`gem`) over the player to where the gem was placed, and they run back and collect it |
| `gated_updraft` | 11    | asset level (`assets/levels/gated_updraft/`): a whirlwind waiting on a gem worth 1 (its `owner`) lets the player run through it; once they collect the gem beyond it, running back into it lifts them onto the ledge |
| `idle_updraft` | 11     | asset level (`assets/levels/idle_updraft/`): an idle whirlwind (`idle` 1) stays off as the player walks up beside it, starts 0xB4 frames later, and lifts them onto the ledge |
| `runners`  | 22         | asset level (`assets/levels/runners/`): a two-path runner (type 226) guarding the lane swipes at the player with its club (a hurt sphere: a health); charged, it is knocked away and its gem collected; a guard lookout (type 229) beside the lane swipes them away; an armed one runs its route down to the lane as they come; the lookout, the player within its `range`, calls an idle runner (a one-route `path`; its `rouses`), which walks back to its post and guards |
| `sorcerers` | 31        | asset level (`assets/levels/sorcerers/`): a sorcerer (type 326) right ahead of the player is flamed before it can cast, its gem collected; another watching a point up the field conjures and casts homing wisps (type 295) that knock the player back (a health) |
| `casters`  | 32         | asset level (`assets/levels/casters/`): a bolt caster (type 301) beside the player is flamed as it notices them, its gem collected; another practises on its `target`, a chest, while the player is away |
| `brutes`   | 12         | asset level (`assets/levels/brutes/`): a hammer guard (type 115) slams its hammer down on the player walking up, pinning them (a hurt sphere: a health), and gloats; flamed, it is knocked away and its gem collected |
| `brawlers` | 21         | asset level (`assets/levels/brawlers/`): a brawler (type 184) punches the player walking up (a hurt sphere: a health); flamed, it is knocked away, the swooper riding it (type 230) flies off in feathers, and its gem is collected |
| `tramplers` | 42       | asset level (`assets/levels/tramplers/`): a charging guard (type 137, `range` 16, `speed` 0x1C0) up the field sees the player at the start and charges, trampling a lurker (type 403; `tramples` 403) by its way, which is knocked away, and rams the player (a health); a lurking guard (`lurk` 1) by the start is gone as it starts |
| `lurkers`  | 42         | asset level (`assets/levels/lurkers/`): a lurker (type 403) lashes its tongue (type 31) at the player walking up (a health); charged, it is knocked away and its gem collected; another hops between its path's points |
| `bolt_sentries` | 41    | asset level (`assets/levels/bolt_sentries/`): a bolt sentry (type 467) rouses and zaps the player with a held bolt (a health); flamed up close, it is knocked away, its gem collected; an unguarded one summons its guards (type 343) as they come; cued, one leaps across to its post (`cue` 1) and one patrols its path to the end (`cue` 2) as they come |
| `grabbers` | 42        | asset level (`assets/levels/grabbers/`): a grabber (type 476) rises from its lair as the player walks up, rushes, seizes and carries them, and throws them clear (a health), then goes back |
| `gunners`  | 62         | asset level (`assets/levels/gunners/`): a burst gunner (type 145) fires bursts of shots (type 156) at the player walking up, knocking them back (a health); charged, it is knocked away, its gem collected; a sweep gunner (type 147) sweeps its fire across the lane; walking over a tile, the player arms a burst gunner far up the field (its `trigger` the tile), which walks its path down to the end and watches |
| `lob_gunners` | 62      | asset level (`assets/levels/lob_gunners/`): a lob gunner (type 148) lobs bombs (type 176) at the player coming up the field (a health), swipes at them up close, and flamed is knocked away, its gem collected |
| `hooded_guards` | 24     | asset level (`assets/levels/hooded_guards/`): a horn lookout (type 372) blows its horn as the player walks up and the hooded guard (type 370) it `rouses` chases and rushes them, butting them back (a health), brakes toward its path and stands guard |
| `balloons` | 60 + 20    | asset levels (`assets/levels/balloons/`, `airfield/`): the player walks up to the balloonist (type 192), who shows his roster of hubs; they pick level 20, board his balloon (type 416), lift off, and the airfield streams in, where the balloon comes down and sets them on its spawn |
| `round_trip` | 60        | asset level (`assets/levels/round_trip/`): the balloonist flies the player to level 10, which the disc lacks: a way station (`assets/levels/way_station/`) stands in, and its own balloonist flies them back |
| `egg_hint` | 30          | asset level (`assets/levels/egg_hint/`): talked to again short of 5 eggs, level 30's balloonist (type 189) tells of an egg thief and flies the player to its level (22, a way station) |
| `meadow`   | 11 + 10    | asset levels: the hazard pool costs a health, a charged ram (rearing critter) drops a butterfly that the companion eats (health back), companion food, a charged egg thief frees its egg, which counts, and the exit whirlwind lifts the player back to the hub |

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

## The world disc

`indigo world` (`world.py`) builds one blank disc with a level in all 35 data
slots, each its own scene (`assets/world/<id>/`) or one `assets/world/world.toml`
names, and the ending's slots. Every level gets sky chunks, as any may be arrived
in. `scenario.json`'s `spawns` has each level's spawn point. Four suites play it,
several runs at a time, and `indigo world test` plays all four on one build:

- `indigo world check` boots the disc straight into each level, leaves the pad
  alone for 300 VSyncs and fails a level that crashes, hangs, is not in gameplay,
  is not the level asked for, or whose player is not standing where it spawned (or
  flying).
- `indigo world links` plays `assets/world/links.toml`: through each portal, and
  back by the level's exit whirlwind or a flight's results. A way back fails unless
  the player is first seen in the hub at that level's portal; they glide on from
  there and land about 7 m in front of it, so a hub keeps that ground clear. Level
  63 is left by the ending instead. It also flies from level 60 to each other hub.
  Level 60's three gated portals start in a level whose exit (or visit) opens the
  gate: 61, then a wisp of the hub's freed, for 62; 62 for 63; 64 for itself, whose
  own condition is the whole game's treasure.
- `indigo world areas` plays the scenes levels include (`areas.py`), each one's
  `scenario.toml` with `assets/world/<id>/areas.toml`'s changes. Each run has a disc of
  its level, that level's hub and way stations for a balloonist's flights, the level's
  spawn point moved to the area's (and a flight level's HUD with it: its clock stands
  still until the player has been near).

- `indigo world tour` plays `assets/world/tour.toml`'s legs: a world each, from its hub
  on a fresh game to the next hub, meeting the goal that opens it with what the levels
  hold. World 1's frees the hub's four wisps, two of level 12's and all of level 13's,
  exactly the ten the balloonist asks for, and flies to level 20. World 2's takes 1300
  treasure from levels 21 to 24, past the 1200 asked for, and flies to level 30. World
  3's charges down five egg thieves in levels 31 to 33, all the eggs asked for, and
  flies to level 40. World 4's asks for more wisps than it holds, so its leg starts with
  all of worlds 1 to 3 found: a save image (`save_game.py`) the native build applies
  (`debug.start.save`). It frees the last four of 50 and flies to level 50. World 5's
  starts from the same finds, takes the last 500 of 6000 treasure and flies to level 60.
  World 6's, with worlds 1 to 5 found, opens two of the last hub's gates, beats the warlord
  and sees the first ending. A seventh, with all but levels 60 and 64 found
  (`but`), opens the third gate and takes all 14000 treasure to the second ending. A run
  is probed at most 64 times, so a leg's probes are hundreds of VSyncs apart and its
  checks are totals.

open-spyro's CI checks out a pinned tag of indigo and runs `indigo world test` with the
commit's native build on each host (its `tools/indigo_world.sh`), so an engine change
that breaks a portal, an actor or a goal fails there. `world.toml`'s `[local]` lists
the scenarios that leaves out, each with why: those built in Python, which test the
builder, and those whose boss, gates or flights the level has already. A unit test holds
every other one to being some level's area. `test` deletes the dumps of the runs that
pass, 30 GB in all; the suites by themselves keep them.

The build counts what each level holds (`quota.py`) against the game's own tables
(`game.LEVEL_TOTALS`; the EXE's `g_abLevelTotalDragonsTable`, `g_anLevelTotalGemsTable`
and `g_abLevelTotalEggsTable`) and fails a world `world.toml` calls `complete` over any
difference. What an actor drops once, it drops no more: a killed one that comes back has
its `dropKind` turned to the random roll, so each is counted once. A flight's bonuses
(`g_anFlightCourseBonusTable`) are 60 gems for each class of 8 and 60 for all 32 in one
run. The count is of what is placed, not of what can be reached.

`indigo world build` prints each level's use of its limits (`budget.py`). The RAM a
level may take is what lies between the end of its overlay, where its world bundle,
data-ext and archive chunks go one after another, and the primitive buffers: 1019 KiB
under the largest overlay. Nothing checks it in the game.

A level placed by a balloon's landing is put on the collision's 16-unit grid, so up to
half a step from the landing point: off it, a scene's floors and ramps round
differently than at the default origin, and a scripted run drifts off its line.

Arriving through a portal, the player circles above the spawn and glides down about
2.4 m behind it, so every level needs ground there. Boss levels (24, 34) hold the
player for their boss's entrance, some 5 s. Level 30's balloonist flies to levels 11,
21 and 22 as well as the hubs, so those have balloons.

A hub's portals stand left, half left, ahead, half right and right of its spawn. A
script turns the player with a short press and runs once the camera has swung round
behind them (some 5 s for a right angle), as `up` is away from the camera.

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
both texture pages (world textures plus the player's skin, the flame, shadow
and sprite textures the archive's texture words point at and the particles', from
`assets/textures/engine/{player,flame,shadow,sprite,particle}.png`, box-filtered
to 32 x 32 and 16 colours (and `sheen.png`, kept 192 x 128, where a model shines); `Level.engine_textures` swaps the last four per
level), a plain sky (or a generated dome, `sky_dome`, and modelled sky meshes,
`sky_mesh`), 80
samples (sound ids 0..79 map to them: background sounds, else tones), the runtime archive (spawn point,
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
- Each level has a death plane (`g_anLevelDeathPlaneZTable`, `game.DEATH_PLANE_Z`):
  the player only lands with its centre at or above it, so a floor below it
  leaves them falling in place forever (FALL, and after a while a CD read that
  never ends). Most levels put it at 0x400, but 21..24, 30..33, 43 and 50..54
  put it 8000..32000 up. The builder refuses a spawn floor below it, and the
  importer's default origin sits at least 0x1C00 above it.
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

**Portals, exits and skies**

- A portal needs its guide actor (type 398): with none, the trigger starts the
  load with the camera still colliding against a world being streamed over,
  which crashes. The guide's camera path must cross the opening, and the load
  starts when the camera touches the portal's trigger region.
- The level transition waits for its sky tilt to wind down, which only
  happens while the active sky has chunks: a portal's destination sky needs
  some. Every original portal carries its destination's sky section byte for
  byte; the disc writer (`scenario.write_disc`) gives a portal the sky of
  the level it leads to when the disc carries it (`Level.destination_skies`),
  else a generated dome of the portal's `sky` colour.
- An arriving level needs sky chunks too, so an asset scenario's `levels`
  must ask for a dome (`indigo_sky_dome`) or model a sky (`indigo = "sky"`
  meshes), which they then have booted directly too.
- Sky chunks (`sky.py`, `geom/sky.py`; `EmitSkyMesh`) are drawn
  camera-centred, rotated but not moved by the camera: a vertex is a
  direction, on the original skies always 1024 long. The words are in the
  GTE's camera-space input frame, where world `(x, y, z)` is `(-y, -z, x)`: a
  vertex is world `(origin x + vx, vy - origin y, vz - origin z)`, and the
  "cull centre" sits on the sphere in the chunk's direction. The "radius" is
  a cull depth, not a size: the chunk is skipped unless the centre lies
  deeper than it in front of the camera, and the original skies set it to
  `1024 * cos(43° + spread)` (43° the screen corner's angle off the view
  axis, `spread` the chunk's widest angle from its centre), so a chunk is
  drawn whenever any of it may be on screen. Vertices are projected with no
  near-plane clip, so chunks stay narrow (the builder: at most 24° from
  their centre, cutting a wider triangle into an even barycentric grid of
  pieces; seen from the sphere's centre the pieces' corners lie on the
  triangle's edges, so uncut neighbours meet them without cracks).
- A sky chunk holds at most 256 vertices (they are projected into the 1 KiB
  scratchpad; a face's second and third indices are bytes) and 255 colours;
  a sky at most 255 chunks (the visible-chunk list's 256 words, and the vis
  zones' byte lists). Triangles are opaque gouraud (flat when the three colour
  indices match), never culled or sorted: drawn in chunk and face order, so a
  later one covers an earlier one. Each costs a primitive in the frame's draw
  buffer; the original skies have up to 4278 triangles in up to 191 chunks.
- An exit whirlwind (type 9) loads the hub of its world (`level_id / 10 *
  10`), which the disc must carry; it lifts the player while they are
  0x201..0x4000 above it, so it sits `actor_kinds.EXIT_SINK` below its floor.
- A whirlwind (type 300) has no model: the loader hides an actor whose mesh
  slot is empty, but its record needs `frame_rate` and `cull_radius` 0 as the
  originals have, or the frame's sprite pass writes out of bounds. It lifts
  the player while they are inside `radius` and more than 0xC00 below its
  `height`, then leaves them gliding the way it faces.
- A breakable wall (type 136) has no collision of its own: at its first update
  it spawns four parts (type 132, which no overlay ticks) 0x190 and 0x320
  either side of it across its facing, and a hit on any part breaks it. The
  parts are upright capsules, 0x190 wide and 0x578 up and down (a model
  asset's `hit_height`). The wall stands `actor_kinds.WALL_RISE` above its
  empty.
- A cracking boulder's burst debris (types 152, 153) are simple models on the
  disc; full models (`actors/pebble`) draw and tick as well.
- A floating barrel (type 202, level 61's overlay only, `FloatingBarrelState`,
  0x18 bytes: `timer`/`blast` shorts 0x00/0x02, `rider` 0x04, `heading` 0x08,
  `sink` 0x0C, `link` 0x10, `scorchBand` 0x14) does nothing while afloat
  (mode 0) but despawn once the holder its `link` names goes dormant; the
  builder's `link` is -1 (none; every original names its mount, type 199, or
  carried thrower, 201). It bobs only in its model's Float animation. A charge
  or supercharge bursts it (mode 2); a flame starts its fuse (mode 1, `timer`
  0x3C ticks, its second animation). Bursting, it drops 0x1CD, spawns four
  each of types 151, 153 and 152 (staves and splinters, as a cracking
  boulder's debris: a scene with both shares one set of models, the first
  actor's) and blasts (mode 3) for 8 updates: within (`timer` + 3) * 0x90 it
  knocks the player back once (`SPYRO_EV_KNOCKBACK_2`: a health), pushing them
  away by (0x1000 - distance) / 64, and contacts actors within (`timer` + 2) *
  0x100 as a flame plus supercharge, so a barrel near it bursts at once; then
  it despawns. Its model's collision is the originals' sphere (radius 512)
  round its centre, which settles on the ground or water below (half sunk),
  so it blocks the player but is no floor: a player landing dead centre rests
  on it falling (FALL), and slides off anywhere else.
- A sinking block (type 61, level 52's overlay only, `SinkingBlockState`:
  `partner` 0x00, `depth` 0x04) frees its escort when hit (any hit): it sets
  the escort's mode to 1 (`ESCORT_TWEEN_IN`), records both kills and sinks
  (mode 1, its second animation), settling `depth` (to 0x78) below the
  ground, and despawns once the animation plays out; the model's animation
  carries it out of sight. A formation escort (type 88,
  `FormationEscortState`, 0x24 bytes: `leader` 0x00, its whirlwind;
  `partner` 0x04, the lead or -1; `path` 0x08; `tweenLeg` 0x0C; `timer`
  0x18, 0xFF so its first tween step snaps to its path's first point;
  `slot` 0x1C; `speed` 0x20; its PathData after it) waits in mode 0 until
  its `dropKind` is nonzero (a reload sets it: it then joins at once), so
  its record's `drop_kind` is 0, not the builder's 0xFF. Freed, it tweens
  along its path 0x20 updates a leg (`TWEEN_FLY`), then steers to its slot
  (slot * 0x55) on a 0x600 ring round its leader, 0x200 above it, and holds
  (mode 3). A holding wing sets bit `slot` in its lead's `subMode` and
  breaks away once the lead does; the lead breaks away (mode 4) once its
  `subMode` is 6 (both wings have held) and the player is within 0x1800 of
  the leader, and sets the leader's `flags` to `WHIRL_F_MARK` alone. A
  breaking escort spirals up and away for 0x78 ticks, then bursts into
  streaks and despawns; a wing still flying in then keeps ringing the
  whirlwind. The leader is gated (`WHIRL_F_GATED`) on its owner `idx`
  (0x10): a key, statue or gem opens it, anything else keeps it shut (no
  plume, no lift). The originals' owner is -1, which reads the record before
  the actor list; the builder names the lead escort instead. Escorts never
  touch the player and have no collision. A formation's three are one
  activation group (`Actor.group`; nothing else is in it), numbered by the
  builder as the originals': with one of them within `update_dist` (16) of
  the player all three update, so one far out on its path flies on; with
  none near they hang where they are until the player is back.
- A chasing path guard (type 62, level 52's overlay only,
  `ChasingPathGuardState`, 0x30 bytes: `home` 0x00, `timer` 0x0C (0xFF),
  `knockHeading` 0x10, `speed` 0x14, `zSpeed` 0x18, `path` 0x1C, `node` 0x20
  (-1: its path's current point), `onPath` 0x24, `lastSnd` 0x28, `sndTimer`
  0x2C; its PathData after it) walks its path forward round and round
  (`FollowActorWaypointPath`, 0x5C a frame) or, with `onPath` 0, stands at
  `home` facing the player. Drawn, within 0x800 (and 0x800 up or down), the
  player in its line of sight and within 0x20 of its facing, it chases (mode
  2) for 0x78 frames, lunging (mode 3, its animation played out) once lined
  up within 0x18; then it returns (mode 1) to its path's nearest point or
  home. Its code never hurts the player: the originals' attack frames switch
  to a collision model whose second shape is a sphere round vertex 0 (the
  weapon) raising `SPYRO_EV_HIT`, which a model asset's `[hurt]` builds.
  Any hit knocks it away (mode 4) with a tumble death drop.
- A charging ram (types 46 and 45, the big one; level 54's overlay only,
  `ChargingRamState`, 0x4C bytes: `init` 0x00, `mode` 0x04 (nonzero:
  awake), `knockSpeed` 0x08, `knockZSpeed` 0x0C, `heading` 0x14, `home`
  0x24, `lookAwayTimer` 0x30, `reaimTimer` 0x34, `charged` 0x38, `saved`
  0x40, `heavy` 0x44 (1: its death drop always rolls), `timer` 0x48) grazes
  (mode 0) or, awake, watches (mode 2), turning to the player, and butts
  one within 0x708 (0x5DC the big one; modes 1 / 3) once its 0xA0-frame rest
  is over, shoving them through the butt's first 10 frames; the originals'
  butt frames carry two horn spheres raising `SPYRO_EV_KNOCKBACK_2`, which
  is what costs the health. An awake type 46 rears (mode 6) once the player
  within 0x2000 faces it (0x26) and the camera faces it (0x23), charges
  (mode 5) at 0x64, butts once within 0x4B0 and lined up, and walks home
  (mode 100, its charge animation) past 0x2800 from home or after the
  player looks away (0x31) for 0x28 frames. Flame or a supercharge knocks
  type 46 away (mode 4); a charge or supercharge knocks type 45 away. The
  originals draw type 45 on the secondary list (`render_list` 0x90, for its
  flame glow), and so does the builder.
- The secondary draw list (`render_list` 0x80 on,
  `EmitSecondaryActorPrimitives`) draws a triangle with face flag 4
  (`mesh.FACE_SHEEN`; a model material's `indigo_sheen`) by the actor's tint
  word. With a `tint_mode`, it is opaque, in a map sampled by its vertices'
  normals (u their heading, 128 texels a turn, 0..191; v their pitch, 4..124)
  times its vertex colours, `tint2` added to their red and taken from their
  green and blue: `TickActorFlameGlow` raises it to 0x60 in flame. Those UVs
  are absolute, so the map lies in a texture page's corner: the archive's
  last word pair names its CLUT and page (the originals' is 8-bit; the
  builder's, `textures/engine/sheen.png`, 4-bit, packed only into a level
  with such a model). The face keeps three texture words, unread.
  Without a `tint_mode`, an untextured one (`indigo_tint`) is flat, the tint
  word (0xA18618 neutral: three 6-bit levels) lit by its facing in its
  vertex colours' place: chests, seed pods, spin chests, rocks, boulders and
  floating mines (`render_list` 0x90). A pod's and a boulder's is their
  drop's or their code's; `StepActorScorchTint` reddens the others' in flame.
  A flight target's (0xA0) pulses green, its shards (0xBF, the engine's) keep
  the tint it burst with, and a flight chest's (0x90) stays neutral.
- A charging yak (type 198, `ChargingYakState`, 0x14 bytes, all zero) and a
  tough ram (type 231, `ToughRamState`, 0x24 bytes: `dropPos` 0x14, the
  point its drop falls at if it is staggered off a ledge; `hits` 0x20) run
  in level 23's overlay only. Both stand where they are placed: grazing,
  roused by a player within 0x1C00 (and 0x5DC up or down), watching and
  butting one within 0xCE4 (0xFA0 the ram) without moving. The originals'
  butt frames from 7 on carry a 3200-unit sphere raising
  `SPYRO_EV_HIT_PINNED` and both contact bits: it pins and hurts the
  player, and a pinned player holds the butt (`_BUTT_HOLD`) 3 ticks. The
  yak goes down to a flame or supercharge (a scatter drop); the ram takes
  four charges (each staggering it along the player's heading), or one stagger over a drop
  deeper than 0x800. Their bodies' capsule shapes raise `SPYRO_EV_CONTACT`
  (a charge into them bonks, each stagger a new one): the builder's spheres
  do too (a model asset's `body_event`). The tough ram
  is on the secondary list (its flame glow).
- A shooter (type 186, `ShooterState`, 0x38 bytes: home 0x00, `path` 0x0C,
  role 0x14, `range` 0x30; its PathData after it) and its shot (197) run in
  level 21's overlay only. A mode entered by `ENTER_POSE` plays the
  animation of its own number (`SHOOTER_FIRE` 1, `_KNOCKED` 3, `_WAKE` 11),
  so its 13 animations mix modes and `SHOOTER_ANIM_*`. Its shield
  (animation 7) turns every blow but a charge aside on frames 4..30, loops
  5..16 and lowers at 18; the wake hands over at frame 9: the builder's
  model keeps the originals' frame counts. A shot leaves attach point 0
  level (its z speed zeroed), aimed 0x12C under the player, and hits them
  within 0xC8 across and 0x384 up or down (`SPYRO_EV_HIT | _CONTACT`, a
  knock along its flight); it bursts into `REBOUND_DEBRIS` 458/459. Shooters are on
  the secondary list (`render_list` 0xA0, its flame glow), and their shield
  frames take a larger body (600 against 480, the asset's `[body]`). `range` (in
  1024s, a dozer's wake range) also sends it along its `path` toward the
  player once awake, so it needs one of 2 or more points.
- A lunger (type 335, `LungeState`, 0x60 bytes) runs in level 14's overlay
  only. Its state holds its home (0x08, where it stands), `hits` (0x30, the
  flames it takes before the knocking one; 1 in every original), its heading
  (0x34, -1 until set to its facing) and `flag` (0x40, a pointer: guards set
  the word it points at when hit, and every lunger clears it home again; the
  builder points them all at one word after the first one's state, as the
  originals point each group's). Each flame but the last adds 7 to
  `LungeState.anim`, its animation set (0..6, then 7..13), and plays
  animation 13 (`LUNGER_RECOIL`) itself; the originals' model has 16, of
  which 3, 5, 6, 10, 12, 14 and 15 are never played by this code. Its leap
  plays animation 2 (+ 7): airborne it loops frames 8..12, landing jumps to
  13 and it heads home at 24; the originals' frames 10..18 take collision
  slot 1, a pass-through 450 sphere and a 550 shape raising `SPYRO_EV_HIT |
  _CONTACT_FRONT | _HIT_PINNED` (0x13), which pins the player. Its body then
  holds them (0x1E frames of the same events once landed). The builder's
  slot 1 holds the blocking body sphere (450) and a 550 crush sphere round
  its centre: the hurt sphere must reach past the body, or the body shoves
  the player clear first. Not supported: the guard kinds (`guard` 1..3, which
  also set the flag and move home to where it was hit; 0 in every original).
- A follower (type 13, `FollowState`, 0x28 bytes: `parent` 0x00, `pos`
  0x04, `detached` 0x10, `active` 0x14, `trackPos` 0x18, `release` 0x1C,
  `count` 0x20, `dropToSpyro` 0x24) runs in 26 overlays (not those of levels
  10, 13, 15, 25, 33, 35, 42, 45 or 55). It has no model. The
  originals' (253) are `active` 1 and the rest zero, `pos` where they stand;
  the builder lays them out so. Its first update, with the parent still
  alive, only sets `detached`; then, once the parent goes dormant (or its
  `subMode` leaves `FOLLOWER_HELD`, which only bosses set), each follower of
  that parent counts those before it in the actor list and releases
  `FOLLOWER_RELEASE_STAGGER` (9) frames per place later, spawning its
  `dropKind` on the ground below `pos` (`DROP_AT_POINT`, probing 0x1000
  below a lifted point; else `DROP_SCATTER`) with a sequence tone pitched
  up per place. A gem it drops bounces `PICKUP_DROP_FOLLOWER_BOUNCES` (2)
  times. With `active` set and its parent already dormant at its first
  update (or the parent's `dropKind` carrying `DROP_ROLL_BIT`), it takes
  the parent's record over instead, its drop the parent's.
- A seed pod (type 329, `SeedPodState`, 0x14 bytes: `prize` 0x00, `timer`
  0x04, its rest pose 0x08..0x10, all zero in the originals) runs in 24
  overlays. Its first update tints it by its `dropKind`
  (`g_anTintByDropKind`). Struck (`ACTOR_HIT_BY_SPYRO`), it spawns its drop in
  place as an inert pickup and opens (mode 1, animation 1); open, it holds
  the prize 0x1A4 above itself plus a third of the sine table, shakes 0x40
  ticks, and gives the prize to a player within 0x1E0 across and -0xDF..+0x1E0
  of the prize's height, or to any supercharge, bursting into two pairs of
  types 67/68 and six of 69. A supercharge striking it drops the prize
  bouncing instead. After 0x56 ticks the prize is despawned and it closes.
  The originals' model has one frame per animation and a solid capsule
  (radius 512, `SPYRO_EV_CONTACT_FRONT`), so the player takes the prize by
  jumping onto it; the builder's is a 400 sphere round its empty. It is
  drawn on the secondary list (0x90), its petals in that tint.
- A spin chest (type 390, `SpinChestState`, 0x14 bytes: `lid` 0x00, `angle`
  0x04, `speed` 0x08, `timer` 0x0C, `scorchBand` 0x10, all zero in the
  originals) runs in 13 overlays. Its first update spawns its lid (type 392,
  at its position: the lid model sits on the chest) and sets its spin
  `rotZ` = `angle` >> 4 every update. A flame (one per breath: the flag the
  breath raises) adds 0x64 to `speed`, at most every 0x10 updates; it slows
  by 1 an update to 0x18; past 0xE0, or supercharged, it bursts (shards 310,
  311 and 309, its drop thrown to a near player) and launches the lid: at
  the hittable actor (`Actor.collision` < 0, as every builder model's) best
  lined up with the player's line through the lid (within 0x180 of 0x1000),
  0x1000..0x3000 away across and 0x1000 up or down, else away from the
  player at 0x50 a tick. Flying, it bursts on the world or an actor after 5
  ticks, contacting everything within 0x400 as a flame and a charge (a
  guard's shield does not turn that aside). The originals' chest is a
  capsule (radius 500), its lid without collision; the builder's chest is a
  450 sphere. Both draw it on the secondary list (0x90), its bands scorching.
- A save host (type 110, `SaveHostState`, 0x28 bytes: `armer` 0x00, a wisp
  statue's actor index; `anchor` 0x04, a checkpoint's; the rest zero in the
  originals) runs in every overlay but the flight levels' and those of levels
  63 and 64. The originals stand it 0x400 above its anchor, which a
  statue stands on, `ground_code` `ACTOR_GROUND_VALID` and `cull_radius` 0
  (hidden until it pops in). It waits for the player 0xA00 from the anchor,
  then for the statue to go dormant (freed), then for the player within
  0x2000 (and 0x800 up or down); popping in it starts at scale 0x60, 0x80
  higher, shrinking 4 and spinning 8 a frame. Hovering it bobs on a cosine
  and glides 0x10 frames to a point 0x140..0x17F from the anchor toward the
  player every 0x1E..0x3D frames. The player standing (`IDLE` or `TEETER`)
  within 0x400 of a settled anchor (`CHECKPT_SETTLED`: resting, or flashing
  0x10 frames in) and 0x200 up or down calls `BeginSaveMenuFromWorld`
  (`GS_SAVE_MENU`: save the game, replay the statue's rescue, continue; the
  cursor starts on continue for a game not loaded from a card), and it pops
  out; it shows again only once the anchor is touched again. The originals'
  model has one 10-frame animation and a capsule (radius 224) its code
  clears; the builder's model has no collision.
- A wisp statue's `partner` (`DragonStatueState.partner`, 0x20; the
  builder's `checkpoint`) is the checkpoint it stands on: its first update
  holds it (`CHECKPT_HELD`, untouchable), the rescue flashes it (its
  animation 1) and sets it `CHECKPT_ARMED`, and the player comes back
  facing its way.
- A respawner (type 323, `RespawnState`: `type` 0x00, `timer` 0x04,
  `period` 0x08, the originals' 0x12C) runs in 19 overlays and rides on the
  player. Every `period` updates it puts each dormant actor of `type` whose
  home (the first three words of its state block) is over 0x6000 across
  from the player back there, in `ACTOR_SPAWN_MODE`, its kill group's bits
  cleared; its state block is left as it was. The originals' bring back
  path patrollers (10), path walkers (36), roaming rams (466, 453),
  circling birds (213) and wandering critters (160, 193, 236, 238, 412,
  413): each state starts with its home. The builder's wanderer home is
  where it stands (the originals' too); it was z 0, which a respawn would
  put it at.
- A circling bird (type 213, `CirclingBirdState`, 0x20 bytes: its home
  0x00, the rest its own) runs in level 23's overlay only; its mode is its
  animation. Perched, with the player within 0x800 across, it takes off
  (`g_nActorAnimDone` ends each of take-off and landing), circles a point
  0x400..0x5FF out from the player at their centre's height for 0x78
  updates, steering at 0x60, then flies home and lands within 0x200 of it
  (where it is), resting 0x78. Any hit knocks it (animation 4, then it
  despawns) and drops its drop (the originals' a butterfly, 16). The
  originals' model has animations of 41, 13, 6, 30 and 10 frames and a 400
  sphere that only reports touches (`SHAPE_PASS_THROUGH`), raising nothing:
  a model.toml's `solid = false` builds that.
- A bolt guard (type 35, `BoltGuardState`, 0x48 bytes: cue `mode` 0x00,
  `timer` 0x04, `path` 0x1C, `range` 0x20 in 1024s, `countdown` 0x24, `link`
  0x28, a `TriggerBox` 0x30; its `PathData` after) runs in level 41's
  overlay only. Watching (cue 0) it turns to the player and, within 0xFA0
  across and 0x320 up or down, winds up (animation 5) and fires (2): two
  bolts (type 494, scale 0x48, from attach points 0 and 1) every 8 updates
  for 0x28, then reloads 0xB4 (scale 0x48: drawn at 0x20 / 0x48 of the
  bolt model's size). A bolt flies its facing at 0x15E for 0x1E
  updates and raises `SPYRO_EV_HIT_TINT | _CHARGE_HIT` within 0xFA. Cue 1
  runs its path (`PivotActorAlongPath`, animation 4) once the player is in
  its box or `range` (and 0xBB8 up or down), cueing its activation group,
  until its end or the player within 0xC00. Cue 2 (the player
  within `range`) turns to its `link`, a roaming ram (20, 0x3C updates),
  and fires steered bolts at it (21, 0x19 updates), then at that ram's
  `partner`, until one is gone or -1 or the player comes within 0x1400:
  indigo links the rams with its name as their `shot_by`. A charge or
  supercharge shatters it (ten type 93 shards, animation 6) and tumbles it
  until it lands and bursts. The originals' model has animations of 90, 10,
  6, 6, 10, 11 and 6 frames and two capsules (420 pass-through, 320 solid);
  the builder's body is a 450 sphere.
- A spinner (type 349, `SpinnerState`, 0x14 bytes, all zero in the
  originals) runs in level 14's overlay only, on the rearing critter's
  (113) code: the `REAR_*` modes and animations (11), rearing within
  0x2000, shoving within 0xBB8 (and 0x4B0 up or down; its code also pushes
  the player away while it shoves), gloating 0x8C after a knockback
  (looping frames 0xF..0x1C), dropping back beyond 0x2400. Any hit spins it
  for 0xA frames and slides it away from 0x190 (0x1F4 charged) until its
  animation 7 ends and it bursts. The originals' shove frames 12..15 take
  collision slot 1: a 640 vertex sphere raising `SPYRO_EV_KNOCKBACK |
  _CONTACT_FRONT | _CONTACT` (0x106); the builder's `[hurt]` is a
  `knockback` sphere of 640 round its horn.
- A sentry (type 121, `SentryState`, 0x34 bytes: home 0x00, `alert` 0x30, a
  pointer to a word every sentry of its group shares) runs in level 11's
  overlay only; its mode is its animation (0..4; walking home, mode 0x64,
  plays 1). Watching, with the alert word clear and the player within
  0x2800 (and 0x5DC up or down), it sets the word and circles in on their
  flank at 0x64, lunging within 0xED8 lined up (within 0x14); the lunge
  itself raises `SPYRO_EV_KNOCKBACK_2` on a player within 0x5DC (and 0x384)
  who is not charging, and swings the camera behind it a while. It gives up
  (clearing the word) when the player faces away (0x31) or it strays 0x2800
  from home. Any hit knocks it (flame from 0xFA, else 0x1C2) and it bursts
  once animation 2 ends. The builder points every sentry at one word after
  the first one's state (`Kind.shared`). The originals' model has
  animations of 48, 10, 25, 10 and 30 frames and a 600 body.
- A patrol ward (type 23, `WardState`, 0x48 bytes: home 0x00, role `mode`
  0x34, `path` 0x38, `pathDist` 0x3C, `link` 0x40; its `PathData` after)
  runs in level 13's overlay only. Its role: a sentry (0) walks at a player
  within 0x2000 (and 0x320 up or down) and goes home after they look away
  0x28 frames or past 0x2800; a patrol (1) walks to each path point in turn
  (mode 98, at 0x64), turning about there (2); a ring (2) circles path point
  0 at `pathDist` while its `link` is live and it stays within 0x400 of
  home, then patrols. Any of them starts its shove (animation 8) at a
  player within 0x800 and 0x40 of ahead, and its code knocks them back
  (`SPYRO_EV_KNOCKBACK_2`) within 0x600 and 0x20 of ahead, so a charge
  from ahead loses to it. A charge knocks it (4) and it lies dazed (5,
  0x40..0x7F frames, then animation 6 from frame 0x31 round to 0x2C);
  dazed, a flame burns it (9) and the player 0x2800 away bursts it; a flame
  burns it at once. The builder's ring radius is the distance from path
  point 0 to point 1. The originals' model has animations of 60, 10, 28,
  23, 30, 1, 69, 13, 10 and 23 frames and a 700 body. Not tried in a
  scenario: the ring role and the burn.
- A quiet roaming ram (type 453) runs in level 43's overlay only, on the
  roaming ram's `RoamingRamState` without its trap: knocked it plays
  animation 2 (`RAM_QUIET_KNOCKED`), and a blast (`ACTOR_HIT_BLAST`) knocks
  it from its `target` without a drop. Its path kind (`RAMKIND_PATH`) is not
  built, as the roaming ram's.
- A path charger (type 166, `PatrolState`, 0x14 bytes: `path` 0x00, its
  last turn 0x04, `afterCharge`, `near`, `timer`; its `PathData` after,
  `dir` +1) runs in level 12's overlay only; its mode is its animation
  (0..2, 6, 7; the butt plays animation 4 within mode 2). It walks its path
  at 0x50, reversing at the ends, where it taunts (6) a player within
  0x2000 and 0x40 of ahead at its first turn and one time in three after;
  it charges at 0x78 a player whose bearing is within 0x20 of the next
  point's, within the point's distance + 0x1400 and 0x1800 (0x2000 and
  0x2400 after a taunt) and not 0x1F4 above it; within 0x5DC it butts, its
  frame 4 forcing the player into `SPYRO_ST_FALL` at 0x96 along the path
  and 0x78 up (no harm). Only a flame or supercharge with the player 0x47
  or more off its heading knocks it (1, then it bursts). The originals'
  model has animations of 18, 35, 10, 13, 36, 43, 43, 33 and 18 frames and
  an 800 capsule; the builder's is a 560 sphere.
- A path snowball thrower (types 211 and 212, `SnowballThrowerState`, 0x30
  bytes: `path` 0x00, `dist` 0x04, `heading`, `timer`, `wake` 0x10 in 1024s,
  `advanceSpeed` 0x14, `retreatSpeed` 0x18, knock words, blocked headings
  0x24/0x28 (0xFF: none), `throwT` 0x2C; its `PathData` after: one point,
  dir +1) runs in level 23's overlay only. Its first update takes its ring
  radius (`dist`) from where it stands to path point 0. Woken (within
  `wake` << 10, else 0x3800; it wakes its activation group) it steers round
  the point toward the player and, with a clear line from its hand to them
  for 0x1E updates, throws (mode 2): a snowball (209) from attach point 0 on
  frame 0x17 (212: 0x13) at 0xC8 for 0x8C updates, raising `SPYRO_EV_HIT`
  within 0x80. Then it circles away (4), turns its back 0x5A (6) and waits
  again; blocked, it aims 0x78 (5) and throws again. Any hit knocks it (3)
  and it bursts. The originals' speeds are 0x50 (211) and 0xB4 (212), and
  their models' animations 28, 10, 45, 30 and 28, 20, 61, 30 frames; the
  builder's 212 plays `WalkSlow` and `ThrowQuick`.
- A bell (types 206, 239, 242) runs in the overlays of levels 21 and 22 and
  reads no state: its `subMode` is its ring cooldown. A hit that is only a
  flame, off cooldown, sets 0x50 and plays animation 2 (swing), then spawns
  a ripple (493, its `rotZ` the camera's; it despawns once its animation
  ends) and holds 3 (ring) until the cooldown reaches 2, then 4 (settle) and
  0; any other hit at rest plays 1 (wobble). The originals' three models
  differ in size (capsules of 250, 200 and 500 raised 950, 1800 and 300);
  the builder's types share one, a 520 sphere. Scenario checks take
  `seen_anims` ([actor, animation] pairs, `Actor.anim` at some probe).
- Small props, reading no state words but their own: a bell post (475,
  level 40; its mode is its animation: a charge rings it (1), a flame
  scorches it (2, into 3, held), any hit then rings it (4)); animated
  scenery (336, 342, level 10: animation 0 at its descriptor's rate +/-4
  each loop; flamed, 1 then 2 held; the originals' 600 sphere is
  pass-through); the ground-tilted prop (222..224, level 11, named
  `CAMERA_FACING_PROP`: on its first update it snaps to the ground and
  takes its pitch and yaw from the hit normal, then sets its state word);
  the timed emitter (11, levels 10, 30, 31: no model, a `EMIT_DRIFTING_MOTE`
  every 0..0xE updates). The originals' bell post draws on render list 0x12
  and the ground-tilted prop on 0x0C; the builder's on 0x20.
- A lantern (type 122, `LanternState`, 0x1C bytes: `held` 0x00, `timer`,
  its glow node, the glow's anchor, `chunkAnim` 0x18) runs in level 51's
  overlay only; its mode is its animation. Unless `held` (the builder's
  `steady`) it toggles every 0x78 updates, going out (1) or lighting (2);
  lit, its engine glow (a world sparkle centred between attach points 0
  and 1) grows to 0x800, and its `chunkAnim` world animation (0..3 in the
  originals) resumes as it passes 0x300 until its step is 0xB (so indigo
  halts it at its far end there), again as it settles lit, as it starts to
  go out, and as the glow falls to 0x400; the builder's `drives` (else -1,
  none). A hit
  spawns a lantern flame (124, animation 0) and holds it lit (3, then 4)
  0x1C2 updates, when a closing flame (124, animation 1) puts it back to 0.
  A grabber (`LANTERN_F_HELD`) is not built.
- A one-shot prop (type 487) runs in level 42's overlay only; its mode is
  its animation. Any hit before mode 3 plays 3 to frame 0x13, then holds 4;
  mode 1 (to frame 0xE, then 2 held) is set by its partner's update
  (a lookout bog gunner). The
  originals' hit frames take collision slot 1, which their model leaves
  empty: once fallen it no longer blocks; the builder's stays solid.
- A cannon (type 402, `CannonState`, 0x1C bytes: `link` 0x00, `vel`,
  `timer` 0x10, `path` 0x14, `init` 0x18; its `PathData` after) runs in the
  overlays of levels 22, 41, 51 and 64. It is the shot, not the barrel (the
  originals' barrels are world geometry; their model is a ball with a 160
  vertex sphere). `init` 1 aims it along its path's first leg once. A
  flame lights it (`subMode` 1): it smokes 0x14C along its barrel until
  0x5A, sparks and recoils until 0xB4, then flies (2) from path point 1 on,
  4 updates a leg in a curve, and at the end raises `ACTOR_HIT_SUPER` on its
  `link` (when above index 0) and despawns. Unlit, it despawns once its
  link is dormant. Its barrel must not block the flame: the builder's
  scenario draws it only (`-nocol`).
- A catapult (type 218, `CatapultState`, 0x14 bytes: `angle` 0x00, `vel`,
  `link` 0x08, `flung` 0x0C, `timer`) runs in level 22's overlay only. Its
  one animation is its swing: it shows frame `angle` >> 5 (0..9). A flame
  sets `vel` to ((0x1770 - distance) >> 6) * ((0x28 - facing offset) *
  0x46) >> 12 (at most 0x50) while it is at rest; `angle` takes `vel`
  (0..0x120) and `vel` falls 4 an update. Until it swings it hides its
  `link` (a gem: the originals' 1, 2 or 5) inert; swinging, it moves the
  gem into itself and throws it, bouncing, at 0xB4 up toward the gem's
  placed position. The builder's `gem` names a scene gem: scene gems are
  actors other actors may name.
- A whirlwind's owner (`WhirlwindState.idx` with `WHIRL_F_GATED`; the
  builder's `owner`) keeps it off, no plume and no lift, while the owner
  is a key still waiting (`KEY_WAITING`; once taken, until the player is
  within 0x1C00), a wisp statue not yet freed or a gem worth 1 (type 83
  only) not yet collected; any other type keeps it off for good. A
  formation's lead escort gates it the same way (no check knows its type).
  With `WHIRL_F_IDLE` (2; the builder's `idle`) it is off until the player
  is within 0x1000 across and 0x400 up or down, starts 0xB4 updates later
  (`WHIRL_F_WOKEN`) and idles again 0x78 updates after its last lift. A
  flag parameter (`Param.flag`) sets its bit in the state word, keeping
  the rest (the gate's).
- A two-path runner (type 226, `RunnerState`, 0x34 bytes: `pathA` 0x00,
  `pathB` 0x04, knock words, `timer` 0x18, its arm 0x1C, `which` 0x24,
  `range` 0x28 in 1024s, `node` 0x2C; its two `PathData` after, dir -1)
  runs in level 22's overlay only. Armed 1 it guards (mode 4): turns to the
  player and swipes (8) at one within 0x44C (0x2BC up or down) every 0x78;
  the originals' swipe frames 4..7 take a 1024 capsule raising
  `SPYRO_EV_HIT`. Armed 2 it also runs (0x14, animation 7) the route whose
  point `node` the player comes within `range` of, until that point or the
  player catches it within 0x5DC, then guards. A charge or supercharge
  knocks it (5) and it bursts. The builder arms one with two routes (its
  `node` the shorter's last point) or none (a guard).
- A sorcerer (type 326, `SorcererState`, 0x34 bytes: `timer`, `count`,
  `target` 0x08, `path` 0x0C, role 0x10, `range` 0x18 in world units,
  `angry` 0x1C, step 0x20, `rest` 0x30; its `PathData` after) runs in level
  31's overlay only. A sentry (role 0) turns to the
  player and conjures (mode 3) once they are within `range` of path point
  0 or 0x1000 of itself, waking its activation group; casting (4) it spawns
  three homing wisps (295, from frame 6, 4 updates apart; within 0xA00 they
  start on the player) that steer at the player and raise
  `SPYRO_EV_KNOCKBACK_2 | _CHARGE_HIT`, bursting into debris (318). A flame
  or supercharge knocks it (6) and it bursts. A caster (1; `captive`) walks its
  path round (0x6E), and arriving at point 8 casts three wisps at its
  `target`, a villager; that villager sends it to rest (step 2, 8 updates,
  then animation 7) as it heads for point 7. A flame, or a player on the
  ground within 0x2800, makes it let go (7): the villager's role becomes 0,
  its `friend` (whose first state word it sets to -1: a floor marker) moves
  above it, and the sorcerer is a sentry. Inputs in a scenario's first ~30 VSyncs are not
  read.
- A bolt caster (type 301, `BoltCasterState`, 0x10 bytes: `target` 0x00,
  `flags`, `timer`, `count`) runs in level 32's overlay only; its mode is
  its animation (0..5). With the player within 0x1000 (0xC00 up or down)
  it notices them once (1), then aims (2) and casts (3) three homing wisps
  (295, from frame 4) at them while they stay within 0x1800; away, every
  0x20..0x3F updates it casts at its `target` (the originals' a runner
  spawner or chunk operator; the wisps steer at it). A nudge flinches it
  (5); a flame or supercharge knocks it (4) and it bursts. The builder's
  draws with the sorcerer's model.
- A hammer guard (type 115, `ACTOR_TYPE_GUARD_PAIR`, `GuardPairState`: knock
  words, `gloatCount` 0x08, `timer` 0x0C, `partner` 0x10, -1 in every
  original) runs in level 12's overlay only. Idle it turns to the player;
  within 0x2000 (and 0x5DC up or down) it rouses (2) and watches (3), swings
  (4) at one within 0xBB8 and gloats (7) after pinning them, and lowers
  (5) once they are 0x2400 away. The originals' swing frames 7..28 take a
  3000 offset sphere raising `SPYRO_EV_HIT_PINNED | _CONTACT_FRONT |
  _CONTACT` (0x16); the builder's `[hurt]` is a `pinned` sphere of 1100
  round its hammer head on frames 9..20. Only a flame or supercharge
  knocks it (6). A partner (another one facing it) would be cued to
  animation 0xD: not built, as none of the originals has one.
- A brawler (type 184, `BrawlerState`, 0x18 bytes: a bolt path 0x00 its
  unreached send mode hands on, `heading`, `speed`, `timer` 0x14) runs in
  level 21's overlay only; its mode is its animation. Within 0x2000 (0x3E8
  up or down) it raises its fists (2) and guards (3), punching (4) one
  within 0x9C4 (0x320) every 0x8C; the originals' punch frames 5..7 take a
  3072 offset sphere raising 0x16 (pinned); the builder's `[hurt]` is an
  1800 sphere round its fist. Beyond 0x2400 it lowers them (5). A flame or
  supercharge knocks it (6): on its first knocked update it spawns a
  swooper (230) 0x5DC up, already knocked (`SWOOP_KNOCKED`, flying off at
  0x12C along the player's heading) with 7 pairs of feathers (288, 289).
- A lurker (type 403, `LurkerState`, 0x3C bytes: post 0x00, `path` 0x04,
  knock words, `roamTimer` 0x18, `hopSpeed`, `tether` 0x20, `coolDown`
  0x24; its `PathData` after, dir -1) runs in level 42's overlay only.
  Watching (0) with a player within 0xC80 (0x5DC up or down), inside the
  camera's 0x28 and its own 0x14 of ahead and off cooldown, it lashes
  (0x14, animation 3): its tether (31) leaves between attach points 0 and
  1, scaled 0x1C000 / the distance to the player (clamped 0x578..0xC80; an
  actor's scale is inverse, 0x20 its size, so the tongue, modelled 3.5 m
  along +X, reaches them), and from frame 4 it raises `SPYRO_EV_HIT |
  _CHARGE_HIT`; it rests 0xB4. Roaming (post 0) it hops (10, 11) to the
  path point nearest a player 0xFA1..0x2000 away when that gains 0x5DD,
  or to a random one every 0x28..0x5A while they are farther; holding (1;
  the builder's without a path) it only turns (15). Any hit knocks it (2)
  and it bursts after 0x50, or sinks if it lands in water.
- A bolt sentry (type 467, `BoltSentryState`, 0x3C bytes: cue 0x00, `path`
  0x04, `range` 0x08 in 1024s, `timer` 0x0C, `bolt` 0x14, `guards` 0x28,
  `kids` 0x2C, `fx` 0x38) runs in level 41's overlay only; its mode is its
  animation (0..10). With `guards` set it spawns three attach beads (343)
  streaming from its attach point 1 to 0 (scaled by their phase); unset,
  it summons them (10) once the player is within `range`. Within 0x1C00
  (0x44C up or down) it rouses (2) and watches (3); throwing (4) at one
  within 0xFA0 it holds a glow (32) from frame 2 and a bolt (494, held at
  attach point 0, aimed at the player) on frames 0xF..0x11, and raising
  the bolt itself raises `SPYRO_EV_HIT_TINT | _CHARGE_HIT`: the zap lands
  at once. It lets go at 0x1C, gloats (7) after a hit and lowers (5)
  beyond 0x2000. Only a flame or supercharge within 0xE10 knocks it (6).
  Its cues (leap down its path to point 1, patrol it) are not built.
- A grabber (type 476, `GrabberState`, 0x3C bytes: `home` 0x08, `grabChance`
  0x14, `timer` 0x18, knock words, `held` 0x2C, a pointer to the word its
  group shares, `hasSpyro`, `grabCoolDown`) runs in level 42's overlay
  only. Lurking (mode 0, animation 0 looping frames 0..0xF) it rolls a
  grab chance once the player is within 0x2400 (0x50..0x8F, less 1 per 64
  units away) and, with the shared `held` word clear, in the camera's view
  and level, sets it and rushes (1) at 0x15E, supercharging any gunner it
  passes; within 0x44C it seizes (10): from frame 0xD it holds the player
  (hidden, input frozen), carries them (11), then throws them (12, freed on
  frame 0x29; 14 and 0x10 after the level's first throw) with
  `SPYRO_EV_KNOCKBACK_2`, or with no companion left kills them (13). It
  retreats home (2). A flame or supercharge leaves a husk (a copy in mode
  99) and tumbles it away (4) to burst. The builder points every grabber at
  one word after the first one's state, and its home is where it stands.
- A burst gunner (type 145, `BurstGunnerState`, 0x74 bytes: `flags` 0x00,
  knock words, `shotTimer` 0x10, `shotGap`, `shotReload` 0x18, `path` 0x1C,
  `countdown` 0x24, three `TriggerBox`es 0x28.., `initialised` 0x70) runs
  in level 62's overlay only. Watching (0) it turns to the player and,
  with them within 0x1388, it within the camera's 0x28 of its view and
  their centre over 0xC8 above its feet (so on flat ground too), fires
  (3): from frame 0x10 for 0xA frames, a shot (156) every 4 from attach
  point 0 at 0x12C, spread +/-0x18, which knocks the player back
  (`SPYRO_EV_KNOCKBACK_2 | _CHARGE_HIT`) within reach; it reloads
  `shotReload` (the originals' 0x50). Armed (`GUNNER_F_ARMED`, most
  originals), the player entering one of its boxes sends it walking its
  path: not built. Any hit knocks it (4); landing in water it sinks.
- A sweep gunner (type 147, `SweepGunnerState`, 0x80 bytes: `flags`, `path`
  0x04, knock words, `yawToSpyro` 0x18, yaw limits 0x1C/0x20 (0xFF none),
  `sweepRate` 0x28 (the originals' 0x14 or -0x14), `sweepYaw` 0x2C (<< 4),
  `timer`, three boxes, `initialised` 0x7C) runs in level 62's overlay
  only. With the player within 0x3400 (0x5DC up or down) it sweeps (3): its
  aim follows the player at `sweepRate`, reversing (animation 5) once 0x1A
  past them, and every other frame it fires a shot (156) from 0x177 ahead,
  0x258 up, at 0x190 dropping 0x29, until they are 0x4000 away. Only a
  flame or supercharge knocks it (4). The builder's draws with the burst
  gunner's model.
- A lob gunner (type 148, `LobGunnerState`, 0x78 bytes: `flags`, knock
  words, `box0` 0x10, `targetPath` 0x28 (a count, an index and 0x10-byte
  points), `path` 0x2C, `timer` 0x30, `throwTimer` 0x34, `heldLob` 0x38,
  `aimRange` 0x40, two boxes, `initialised` 0x74) runs in level 62's
  overlay only. Watching (0) it swipes (3) at a player within 0x9C4 (0x258
  up or down; the originals' frames 9..12 take a 2600 capsule raising
  `SPYRO_EV_HIT | _CONTACT`) every 0x64, and beyond that lobs (5) every
  0x3C: the bomb (176) rides attach point 0 from frame 5 and leaves at 0xA
  at 0x104, falling 6, at the player (0x17C below their centre) or, beyond
  `aimRange`, at its target path's next point; it bursts where it lands or
  after 0x8C, knocking a player within 0x8CA back, throwing debris (458,
  459). The builder's `aimRange` defaults to never (the originals' 0,
  0xE10 or 0x1770). Armed (`flags` 1; `trigger`) it lobs nothing until
  the player is in `box0`, then walks (2, 0x96) its `path` (the builder's
  second route) and turns to them (10). The three gunners' other two boxes
  (`restart`) are read once, on their first update: the player in either
  sets an armed one walking, so a restart past them finds them in place. A
  sweep gunner's yaw limits (0x1C, 0x20) are 0xFF, none, in every original:
  the builder's too. Only a flame or supercharge knocks it (4).
- A hooded guard (type 370, `ShempGuardState`, 0x70 bytes: post 0x00,
  `cueTimer`, knock words, `range` 0x18 in 1024s, `rampSpeed` 0x1C,
  `pathHeading`, `stateTimer` 0x24, `watch` 0x28 and `guard` 0x2C (actor
  indices, -1 none), `done`, `target` 0x34, `chaseDelay`, `path` 0x3C, two
  boxes) runs in level 24's overlay only. A patroller (post 0) drawn, with
  the player within `range` (0x800 up or down), rouses (2) and its group,
  chases (1) ramping 0x14 to 0xC8 and rushes (4) once within 0xC00 and
  lined up, butting a player within 0x4B0 who is not charging
  (`SPYRO_EV_KNOCKBACK_2`); then it brakes (5, 6) toward its path's
  nearest point (the builder's `path`), recovers (7) and guards (8),
  swiping (animation 5) at a player within 0x578. Off a ledge (0x1F4) it
  falls (10), dropping on its path. A charge, or a flame from outside 0x55
  of its facing while it is not chasing, knocks it (3; on landing its
  animation jumps to frame 0xD). Its lookout (`guard`, a horn lookout
  372), peer cue and held post (`target` node 3) are not built; nor is a
  scenario of its knock.
- A horn lookout (type 372, `LookoutState`, 0x30 bytes: knock words,
  `timer` 0x08, `count`, `homeHeading`, `init`, `link` 0x18, camera words,
  `range` 0x28 in 1024s, `wait` 0x2C) runs in level 24's overlay only.
  Watching (0) it turns to a player within 0x2000 (else its home heading,
  idling); with them within `range` (0x5DC up or down) while its `link`
  (a hooded guard; the builder's `rouses`) is idle, it rouses it (10):
  turns to it and calls (animation 8), and on frame 5 sets the guard
  chasing. It swipes (6) a player within 0x9C4 below it away (pushed
  0x82, 0x32 up, on frame 3) and pans the camera round to itself. Only a
  flame or supercharge knocks it (7). Its hand-on to a guard's peer
  (`watch`) is not built.
- A guard lookout (type 229) runs the horn lookout's code in level 22's
  overlay; its `link`, when set, is a two-path runner it sends walking back
  (`TPRUNNER_WALK_BACK`) once roused, but only an idle one (armed 0), which
  the builder never places: five of the seven originals have none, and the
  builder's has none (-1).
- A flying train (the overlays of levels 15 and 55): an engine (type 407)
  and its cars (type 408) each hold a `SmokerState` (0x18 bytes, then its
  `PathData`: `path` 0x00, `legStep` 0x04, `legVec` 0x08, `timer` 0x14)
  and fly with `TweenActorAlongPath` (`TWEEN_FLY`, 0x10 updates a leg,
  wrapping round), the engine puffing smoke from its attach point 3 every
  4th update; neither looks for its nearest point. `legStep` 0x10 snaps
  each onto its path's `cur` on its first update; the originals give each
  a copy of one path with `cur` at the point it stands on, and the builder
  starts it at 0, so each names the path from its own point. Only
  `ACTOR_HIT_SUPER` blasts one: after `timer` (0x14 an engine, 0xF a car)
  it throws three each of types 481/482 and a burning piece (type 362,
  `TumbleState` seeded from its `legVec`, bouncing off the world and
  falling 0x31..0x40 ticks), and despawns. A car target (type 78,
  `RiderState`: `reward` 0x00, `tally` 0x04, `host` 0x08, an actor index,
  `timer` 0x0C) rides its host's attach point 0 at its rotation each
  update; `ACTOR_HIT_FLAME` bursts it on its next update (`_SUPER` after
  0xA): its time bonus, its tally, `ACTOR_HIT_SUPER` dispatched to all
  within 0x1000 (its car, its neighbours and their targets, which chain),
  three each of types 359..361, eight yellow sparks and voice 0. Its tally
  icon is type 490.
- A floor marker (type 328, the overlays of levels 30..32 and 34; no
  original has a model) holds the floor triangle it sits on, -1 at first:
  each update until it has one, it probes `FindGroundHeightBelow` from 0x200
  above itself, within 0x400; found, it takes the triangle
  (`g_nCollisionHitTriIndex`) and sits at its centroid from then on.
- A squire (type 395, `ACTOR_TYPE_LINKED_FOLLOWER`, level 13's overlay,
  `Follower`, 0x24 bytes: `path` 0x00, `hold` / `vz` 0x04 / 0x06, a short
  1 at 0x08 as the originals', spins 0x0A / 0x0B, `pathDist` 0x0C, `link`
  0x10, its home 0x14, `timer` 0x20, then its `PathData`) idles facing a
  player within 0x2000 and, once `timer` runs out with one within 0x800,
  taunts (8; `timer` 0x96). With its ward (`link`, a patrol ward; the
  originals' ring ward names it back) below `WARD_DAZED` and within 0x1000
  it turns to the ward's heading (5), then runs (1, `vz` 0xA0 as its speed)
  with `SteerActorAroundPoint` round its path's first point at `pathDist`,
  as a ring ward does; it stops (0) once `hold` (0x3C) has run out within
  0xDD of home, or the ward is knocked. `ACTOR_HIT_BY_SPYRO` knocks it (3,
  then 4): `vz` 0xC8 less 0xF an update, spinning, its drop; below -0xB3
  it bursts. The ring ward leaves its ring (`WARD_ROLE_PATROL`, `cur` 1)
  once its `link` is dormant (mode bit 0x80: gone) and it is within 0x400
  of home.
- A patch rider (type 391, level 10's overlay; neither original has a
  model) holds `PatchRideState`: the world triangle it rides (-1 at
  first) and its offset from the triangle's centroid. Until it has one,
  each update casts `CastRayWorldAndActors` from 0x800 ahead of it (its
  yaw's cosine and sine >> 1, level) back to itself; the triangle hit
  (one-sided: facing the ray's start) is taken with the offset. From then
  on it sits at the triangle's centroid plus the offset (riding it as a
  moving chunk carries it) and, every 4th frame, emits a slowing spark
  ahead.
- A loot critter (type 179, the vault's overlay, level 64; `CritterState`,
  0x28 bytes, then its `PathData`: `path` 0x00, `attach` 0x04, `hasHome`
  0x08, its run `mode` 0x0C, the knock's `zSpeed` / heading / speed 0x10..
  0x18, `stuck` 0x1C, voice timers 0x20 / 0x24) watches the player (0) and
  flees (1) one within 0x1800. With `hasHome` it steers round its path's
  first point 0x1800 out to keep it between them (within 0x3000; running
  straight off within 0x1000 of it), breaks out the other way after 0x1E
  stuck updates, and settles back to watching; without, it picks the way
  along its path away from them and dashes (`PivotActorAlongPath`, 0xF0),
  walking (0xC8) once 0x2800 clear, then wanders on and watches at an end.
  Its `attach` (not 0) is an actor it holds at its attach point 0 (the
  originals': the vault's exit vortex, type 181). `ACTOR_HIT_BY_SPYRO`
  knocks it (2): 0x96 (a charge 0xE1) away, 0x80 up, drag 0xC, gravity
  0x10, its anim played out, then it bursts; with `dropKind` 0xFF it drops
  companion food instead (the originals' 34: nothing).
- A flock leader (type 339, level 10's overlay; `FlockState`: knock
  heading and speed 0x00 / 0x04, `path` 0x08, 3 at 0x0C as the originals',
  `chainA` 0x10 and `chainB` 0x14, gem holder indices or -1, then 16 drop
  points from 0x18) watches a player within 0x2800 and rouses (1) one
  within 0x1400 and 0x400 up or down, then runs (2 and 3 alternating,
  0x60) its looped path, at each point (within 0x400) turning to the
  neighbour leading away from them, idling (0) once they are 0x1400 off
  (or 0x800 up or down). The originals' state is 0x3C bytes, its
  `PathData` laid over the drop points, which the last hit writes; the
  builder keeps 0xD8, the points clear of the path. `ACTOR_HIT_BY_SPYRO`
  below `FLOCK_BOLT`: skipping gone holders, the next holder in `chainA`
  drops its `dropKind` scattering from the leader (`DROP_SCATTER`) and goes,
  and the leader bolts (4, 0xD2, ignoring hits until its animation ends);
  with `chainA` spent, every live holder in `chainB` and then the leader
  drop at points 1 m round it (`DROP_AT_POINT`, 0x555 apart) and it is
  knocked (5, 0x118, drag 0xC) and bursts. A gem holder (type 351, no
  update arm: here only drawn as nothing; the originals' `GemHolderState`
  is `next`, then its own position) is placed for its `drop_kind`.
- A lunger's `guard` (`LungeState.guard`, 0x04; 0 in every original):
  1..3 make a flame that does not knock it set the scene's shared word
  (cleared once it is home and turned) and take where it stands, and its
  facing, as its home and heading; 4 or more (or negative) leave such a
  flame unanswered.
- A charging guard's `filter` (0x4C), `lurk` (0x58) and `speedOverride`
  (0x5C): charging, with `filter` set it raises `ACTOR_HIT_SUPER` on each
  active lurker and actor of type `filter` within 0xBB8 on each axis,
  0x7D0 and 0x19 of its heading; with `lurk` set and the player within
  0x2000 at its first update it drops its `dropKind` (scattering, unless
  0xFF) and is gone; a nonzero `speedOverride` replaces its charge's 0x15E.
- An armed burst or sweep gunner (`GUNNER_F_ARMED` in its flags, 0x00;
  its path at 0x1C or 0x04, its first trigger box at 0x28 or 0x34) waits
  until the player stands in that box (`IsPointInRotatedBox`), then walks
  its path (`PivotActorAlongPath`) until the player comes within its watch
  range or it reaches the end and turns. The second and third boxes, which
  only a restart inside them reads, the builder leaves empty. A bolt
  guard's box (0x30) cues its run as its `range` does; a `trigger` fills
  it and sets the run cue.
- A guard lookout's `link` (0x18) rouses an idle two-path runner
  (`TPARM_NONE`, still `TPRUNNER_IDLE`): once, with the player within
  `range` << 10, above it and within 0x5DC up or down, it turns to the
  runner (`GLOOK_ROUSE`, 10) and, on its call's frame 5, sets it walking
  back (`TPRUNNER_WALK_BACK`, 10, 0x6E) to its first path's current point,
  where it guards. The builder's idle runner names a one-route `path`.
- A bolt sentry's cue (`BoltSentryState.mode`, 0x00) holds it in
  `BSENTRY_CUE` (8): cue 1 waits for the player within `range` << 10 and
  0x3E8 up or down, then leaps (9) to its path's second point (path at
  0x04) in 12 steps; cue 2 waits for them within 0x3000 and 0x40 of its
  heading, then patrols (1, `PivotActorAlongPath` at 0x6E) to its path's
  end, throwing at a player ahead. Either clears once it fires.
- A post guard (type 165, level 12's overlay; `PostState`, 0x2C bytes,
  then its `PathData`: `path` 0x00, its post role `mode` 0x04, timer,
  knock heading and speeds, `flameProof` 0x18, spins, hop `sub` 0x20,
  ambush `phase` 0x24, `partner` 0x28) idles by its role: 0 waits for the
  player within 0x1C00 of either of its path's two points and not nearer
  it than that point (or 0x15 off its line), then runs (3, 0x8C) to the
  post, stopping within 0x100 or with them within 0xC00; 1 runs its path
  (0x5A) and, with them within 0x1400, sets its group alerted (20: turns,
  then shouts, 21); 2 waits for them within 0x1800; 3 waits for them within
  0x2000, below it and on the ground, staggers its partner (0..0xF), then
  both shout and run their paths (0x96) to the end and turn to them. Then
  it hops (1): resting 0x8C..0xC8 updates (flame-proof), readying, and
  lunging (its anim 6) at a player within 0x578 and 0x3E8 up or down
  (0xB4 apart), until they are 0x2000 off. `ACTOR_HIT_BY_SPYRO` (a flame
  alone not while flame-proof) knocks it spinning (2; 0x118 / 0x8C, a
  charge 0x15E / 0xAA) for 0x28 (0x3C) updates, then it bursts.
- A gem tosser (type 205, `ACTOR_TYPE_OVERHEAD_THROWER`, the overlays of
  levels 23 and 24; its one state word the gem it holds, -1 none) keeps
  that gem 0x800 above itself each update (`COLLECT_INERT`, spinning 8 a
  frame) until it goes. `ACTOR_HIT_CHARGE` or `_SUPER` plays its hit (1)
  and tosses the gem toward the player (`COLLECT_BOUNCE`, 0x1C a frame
  across, 0x32 up), letting it go. The originals' sphere is 128; the
  builder's is pass-through (`solid = false`).
- A bobbing platform (type 296, `ACTOR_TYPE_PARTNER_PLATFORM`, level 52's
  overlay; `PartnerPlatformState`: its rider 0x00, `phase` 0x04, where it
  stands 0x08..0x10, `big` 0x14) turns to the player and sits at its base
  height plus the cosine of `phase` (counting down from 0xFF a frame,
  wrapping), scaled to 0..0x1000 with `big`, else 0..0x100; from phase
  0xDD it cues its rider (`subMode` 1). A flame or supercharge breaks it
  (1) and it is gone, as it is once its rider is. Its rider (type 298,
  `PartnerBouncerState`: its platform, then the knock's speeds and
  heading) sits on the platform's attach point 0 at its rotation; cued,
  with the player within 0xC00 across and below it by less, it bounces (1;
  the originals' frames 7..14 a 768 hit sphere). A supercharge passes the
  hit to the platform and throws it (2, 0x1C2 plus a share of the
  player's speed, 0x50 up); a platform no longer bobbing drops it; falling
  (3) it bursts on landing. The platform is a solid sphere (700, the
  originals' too), and a charge meets it before the builder's rider (a 400
  sphere; the originals' a capsule 800 wide hanging 1000 to 3000 below him):
  it breaks and he drops. Struck himself he is thrown only if he sits 1200
  or more from its centre (his move tests a 500 sphere, which the platform
  blocks); nearer, he bursts where he is.
- A bog gunner (type 28, `ACTOR_TYPE_GUNNER`, level 42's overlay;
  `GunnerState`: path 0x00, `partner` 0x04, knock speeds and heading,
  timer 0x14, role `mode` 0x18, `hit` 0x1C, `range` 0x20, in 1024s below
  0x20) guards (4) turned to the player; within `range` (not charging) it
  advances (7, 0xA0) for 0x78 frames or to within 0x3E8, then fires (8;
  the originals' frames 4..7 a 1344 hit sphere) and zeroes `range`; at one
  within 0x514 it fires every 0x78. A lookout (role 2) idles (0) until a
  player within 0x640 while its partner prop is `ONESHOT_IDLE`, starts
  (9) and guards; roused (`subMode`, a path ram's) it wakes (1), nudging
  the prop over at frame 4, turns to it (2) and chats (3) for 0x78, then
  guards. A patroller (role 1) walks its path while its partner, a charging
  guard, idles. A charge or supercharge knocks it (5;
  0x190 / 0xAA, a supercharge straight up 0x104); over water it splashes
  and sinks.
- A rock thrower (type 134, level 53's overlay; `RockThrowerState`, 0x48
  bytes: knock heading and speeds, `flags` 0x0C, its trigger box 0x10,
  timer 0x28, `range` 0x2C, `range2` 0x30, path 0x34, `partner` 0x38,
  `link` 0x40, `trig` 0x44) watches (0) the player and, every 0x28 frames
  with them within `range2`, under 0xC8 above it and in its line of sight,
  throws (2): on frame 0x1A a rock (type 135, `FallingChunkState`) leaves
  its attach point 0 at 0x4B a frame toward them, hovering 0x78 over the
  ground (riding it 0x28 frames), and bursts (voice 0, six pairs of types
  458/459, sparks) on striking the world or a player within 0xDC (knocking
  them back with a push) or after 0x5B. With `flags` 1 it walks (1, 0x8C)
  its path once the player is within `range` (and 0x1F4 up or down), its
  `link` is gone or they stand in its box, throwing at them within 0x1400
  on the way while `range` is set, then turns to them (10). As an
  escort (flag 2; `partner`) it walks after its partner, a superflame giver
  (4, 0x78; 0x64 within 0xA8C, 0x8C past 0xC80), until the player enters its
  box: it cues the giver (so does its fall) and sets its flags to 1. Any hit drops its rock and knocks it (3, then 4)
  0x3C updates, then it bursts.
- A tethered guard (type 66, level 33's overlay; `TetherState`: timer,
  knock speed and heading, `link` 0x0C (its keeper or sentinel), `owner`
  0x10, command `mode` 0x14, `stop` 0x18) with no command crouches (0)
  turned to the player, rises (1) and guards (2) one within 0x1770 and
  0x5DC up or down, looks about (8) every 0x40, strikes (3; the originals'
  frames 6..7 a 2400 crush-and-pin sphere) at one within 0xFA0, holding
  (6) after a pin, and lowers (4) once they are 0x1B58 off. Command 1
  freezes it (7, unhurt) until its owner is dormant, then it plays the
  pose out and waits (3: as no command). Its keeper's and sentinel's
  commands (4..6: swat, watch toward the keeper and signal it, rise) the
  builder never gives. A flame or supercharge knocks it (5, 0xC8) and it
  bursts.
- A tether keeper (type 284, level 33's overlay; `KeeperState`: knock
  speed and heading, idle `count` 0x08, its guard `link` 0x0C, command
  `mode` 0x10, its post 0x14..) faces a player within 0x1000 and reacts
  (1; the originals' frames 10..17 a 1400 hit sphere) to one within 0x898
  not 0x190 above it, resting 0x78 after. Once its guard reports
  `TCMD_READY` (freed from its owner) it hands the guard its command and
  turns to it (2): with 4 the guard signals (9) and, from its frame 4,
  strikes the keeper (7: it drops its `dropKind` and bursts); with 5 the
  keeper watches it (3); with 6, as the guard signals, it steps out 0x180
  from its post and back (4). A charge or supercharge knocks it (5 or 6,
  0x15E). The sentinel (type 285) that powers guards in turn along its
  path the builder lacks.
- A sentinel (type 285, level 33's overlay; `SentinelState`: timer,
  wisp `count`, its guard chain `link` 0x08, path 0x0C, `flags` 0x10,
  `heading`, `range` 0x18, knock speeds) waits (0) for the player within
  `range`, above it by under 0x1000, starts (2, then 3) and casts (4):
  from frame 7, three homing wisps (type 295), set right on a player
  within 0xA00 and 0x400 up or down, again while they stay. With
  `SENTINEL_F_PATROL` (2) it walks its waypoints (1, 0x80), staying at
  the end; with `SENTINEL_F_AIM` (8) it watches along its heading. Its
  guard chain (powering each tethered guard at its path stop, 5) and its
  group relays (0x60..0x63) the builder leaves out. A flame (0xAA, 0x5A
  up) or supercharge (0x1C2 plus a share of the player's speed) knocks
  it (6) and it bursts.
- A fence guard (type 203, level 53's overlay; `FenceGuardState`:
  `reactDelay` 0x00 (0x14 in the originals, its captain's to read),
  `onPath` 0x04, `wake` 0x08, path 0x0C, timer 0x14, `link` 0x18, timer
  reload 0x20) sleeps (0) until woken (`wake`, or its captain's signal
  in `subMode`), stirs (1) and watches (2) the player. With them within
  0x1194, in its line of sight, its link gone and its timer under 0x3C,
  it attacks (3): its code loops the animation over frames 0xA..0x1E,
  jumps to 0x1F once they are within 0xAF0 (0x7D0 off its 0x47 guarded
  arc) and 0x320 up or down, and over frames 0x2D..0x32 raises
  `SPYRO_EV_CHARGE_HIT | _HIT_PINNED` on a player still so near; 0xB4
  between attacks; beyond 0x1770 it stops. With `onPath` it slides (0xC8
  a frame) to the point of its path's first leg nearest the player. Only
  `ACTOR_HIT_SUPER` breaks it: six pieces (type 215, each its own
  animation) fly from its attach points 0..5 and it is gone. Its `reactDelay`
  0x00 is its captain's wait before summoning the next guard, `timer0`
  0x20 its sleep timer's reload.
- A fence captain (type 204, level 53's overlay; `FenceCaptainState`,
  0x164 bytes: path 0x000, `wispPath[7]` 0x004, `link[7]` 0x020, `cur`
  0x03C, `box[7]` 0x040, `hit[7]` 0x0E8, knock heading and speeds, `reset`
  0x110, timer, shots, puff, `all1` / `all2` 0x134 / 0x14C) marks each
  guard hit whose box (nonzero width) holds the player within 0x7D0 up or
  down; watching (0), with its timer out and guard `cur` hit, it summons
  (1): from 0x32 frames on, every frame an `EMIT_PATH_WISP` from attach
  point 0 or 1, which flies guard `cur`'s wisp path (a `PathData`: the
  waypoints at +8, reached within 0x400) and at its last sets the guard's
  `subMode` to `FGUARD_SIG_WAKE`; `cur` steps on once its animation ends
  (or the next guard is hit with its timer out, the timer the guard's
  `reactDelay`). Within 0xDAC (0x418 up or down) it fires three split
  shots (type 38; on entry and frames 2 and 6) and relocates (5) to a
  random other point of its path (looping until one differs: a path of
  one point hangs). The player in `reset` rewinds `cur` and signals every
  guard `FGUARD_SIG_SLEEP`. `all1` / `all2` mark every guard hit only
  with a zero width, so never. The builder's wisp path arcs over three
  points from 0x400 above the captain to 0x400 above the guard.
- A guard captain (type 253, level 31's overlay; `CaptainState`, 0x40
  bytes: home 0x00, path 0x0C, `mode` 0x10 (its post), heading 0x14 (-1:
  its own), knock speed and heading, `partner` 0x20 (a shepherd), camera
  timer, `step` 0x28 (the fight's), timer, `posed`, `range` 0x38 (in
  1024s), stance timer; its `PathData` after) keeps its post while idle.
  A sentry (0) reads its partner every frame (so needs one) and fights
  (6) once it is knocked or gone or the player is within 0x1400; a
  lookout (1) with the player within `range` sets its activation group
  `ALERTED` (21: waits 0xF..0x1E, draws, 22, then advances (1) along its
  path at 0x5A, fighting at node 0 or within 0xC00); a fighter (3) fights
  at once; a patroller (4) once its partner shows `SHEPHERD_KNOCKED` walks
  between random nodes 0..3 at 0x78 (so a path of four or more), fighting
  a player within 0x1800 (0x320 up or down). The fight: guard until
  within 0x1800, draw (anim 6 to frame 0xA), spar (loop 9..0x1A,
  0x96..0x15E frames), strike within 0x1000 (0x384 up or down; frames
  0x25..0x28 raise `SPYRO_EV_HIT | _CONTACT_FRONT | _HIT_PINNED` within
  0xED8), rest 0xB4; sheathe after the stance, or back to guard 0x1C00
  off. A sentry advancing bashes (7) within 0x7D0, flinging the player
  at 0x8C and 0x19 up, and walks home past 0x2800. Flame or supercharge
  knocks it (3). Its ledge posts (2, 5) stalk only once armed (`step`, or
  a cue to `subMode`), which nothing a scene places gives.
- A post grabber (type 50, level 51's overlay; `PostGrabberState`, 0x34
  bytes: home 0x00, timer, `slot` 0x10 (a pointer to a word its
  activation group shares: the one engaging), hold, grip 0x18, `link`
  0x24 (a lantern), knock heading and speeds) and its lookout (type 51,
  the same state) are one actor that swaps `type`: with no link a grabber
  becomes a lookout at once; a grabber stands down (3) once its lantern's
  `subMode` is `LIT | SETTLED`, a lookout emerges (a grabber, 4, pushing
  the player out of a growing sphere) once it is `SETTLED` alone. The
  grabber engages a player on the ground, not charging, within 0x1800 and
  0x200 of its height, within 0x20 of its facing, with the slot free:
  chases (2) at 0x200 for 0x3C frames, grabs (1) within 0x5DC (only with
  its lantern settled, setting its `HELD` bit), pulling the player to
  0x25F ahead and 0x367 up from frame 7 over 25 frames and throwing them
  out (`SPYRO_EV_KNOCKBACK_2`) at frame 0x20; then walks home. The
  lookout chases at 0xF0 within 0xC00 and snaps within 0x300. So both
  types' models must be in the level: the builder adds the other's.
  The originals give each group of grabbers one slot word, and an
  ungrouped one its own (`Kind.shared_by_group`).
- An alarm sentry (type 53, level 51's overlay; `AlarmSentryState`, 0x14
  bytes: retreat speed, z speed, heading, `link` 0x0C (a lantern), timer)
  and its roused form (type 54) swap likewise: no link rouses it for
  good; `LIT | SETTLED` rouses it (2), `SETTLED` settles a roused one back
  (3). Either fires a flying ember (type 155) at a player in front (0x18)
  within 0x1400 and 0x800 up or down, 0x1A frames after spotting them
  (0x2C again, 0x3C more after hurting them), only while drawn; the alarm
  sentry clears its hit flags, the roused one is knocked spinning by a
  charge or supercharge and bursts where it lands.
- A boulder thrower (types 100 and 102, the overlays of levels 43 and 44;
  `BoulderThrowerState`, 0x98 bytes: `partner` 0x00, `catcher` 0x04,
  `groupAlert` 0x08, `chunkAnim` 0x0C, `idlePose2` 0x10, `partnerSignal`,
  a home point 0x18, path 0x24, `flags` 0x28 (1 advance, 2 hop), timer,
  heading, speeds, the rock it holds 0x40, `sightRange` 0x44,
  `throwRange` 0x48, `box0` / `box1` 0x4C / 0x64, `command` 0x7C, orbit
  radius, jitter, `releaseFlag` 0x8C (a pointer to a word its activation
  group shares), land sound) idles (0) until its `subMode` holds a mode to
  enter (its group's `SetActorGroupSubstate`: `ROUSE` from a thrower,
  `WATCH` from a gatekeeper) or `idlePose2` sends it to watch (2) at once.
  Roused (1), with `groupAlert` it rouses its group and resumes world
  animation `chunkAnim`. Watching, with the player in sight within
  `sightRange` and 0x1F4 up or down, it throws (4): a boulder (type 57)
  held at attach point 0 from frame 3, released at frame 0x10 at 0x4B;
  the boulder skims 0x50 over the ground and bursts on the player
  (knocking them back at 3/8 its speed), a wall or at 0x78 frames into 8
  shards (anim 1). Advancing (flag 1, the player within `throwRange`) or
  with the player in `box0`, it patrols (5) its path at 0x8C to node 0,
  throwing within 0x1400. Paired (`command` 1; `circles`) it waits
  (40) for its gatekeeper (`partner`), circles it (41) to the side it
  faces, tells it so and stands ready (42), and roused again hurtles (43)
  at the player at 0x15E, passing over one near and low. It rides
  (50..54, `command` 2) its `catcher`, the automaton. With `flags` 2 (`hops`)
  it moves to path node 0 or 1 as the player is in `box0` or `box1`. In
  `box0` it also patrols, so it treads on the spot at node 0, throwing
  nothing; walking to node 1 from there counts as being at it.
  Level 43 runs type 100 alone, level 44 type 102.
- A gatekeeper (types 101 and 170; `GatekeeperState`, 0x94 bytes: as the
  thrower's to 0x14, its post 0x18, timer, heading, speeds, path 0x38,
  boxes 0x3C / 0x54, `command` 0x6C, key index, `range[2]` 0x74, `keys[2]`
  0x7C, count 0x84, `releaseFlag` 0x88, `testFacing` 0x90) rouses on any
  `subMode` or `idlePose2` (type 170 skipping the rouse), alerting its
  group with `WATCH`; it watches (2), stalks (3) within 0x1C00 (back past
  0x2400) and swipes (4) within 0xD48 with the player 0xC8..0x577 above
  its feet, reaching `(frame - 5) * 0x3E8` (at most 0xDAC) on frames 6..9:
  `SPYRO_EV_CHARGE_HIT | _KNOCKBACK_2` at 0x8C, 0x46 up; it rests 0x78.
  Flame, blast or supercharge knocks it. With `command` 1 it only
  watches while it has keys (the throwers circling it): the player within
  `range[0]` + 6 (0x400 units) it rouses the first (40), which once lined
  up has it wait (41) for the player to face it within `range`, then
  swing (42), sending that one and rousing the next. The ride and the
  two-box post (0x18 = 2) are as the thrower's. Level 43 runs type 101
  alone, level 44 type 170 (whose rouse, skipped, never alerts its
  group).
- A lunging guard (type 92, level 50's overlay; `LungingGuardState`, 0x58
  bytes: knock speed, heading and z speed, `base` 0x0C (its animation
  set: 0 big, 4 small, set from `kind` on its first update), `kind` 0x10
  (0 small, 1 big), timer, a `TriggerBox` 0x18, path 0x30, `flags` 0x34
  (1 escort, 2 pace, 4 re-arm), init, `range` 0x3C, `partner` 0x40 (a
  comet cannon), comet steps 0x44, `range2` 0x48, reload timer and
  `reload`, spin) faces the player (0) and lunges (2, `base + 2`) with
  them within 0x190 up or down and 0x5DC (small: butting them back at
  0x23, 0x46 up) or 0x1F40 (big: the lunge loops frames 7..0x15, skipping
  to its strike within 0x9C4 before frame 0x12; it gives up past 0x2328),
  resting 0x78 / 0x96. Pacing (flag 2) with the player within `range2`
  it walks its path at 0x8C to node 0 or until they are within 0xC00.
  Any hit (a big one shrugs off a plain charge) spins it away (3, spin
  8..0xE). With `range` nonzero, a player within it (or the box) cues
  its comet cannon (`subMode` its index, the cannon's first state word
  its steps) and an `ACTOR_HIT_BLAST` (a comet's) toggles its kind (10:
  swelling from half size, 20: dwindling, then bursting); the cue then
  waits `reload` frames.
- A comet cannon (type 91, level 50's overlay; `CometCannonState`, 0x2FBC
  bytes: comet `steps` 0x00, `link` 0x04 (its guard), `target` 0x08,
  timer, heading, camera flag, `idx` 0x20 (the trail buffer in use),
  init, then three comet trails, 0xFDC apart) lobs (10) when cued (its
  `subMode` the cueing guard's index, its link alive): it turns to the
  guard and lobs a comet (type 104) 0x578 up at 0x320 to land on it
  0x320 up. With its link gone, a flame from behind (within 0x30 of the
  point 0x3E8 behind it, its timer out) fires (3): a comet 0x258 ahead
  and 0x352 up at 0x320, re-aimed at the best hittable actor within 7
  (8-bit angle) and 0xAFFF, lobbed at 0x258. A comet (`CometState`,
  0x14 bytes) is never drawn itself: it lays its trail into its
  cannon's buffer (up to 0x78 points, three ribbons at once), drops a
  comet spark (type 77, replaying its animation 7 times) every 0xC
  frames, blasts (`ACTOR_HIT_BLAST`) every actor within 0x258 it passes,
  and on striking anything (0x168) hides and fades out its trail. The
  builder draws the cannon with the fireball cannon's model.
- A big lunging guard (type 130; `BigLungingGuardState`, 0x6C bytes: as
  the lunging guard's to 0x50, then `follow1` / `follow2` 0x54 / 0x58
  (other big guards whose reloads its cue sets), spin, `flip`, sound)
  takes only a charge or supercharge (a big one only a supercharge),
  lunges small within 0x4B0 or big within 0x1F40 (looping 5..0xF,
  striking from 0x10 within 0x6A4, growling at frame 6, giving up past
  0x2710), and otherwise matches it.
- A model asset's `[[hurt]]` tables give it several hurt spheres, each
  in a collision slot of its own (1, 2, ...), as the originals' lunging
  guards strike with one (crushing) and butt with another (knocking back).
- Level 61's barrel set (its overlay): a hatch (type 154, `HatchState`,
  0x10 bytes: `kind` 0x04 (0 barrel, 1 sealed), `child` 0x08, scorch
  band) opens (2) on any hit (sealed: a charge or supercharge), spawning
  a floating barrel (or mine) 0x233 up carrying the hit's flags (a
  charged mine runs), and shuts again when cued (`subMode` 1) with the
  player 0x400 and the camera 0xA00 off. A hatch carrier (type 200,
  0x18 bytes: `hatch` 0x00, held, timer, knock) lifts (1) when its hatch
  waits shut, taking the hatch's child (or spawning one) on frame 4 and
  cueing the hatch, holds it between attach points 0 and 1, and throws
  (2) it on frame 6: the barrel tumbles (`subMode` 1) along its heading
  at 0x10 a frame, 0x12C frames, bursting at once over ground with no
  trigger region (so the originals' throw over water) or when blocked, so
  a carrier's hands must hold it clear of its own body. A mount (type
  199, 0x14 bytes: `rider` 0x00) raises its rider 0x1CD (and itself
  0x384) on its first update, reacts to a player within 0x800, and is
  knocked by any hit or its rider bursting or running. A carried thrower
  (type 201, 0x18 bytes: `held` 0x00) raises its prop with the player
  within 0x1400 (0xC00 up or down; after 0x2D frames), swings it within
  0xE00, the prop and the midpoint to it raising `SPYRO_EV_HIT_PINNED`
  within 0x200, lowers it past 0x1600, and once the prop bursts or runs
  fights bare-handed (6..10), when a flame knocks it. A floating barrel
  or mine names its holder in `link` (0x10): a holder gone, a floating
  one despawns. A floating mine (type 207, the barrel's state) runs (4)
  when charged (unless a carried thrower holds it) at the best hittable
  actor within 0xC (8-bit angle) and 0x4000, and bursts into types 310,
  152, 153. It moves as a 0x200 sphere 0x148 or so up, so one placed at
  the floor's height bursts at its first step: its empty is its centre.
- A fleeing walker (type 305, level 32's overlay; `FleeingWalkerState`,
  0x34 bytes and a word: `cur` 0x00 (the path it walks), paths A, B and C
  0x04..0x0C, `mode` 0x10 (bits 0-1 the furthest path the player has
  reached, 4 home, 8 close, 0x10 hold, 0x20 restart, 0x40 pause, 0x80
  reverse), velocity, timer, heading, speed 0x2C, `range` 0x30) paces
  `cur` forward to its second-last node and back, pausing 0x3C frames at
  each end; the player within 0xC00 of path A's end sends it home to A's
  end, of B's or C's end (with the bits past them) to the start of the
  path before. With the player on the ground within `range` and 0x140 of
  its height it turns to them and scurries at them (`FLEEWALK_FLEE`,
  steering 0x40 off a blocking wall for 0x12 frames), raising `HIT |
  CHARGE_HIT` within 0x540; the player hurt holds it 0x78 frames. Only a
  supercharge knocks it, sliding along the player's heading. It draws
  on the secondary list (`render_list` 0xA0) and glows in flame.
- A portal name (type 1, the hub overlays (levels 10..60); state: one
  word, the level index whose `g_apLevelNameStrings` entry it spells) has
  no model. With the camera within 11 m (12 once near) it notes which
  side the camera is on (front within 56 of its facing, 8-bit; back past
  71; between: far) and, on coming near or crossing sides, spawns the
  name's letters (`SpawnNameLetterActors`: types 0x1AA.. for A..Z, 0x4C
  otherwise, all resident models) on an arc round it.
- An alarm post guard (type 314, level 14's overlay; `GuardState`, 0x2C
  bytes: walk path 0x00, posts 0x04 (a `PathData`, one per stage),
  `wp[2]` 0x08 (the walk path's nodes it walks to after stages 0 and 1),
  `stage` 0x10, fidget count, timer, `anim` 0x1C (its animation set: 0,
  or 7 for the partner), `partner` 0x20, alarm, `drop` 0x28 (a gem holder
  its first hit releases)) holds (0) between post `stage` and the player
  (sidestepping round it 0x1388 out at 0xB4 + 0x14 * stage) while
  activation group `stage` has a live actor, then watches (20), shoving a
  player within 0xBB8 (0x960 at stage 2) every 0xB4 frames. Hits (flame
  or supercharge) are ignored in modes 10..19 and 98. Struck at stage 0
  it resumes world animation 0, plays its hit, and walks its path to
  `wp[0]` (13), then stage 1; at stage 1 it resumes animation 1, copies
  itself onto its partner (anim set 7, stage 1, cull and update distance
  set: so the partner waits unseen with both 0) and hides (98); the
  partner walks to `wp[1]`; struck at stage 2 it resumes animation 2 and
  bursts. Its partner must stand apart: two overlapping, a flame stops at
  the unseen one.
- A path runner (types 293 and 294, level 43's overlay; `PathRunnerState`,
  0x68 bytes: dodge radius 0x00, run 0x04 and way home 0x08 (`PathData`),
  `target` 0x18 (a boulder thrower: prodded within 0x9C4, `subMode` =
  rouse, then its `partner`), `camTimer` 0x20 (an opening cutscene; 0:
  none), `mode` 0x24, `range` 0x28, `volA` 0x34 (`mode` 1: waits for the
  player in it), `volB` 0x4C (the player spawning in it starts it at
  home)) runs its path once; arriving at node 0x1C (`mode` 1: 0xA) with
  the player within 0x1C00 (0x1D4C) sets `g_anLevelRunnerArrived[mode]`,
  and at the run's end it then waits (3; `mode` 1 looks out, 10) for the
  player to face it within `range`; else it runs home (4; past node 3 of
  it, `mode` 0 snaps to the last node but one) and dodges (5) round the
  last node, away from the player. Only modes 3 and 5..20 can be hit. A
  node's fourth word holds its jump (bits 0..1) and speed (bits 2..11):
  the point's `leap` and `pace`.
- A chunk operator (type 302, level 32's overlay; `ChunkOperatorState`,
  0x38 bytes: `chunkAnim` 0x00, `riding` 0x04, `anchor` 0x08 (a `PathData`:
  distances are from its second node), `spark` 0x0C (the actor its sparks
  stream to; standing, only 0 means none, so indigo wants one), the floor
  triangle it rides 0x10) resumes its animation when it stands halted at
  step 0 with the player within 0x2000, or at step 0xE with them past
  0x3000: the far halt must be step 14, so its animation takes 13 steps
  each way (`Drive.far_step`), however long. Riding, or once nudged, it
  resumes it every frame (it goes to and fro) and moves with the triangle
  under it.
- A runner spawner (type 303, level 32's overlay; `RunnerSpawnerState`,
  0x14 bytes: `path` 0x00, `flags` 0x04 (1: a runner is out), `wait`,
  `timer`, `value` 0x10 (its runners' target, -1 none)) spawns a waypoint
  runner (type 304) on frame 5 of its release. The runner has no
  collision: it raises the player's hit within 0x280 itself, and pops
  there, at its target (`ACTOR_NUDGED`) or at the path's end.
- A carrier (type 109, level 32's overlay; `CarrierState`, 0x30 bytes:
  `mode` 0x00 (bits 0..1: an escort's side), ways home `pathA..C`
  0x04..0x0C, `path0` 0x10, `cur`, `dest` 0x18 (home), `rider` 0x24 (an
  escort's lead), `bob`, `vz`) waits by the point of its paths or home
  nearest a player within 0x3000, 0x400 under them, and picks them up
  (`SPYRO_ST_LIFT`) once their z is under 0x9358, whatever the level (level
  32's default origin puts the scene's zero 0x5A8 above it): it closes to
  0x80 of them, then flies the way home passing nearest, home, and `path0`
  to its end, lets go and backtracks. An empty `PathData` is never nearest.
  It must have no collision (`hit_radius` 0, as the original's): with one,
  it pushes the player up ahead of it for good.
- An exit-gated prop (type 49, level 10's overlay; `AnimState`: `chunkAnim`
  0x00, `started` 0x04, `idx` 0x08) resumes its animation, halted at step
  0, once `g_abLevelExited` holds level 11, 12, 13 or 14, actor `idx` is
  dormant and the player is within 0x4000; halted at step 0x3C, once they
  are 0x4801 away: so its far halt must be step 60 (`Drive.far_step`: an
  animation of 59 ticks, about a second, or more). With level 14 visited
  it starts at step 0x3B, running.
- An ambient sound (type 286; `AmbientSoundBytesState`, 0x28 bytes: `mode`
  0x00, `soundRange` 0x04, `path` 0x08, `timer` 0x0C, `sub`, `speed` 0x14,
  `vel`, `count`) plays the sound slots of its mode: 0 slot 6, 1 a random
  one of 7..0xE, 2 0xD or 0xE (travelling its path a leg after each), 3
  0xF or 0x10, 4 0x15..0x18, 5 0x18, 6 0x19, 7 0x12, 8 0x1A
  (`SFX_PORTAL_HUM`), 9 0x36 (`SFX_WHIRLWIND`). Modes 0 and 5..9 call
  `PlaySoundEffect` every frame, which starts another voice unless the
  owner's is looping, so their samples must loop (`geom/ambience.py`
  synthesizes the slots; 0x18 is one of mode 4's calls, so modes 5 and 6
  are left out). Whirlwinds and exits play 0x36 every frame too.
- The static props (27 types no overlay has an arm for,
  `actor_kinds.STATIC_PROPS`) need no state: the engine draws them, plays
  their first animation round and dispatches contact at their sphere.
- A vault key (type 181, `LootVortexState`, 0x30 bytes: `chunkAnim` 0x04,
  a TriggerBox 0x08, `mode` 0x20, `key` 0x24, `target` 0x28, `seen` 0x2C)
  spins once the actor `key` names is dormant (a lane runner: knocked) and
  is taken within 0x200 units across and up or down, so the holder must
  leave it near the player's height: the loot critter lands upright. In
  its box, facing its target within 0x30, the player is held while it runs
  the locked chest's key sequence, then animation `chunkAnim` resumes. In
  level 64 animations 0..3 also cap the player's fall reference
  (`g_nGnastyLootFallRefZCap`). The target (185) has no arm.
- A hub path gate (type 208, `PathGateState`: `started`) resumes world
  animations 0, 1 and 2 by progress; ids no animation has are skipped, so
  the builder places one actor a path. Gliding back into the hub, an open
  one is set to step 0x3B, hence the far halt at 0x3C.
- A loot thief (type 177, `LootThiefState`, 0x48 bytes: `path` 0x00,
  `onRing` 0x04, `chunkAnim` 0x30, `curPath` 0x34, `ring` 0x38, `pathA`
  0x3C, `pathB` 0x40, `leg` 0x44) stays hidden until animation
  `chunkAnim`'s step passes 0. A path's `dir` 1 flies it backwards, so the
  spurs start at their last node with 1. A ringless one flies between two
  loop nodes in two frames whatever the distance (the originals' are some
  0x400 apart; the builder resamples the scene's loop) and makes for the
  fixed height 0x61A8 while facing the player.
- The masked healer (type 371, `ShempState`, 0x48 bytes: `phase` 0x1C, `path`
  0x20, `cam` 0x24, `node[3]` 0x28, `chain` 0x3C) fights round N at path
  node `node[N]`; flamed from behind (0x55 or more off his facing) or in
  frames 0x16..0x30 of his slam, he drops the head of his gem-holder
  chain, resumes world animation N and runs to `node[N + 1]`, the camera
  at `cam` node N. The retreat waits for `PivotActorAlongPath` to return
  that node's index + 0x101, which a path's last node (it wraps to 0) never
  gives, so a node must follow the third place. Fixed animation ids like
  these come from a drive's `tags`.
- The storm wizard (type 495, `BlowhardState`, 0x8C bytes: `chunkAnim` 0x10,
  `path` 0x14, `paths[5]` 0x30, `phase` 0x44, `minion` 0x48, `floorZ`
  0x4C, `delay` 0x50, `prev` 0x64, a TriggerBox 0x74) flies `paths[1]` and
  `[2]` between rounds (`TweenActorAlongPath`, 0x20 frames a node) and
  circuits `paths[3]` and `[4]` in rounds two and three. A hit resumes
  animation `chunkAnim` (-1 none) once it stands halted; back from a
  checkpoint he resumes animation 0 by number and walks the holder chain
  unchecked, so both holders are needed. It goes by the hits he had taken as
  the checkpoint was touched (`g_nLevelProgressCheckpoint`): one puts him on
  `paths[3]`'s first node, two on `paths[4]`'s, three despawns him. He is not
  relinked into the contact grid there, so until he next flies on only an
  attack that reaches the cell he was placed in can hit him. His storm patch (37) carries a bolt
  (39) hung 0x400 under it, whose hit reaches 0x140.
- The jester (type 150, `JacquesState`, 0x58 bytes: `path` 0x00, `stops[7]`
  0x0C, `freezesSpyro` 0x4C, `standGround` 0x50) sets his stops himself: he
  rests once his path's `cur` is 3, 6, 7, 10, 11, 13 and 0, so on nodes 2, 5,
  6, 9, 10, 12 and the last, standing his ground at 7, 11 and 0. He resumes
  world animations 7 and 8 at once, 9 when struck at 11 and 10 on leaving 13.
  His rock (47) rides between his attach points 1 and 2 till frame 4 of the
  throw.
- The automaton (type 48, `MetalheadState`, 0x54 bytes: `phase` 0x00, `path`
  0x04, `pathEnd[2]` 0x10, `range[2]` 0x18) ends a round once pickup group
  `phase` + 2 has no actor standing, resuming animation 4, then 5; he
  resumes 3 as the level starts, within 0x6800 units of the player and as he
  dies. `pathEnd[0]` is the node after the one he stops at, so 0 for his
  path's last; only his run looks for it, not the 0x46 frames he staggers at
  0x78 first. A boulder thrower's `command` 2 (0x7C) sends it up to its
  `catcher` (0x04) once its `partnerSignal` (0x14) is set, which the one
  flung before it does; it leaps while his `subMode` says he is ready.
  Killed before a checkpoint was touched, and his drop collected (the
  level's reload then makes it a gem roll, which `IsActorInCheckpointKillSet`
  asks for), he is gone on his first update, within `updateDist`: both rounds'
  animations resume, groups 2 and 3 despawn and 0 and 1 are blasted. With
  his drop left lying he fights again. A thrower blasted while its `command`
  still waits, in a group other than 0, tumbles in place for good: the update
  returns before its knock runs (the originals' second round is set up so too).
- A power pod (type 65, `PlatformPodState`, 0x34 bytes) sets the word its
  `counter` (0x10) points at, its group's, to `initCount` (0x14), the pods in
  the group, and takes one off as it breaks. It reads `phase` from its
  `partner`'s state unchecked.
- The warlord (type 161, `GnastyState`, 0x4F00 bytes, most of them his
  bombs' ribbons: `path` 0x00, `path2` 0x04, `path3` 0x08, `phase` 0x5C,
  `timer` 0x60, TriggerBoxes 0x70 (he has seen the player), 0x88 (the door)
  and 0xA0 (as 0x70), `key2` 0xBC, `key` 0xC0, `home` 0xC8, `drop[3]` 0xD4)
  runs once his vault key's `subMode` is set. His code reads nodes 1 and 12
  of his run and node 6 of his escape, and marks the actor at `key` released
  unchecked; `drop` holds the followers released at frames 6, 0xB and 0x10 of
  his fall. World animation 1 resumes as he is first flamed, 0 as the
  player reaches the door. Beaten, he hides the player behind a stand-in
  (type 414, the builder's), fades out and sets cutscene 2 off; without one
  on the disc the game hangs there.
- An actor's faces are sorted into 256 depth buckets, over 0x200 << `m_DepthScale`
  (AnimationHeader 0x0B) model units each side of it, with no bounds check. Past them
  (0x900 on from the first) are the depths of the vertices of a model with over 128:
  a face that lands there takes one for a packet's address, and `DrawOTag` runs off
  the list. The disc's models each reach past half of their scale's range.
- A vault timer (type 217, one int: ticks left, the original's 0x3C) counts
  while the player is lifted, in level 64 by its exit whirlwind, with
  `g_nTotalTreasureCollected` exactly 14000, then marks the level exited and
  sets cutscene 3 off. Its arm runs on into the gem digits' (life, velocity:
  past its 4-byte state), which skips an actor whose `cullRadius` is 0: the
  builder's is. No scenario can collect 14000, so `treasury` plays the lift
  without; the world disc's seventh leg plays the way to the cutscene,
  credits and level 10.
- An ending (`src/indigo/ending.py`) is a cutscene slot (5 for cutscene 2, 6
  for 3) and ten credits pages (slots 82.. and 92..), which the credits'
  overlay (slot 81) streams in turn. Their bundles hold textures, chunks and
  sky only. Both upload 0x180 of the 0x200 texture rows (cutscene 3 all of
  them), so an ending's textures keep to those. A cutscene ends with its
  camera track (a key per 2 VSyncs); its actors play model animations of 60
  frames each, positions packed 10:10:10 in 256s. The credits end once their
  lines are done, then load level 60, or level 10 with all 14000 treasure.
  Nine of the ten pages are the same bytes, which the WAD holds once.
- A villager (type 270, the overlays of levels 30 and 31;
  `VillagerState`, 0x58 bytes: path 0x00, `chunkAnim` 0x04, `friend`
  0x08, `link` 0x0C, `mode` 0x10 (its role), timers 0x14..0x1C, `noBoost`
  0x20, `talkDist` 0x28, `camDist` 0x2C, `camAlways` 0x30, `fleeDist`
  0x34 (all three in 1024s), speed, heading, `chunkAnimDone`, `stopVoice`,
  `runFrom`, `faceTimer`, init, idle timer; its `PathData` after) talks
  through its world animation: halted past step 1 it is talking
  (`VILLAGER_ANIM_CHATTER`), so a talk animation needs three keys or more.
  In level 31, one of world animation 0 (`calls`; ids otherwise start at 1)
  halted, its timer below 3, plays sample 0x2A at its `friend`, unchecked for
  -1 (so the importer wants one).
  A chatter (0) resumes it once the player has been within `talkDist`
  (plus 0xC00 unless charging at a `noBoost` one) for `timerLong`, and
  resumes it back once they are 0x800 past. A facer (1) turns to its
  `friend` (index > 0 only) and, with the player beyond `fleeDist`,
  resumes it every `timerLong` (talking) or `timerShort`; within it, it
  (or its whole activation group) panics (90: cower, then run 0xF0..0x168
  frames at 0x3C..0x6E between random path points (it loops picking one
  other than its current, so a path of one point hangs), calming 0x1388
  past `fleeDist`, stopping (92) to face the player until they come 0x80
  closer). A pair (2) waits sparkling at its `friend` until the player is
  within 0x3400 or its `link` goes, starts its animation and 0x46 frames
  later sets its link's `subMode` 1; it panics near a downed link. A hit
  knocks it (3); it bursts once its animation is back below step 2. A
  captive (3; `captor`) turns to its `link`, a caster sorcerer, plays
  animation 9 at its casts and may start its world animation then, resuming
  it 0x5A frames later; the sorcerer's path at point 7, it resumes world
  animation 9 (the sorcerer's `drives`) and has it rest. With `chunkAnim` -1 its idle
  stops before any role, so the builder needs one.
- A humming bell (type 497, level 34's overlay; `HummingBellState`,
  0x34 bytes: `chunkAnim` 0x10, timer 0x14, `period` 0x18, `target`
  0x30) hums (2, after a first frame's 0): every other frame it emits a
  tracking spark at its target, and each time its world animation halts
  with its timer run out it resumes it (the timer reloading `period`; for
  animations 5 and up halted at step 0x65 or more, at once). A flame or
  supercharge strikes it (1): it stops its voice, drops, and once its
  struck animation ends hides and bursts; with its animation halted past
  step 0 it resumes it, and at step 0, hidden, it despawns. Only
  animations 3, 4, 5 and 7 take that path (any other leaves it hidden for
  good), so its `slot` is one of them; the builder's driven animation
  plays to its last key and back by turns (`Drive.back`).
- A soldier (types 214 and 216, `ACTOR_TYPE_SOLDIER` / `_B`, level 20's
  overlay; `SoldierState`, 0x80 bytes: a `WanderBlock` 0x00, path 0x20,
  `kind` 0x24, timers, home 0x30, speed, `link` 0x44 (its post, or a
  cannon runner's or duelist's cannon), `link2` 0x48 (a duelist's rival),
  volley, phase, knock heading and speed, seen, bold, gone 0x64 and a
  `TriggerBox` 0x68) runs its `kind`'s idle (0); patrols, sentries and
  bounded ones alert (4) and chase (1) within 0x2000 (a sentry 0x2800,
  rousing its whole activation group with `SetActorGroupStateExcept`),
  shove (2) within 0x44C, pushing the player 0x80 a frame, and walk home
  (100). Hit, it is knocked (3) and bursts, a bounded one first sending
  its group to their posts. To post (10): shout, run to 0x271 * 4 before
  the post's heading, climb in (16, in by frame 0xB) and hide (11), the
  post wobbling; once the post plays its break it is placed there
  crouched (anim 0xC) and pops up (0x11) while the player faces 0x17 or
  more away (or always, if it rolled bold). Its first check drops any hit
  while in its post and the post's `collision` is set, which despawning
  leaves, so a hider is never knocked. A gunner (8) orbits its cannon
  (`SteerActorAroundPoint`, 0x5DC out) to keep it between itself and the
  player, turning the cannon, and with them 0x1400..0x3C00 away, in sight
  and drawn 0x50 frames, spawns a fireball 0x5DC ahead of and 0x4E2 above
  the cannon, lobbed at 0xB4 at 0x12C below the player; then waits 0xB4
  (its `link2` half that). A runner (2) is a sentry that runs (up to 0xAA)
  to within 0x5DC of its cannon and turns gunner; a 214 of kind 6 wanders
  and turns runner, a 216 runs to its post. A duelist (3) idles as
  `SOLDIER_DUEL`, turned to its cannon; its volley (0x3C, set when the
  rival cannon's `hold` runs out) lobs a spent fireball (no collision,
  `age` its flight time) at the rival cannon, and the player within
  0x2000 makes it and its `link2` gunners. A duel starts only with a `volley`
  already running: one of the originals' two has 0x1E, as the builder gives
  the first of the pair. The originals' placed `anim`
  (7, 0xA) the builder leaves 0.
- A fireball cannon (type 225, level 20's overlay;
  `FireballCannonState`, 0x28 bytes: `link` 0x00 its crew, `rival` 0x04,
  pad08 -1, `hold`, heading, timer, camera flag, init, voice 0x80) idles
  (0), clearing its flags while its crew stands; once the crew is gone
  (or 0x15 frames into its knock), `ACTOR_HIT_FLAME` with the player
  facing within 0x30 of the point 0x3E8 behind it (0x172 up) lights it
  (1), it smokes 0x3C frames (2, yellow dust from attach point 3) and
  fires (3): a fireball 0x546 ahead and 0x47E up at 0xF0, re-aimed at the
  best actor within 7 (8-bit angle) of its heading and 0x6800 (hittable,
  or a reward burst, which it links), scored by distance outside
  0x3800..0x4800 plus 0x1000 per angle unit, lobbed when 0x400 or more
  below. With the player within 0x4E2 at its side it holds the camera.
  Its anims: rest, turn either way (its gunner's), fire (back to rest
  from frame 8).
- A fireball (type 237, `FireballState`, 0x18 bytes: speed, vz, gravity
  -5, age, spent, `link`, delay) flies its heading under gravity; unspent,
  it bursts (six each of types 458, 459, sparks, a 0x800
  `ACTOR_HIT_SUPER` contact) on `CollideSphereWithWorldAndActors` (0x168)
  or, from age 9 with its delay run out, a 0x400 actor contact, setting
  its `link`'s `subMode` to 1; it is gone at age 0x169. The player is hurt
  only by its model's collision sphere (the originals' a 500 sphere
  raising events 0x5): the builder's `[hurt]` sphere. The contact grid
  takes only an actor whose model has a collision in slot 0, so one with
  nothing but hurt spheres gets a speck there.
- A reward burst (type 417, level 20's overlay; state: `burst` (1 bursts,
  0 just goes) and a word) is unseen and waits for its `subMode` 1;
  bursting, it plays `SFX_REWARD_BURST`, commits its kill (its followers
  drop), spawns four each of types 454..456, motes, and resumes world
  animation 0 (`REWARD_BURST_CHUNK`, the animation it `drives`). With
  `burst` 1 and `dropKind` 0xFF it resumes and goes at once (a revisit),
  so the builder's is 16, as the originals'.
- A lane runner (type 159, `ACTOR_TYPE_LANE_PATROLLER`, level 63's
  overlay; `LanePatrollerState`, 0x64 bytes: path 0x00, `lane` 0x04
  (indexing the level's escape-run counts), slow timer, speed 0x10, knock
  heading and speeds, its run's end nodes 0x20 / 0x24, a trigger box
  0x28, its carried `partner` 0x60) watches (0) and, with the player
  within 0x1964 and 0x578 up or down, runs (1): 0x12C, losing 0xA a frame
  after 0x6E (lane 1: 0x96) frames down to 0xDC, less 6 per run made, for
  its forward end (its back end with the player in its box), with
  gravity, hops at nodes flagged so and node speed flags; within 0x3000,
  heading for a node the player stands within 7 points of, it turns
  back. Arriving at the end it counts a run (up to 5) and watches. It
  holds its partner at its attach point 0. Any hit knocks it (2; 0xFA, a
  charge 0x145) and it bursts. Lane 1's hiding until world animation 4
  moves, its box and node flags the builder leaves unset.
- A frame's collision slot (`Model.m_CollisionModels` index, which
  `RefreshActorDerivedState` loads into `Actor.collision`) is bits 21..23 of
  the frame record's first word (`ActorFrame.aux`); the second word's bits
  21..23 (the originals' 3..7) are something else. The originals' knocked
  frames often name an empty slot: no collision while they play.
- A hub's balloon (type 416, `BALLOON_INIT` keeps its rest height in its
  state's first word, then it bobs 0x100 units about it) is what its
  balloonist (types 187..192, one per hub: `ACTOR_TYPE_HOME_TALKER` + hub /
  10 - 1, the state's first word its balloon's actor index) flies the player
  off in. A balloonist starts `TALKER_REARM`: it talks only once the player
  has been 0x1000 units from it, then within 0x780, on foot or charging,
  facing it while it faces them. Its hub's `BeginActorCutscene` enters
  `GS_ACTOR_CUTSCENE` and its `BalloonistCutscene_Update` / `_Draw` run it:
  the dialogue pages and the roster are the EXE's
  (`g_apBalloonistDialogueLines`, drawn with the resident letters), and so
  is the choice: on a fresh game the roster offers every hub below the
  balloonist's (level 60's sets them all unlocked; level 10's asks for 10
  rescued wisps, then offers level 20; each other's goal, 1200 treasure, 5
  eggs, 50 wisps, 6000 treasure, unlocks the next), the roster's entry k
  flying to hub k * 10 (skipping its own). Neither the scene nor the disc
  can name the destination; a flight to a level the disc does not carry
  streams an empty slot, and the game hangs, so a disc with a balloonist
  carries a way station (`scenario.way_station`, one scene under each id, its
  balloonist the hub's own) for every such level it lacks. At lift-off it copies the balloon's model into a
  16 KB bank under the sky chunks and rebases only its first animation's
  faces, colours and first frame, so a balloon's model is one frame of at
  most 0x4000 bytes (`Kind.still`; the originals' is 0x158C bytes, one
  frame). The next hub streams in as through a portal (`LSTREAM_PRESERVE`;
  it needs sky chunks), and the balloon arrives at that hub's fixed point
  (`g_anLevelEntryPoints[hub / 10 - 1]`, `game.BALLOON_ARRIVAL`), sinks and
  the player jumps out onto the ground below its fixed landing point
  (`g_anActorCutsceneLandingX / Y`, `game.BALLOON_LANDING`), 1 m off it. So
  a hub scene placing a balloon is placed by its spawn, at that landing
  point, `game.BALLOON_DESCENT` below the arriving balloon (the originals'
  hubs start the player 8014..8049 below it); the disc refuses a carried level
  a carried balloonist flies to on a fresh game that places none. Level 30's
  balloonist, talked to again short of its goal's 5 eggs, picks one of five
  hints at random (`GetRandomU32`, pages 0x21..0x25) whose eggs are still
  out: levels 11, 21 and 22 come with a flight there (tables' entries 6 to 8,
  so they are placed the same way), levels 40 and 45 only with words. Not
  supported: the progress goals: a scene cannot preset what the roster
  unlocks.
- A collision morph's keyframe triangles are not packed like the world's:
  their z word takes signed 9-bit deltas at bits 14 and 23, like x and y,
  and no flags; `ResetWorldChunkAnimations` and the tick rewrite each
  triangle from them, lowest corner first. Packed as a world triangle, any
  key with a sloped or upright triangle unpacks into the wrong shape (a
  rising floor survives: its deltas are 0).
- An actor starts a world animation by its id (`ModifyWorldChunkAnimFlags`
  clears HALTED in every table's entries with that id): a driven animation
  starts halted at its first key, and a step's flag bit 1 halts it again on
  arrival. A sequenced prop (type 350) is done once `GetWorldChunkAnimState`
  (the first entry with the id) reads HALTED. As its hub loads with level 15
  visited it resumes the animation and sets it to step 0x77: the originals'
  halt at their far end is the next step (0x78, two ticks each, and as many
  back), and so is the builder's, which needs the way there to last 2 s. The pressure switches only show
  pressed while level 33's first actor is in the kill bitmap
  (`KILL_ROW(LEVEL_WIZARD_PEAK) & 1`: nothing a scene sets, and no scenario
  plays it); the cue works without it. A flame
  switch (type 171) always resumes id 0 (`FCSWITCH_CHUNK`).
- A war drum (type 461) uses its `WarDrumState.chunkAnim` both as its world
  animation's id and as its `g_anLevelTriggerStateSlots` slot. Its beat (frame
  6 of animation 2) resumes the animation and sets the slot for 0x64 frames;
  then for 0x14 frames it sets the animation's BRANCH flag (a step's alt next
  is taken on leaving it), and the slot clears once the animation is back at
  step 0 or 1. Arriving at a step copies the step's flag bits over the
  entry's, wiping a BRANCH set earlier, so a driven animation must reach its
  held step within the 0x64 frames. `GetWorldChunkAnimState` of an id no
  entry has returns garbage, so a drum always needs an animation.
- World colours are animated by the same steps as world vertices, on the same
  ids: level 41's glowing ground (its drums') and what level 12's lamps light.
  A key of the detail list holds two words per colour it changes, the near
  colour then the far one; the near word's top byte is the step from the last
  colour written to this one (the originals' keys list only the colours that
  change). The LOD list's keys are one word a colour, stepped the same way
  (the originals have none in those levels). The builder's `indigo_glow`
  writes both lists, every colour of the mesh's chunks, so what glows from
  near glows from afar.
- A superflame giver (types 227, 142, 241) sets `g_nSpyroSuperflameTimer`
  (frames, one a VSync) on its cast animation's frame 7 (14 for type 241), so
  that animation needs at least that many frames. While the timer runs the
  player glows red (blinking its last 0x78 frames), the flame breath takes
  the superflame's particles, and every flame hit adds `ACTOR_HIT_SUPER`:
  whatever a supercharge breaks (an armored wall, a breakable rock, a metal
  chest) a superflame breaks. The grant also sets the player walking
  (`SPYRO_RQ_SCRIPTED_WALK`): they turn to the giver's placed facing and
  breathe once on their own. A wisp's rescue cutscene and the save menu keep
  the timer; resetting the player (a lost life) or an exit clears it.
  While its `link` 0x34 (a rock thrower) stands it grants nothing. With
  `alert` 0x30 (`circling`) it drops 0x1F4 and circles its path's node 0
  (4, radius 0xBB8, 0x78) until the thrower is gone or cues it (`subMode`
  1), then flies home (2); not circling, the cue walks it along its path
  (3, 0x96) to a new home.
- A checkpoint (type 331 in worlds 1, 4, 5 and 6, 332 in world 2, 333 in
  world 3: each overlay has an arm for one) starts in `CHECKPT_REARM` and arms
  once the player is 0xA00 away (2D), so one placed over the spawn waits for
  the player to leave first. Touched (within 0x380 across, 0x200 up or down of
  its position less `floorOffset`, which is 0), it calls
  `SetSpawnAnchorFromActor`: the spawn becomes its position, `PLAYER_RADIUS`
  up, facing its `rot_z`, and the kill bitmap, gem and rescue counts are
  latched. A lost life (`TriggerRespawnOrGameOver`, `GS_RESPAWN`) reloads the
  level from the disc (`LoadAndStartLevelFromCd`) and puts the player there;
  actors in the latched kill bitmap (collected gems, broken chests) stay gone.
  A wisp statue's touch sets the same anchor. A game over clears it.
- A path walker (type 36, `PathState`) reads only its path (0x0C) and loops
  word (0x10); the original levels put its position in the three words
  before them and its `PathData` (direction -1) right after. It notices the
  player within 0x1800 (2D) and 0x800 up or down of its floor; at a node it
  picks the neighbour whose bearing is farther from the player's, turning
  back at a non-looping path's ends. Any `ACTOR_HIT_BY_SPYRO` drops its
  `drop_kind` (`DROP_TUMBLE_IF_NEAR`) and plays animation 2 out before it
  despawns.
- A path patroller (type 10, `PathState`, 0x34 bytes, its own `PathData`
  right after) reads its path (0x0C) and uses the rest for its run (heading,
  speeds, timers, start delay at 0x30); it ignores the loops word and the
  path's direction, always stepping to node `cur` ± 1 modulo the count (a
  ring), whichever bearing is farther from the player's. It notices the
  player within 0x1400 (2D) and 0x400 up or down; then every waiting actor of
  its `group` (not 0xFF) whose path's `cur` matches its own flees too, after
  a random 6..0x28 frame delay, so a flock shares one path, each its own
  copy. It waits again within 0xC00 of the node. Any `ACTOR_HIT_BY_SPYRO`
  drops its `drop_kind` (`DROP_TUMBLE_IF_NEAR`) and plays animation 3 out
  before it despawns.
- A path guard (type 283, `PathGuardState`, 0x28 bytes, its own `PathData`
  right after) reads its path (0x00), flags (0x04), ring distance (0x08,
  0: its first distance from node 0), heading offset (0x0C, the originals'
  ±0x20: the builder's `turn`), throw timer (0x10: with the player near,
  its first throw waits it out; the originals' 0 or 20, the builder's
  `delay`), hold node (0x14) and partner (0x18, an actor-list index, -1
  none). Unless ringing it walks to node 0 and stands
  there. With `PATHGUARD_F_RING` (1) it circles node 0 opposite its partner
  at the larger of their distances (the original pairs each name the
  other), reading the partner's state each frame: a partner must be a path
  guard. With the player within 0x1000 (2D) and 0x800 up or down it throws
  (animation 1: a split shot, type 38, at once, on frame 2 and on frame 6),
  sets `PATHGUARD_F_HOLD`, walks to the hold node and throws from there
  while the player stays near, ringing again 0x3C frames after. The builder
  makes the hold node the path's last. The split shot gathers over the
  guard (its animation 0), is raised (1), then flies at the player (2) and
  hurts them on reaching them (`SPYRO_EV_HIT_TINT`), splitting into four
  fragments (3). Any `ACTOR_HIT_BY_SPYRO` drops its `drop_kind`
  (`DROP_TUMBLE_IF_NEAR`) and plays animation 2 out before it bursts.
- A swooper (type 230, `SwoopState`, 0x38 bytes) reads its heading (0x04,
  -1: its own facing), home (0x08, where it hovers: the builder's placed
  position), range (0x14, in 1024s; the originals' 0xE..0x18), kind (0x2C:
  -1 a random weave side each dive, 0 / 1 a fixed side, 2 straight at the
  player's height, the originals' -1 in level 22 and 2 in level 21) and
  alert (0x30), a pointer to a word every swooper of a level shares: one
  dives at a time. The original levels put that word after the first
  swooper's state and point every swooper at it, and so does the builder
  (`Kind.shared`). Perched, it holds its home height and dives once the
  player, `drawn`, within range but 0x7D1 away and 0xBB8 up or down, faces
  it (0x19) while it faces them (0x30) and sees the point 1/4 unit in front
  of it, for 0x28 frames running. Its launch (animation 1) holds it still
  until frame 0xB, then it flies (2) 0x226 over the ground (a straight one
  0x12C over the player) up to 0xAA a frame and sets `SPYRO_EV_HIT` within
  0x578 (0x28 of its heading, 0x258 up or down); a hit, passing them, a
  wall, losing sight or leaving range + 0x800 of home sends it home
  (`SWOOP_RETURN`). Any `ACTOR_HIT_BY_SPYRO` drops its `drop_kind`
  (`DROP_TUMBLE_IF_NEAR`), spawns seven pairs of bouncing debris (types 288
  and 289; 289 may play its animation 1) and plays animation 4 out before
  it bursts. The brawler (type 184, level 21) that carries a swooper is
  not supported.
- A singing path walker (type 126, `PathWalkerState`, 0x68 bytes, its
  `PathData` after it) reads its role (0x04), path (0x08), world animation
  id (0x30), song length (0x34, the originals' 0x78..0x1C2) and start node
  (0x40), partner 0x44 (-1) and rider. Its mode doubles as its
  animation (13 of them). Within 0x2000 (2D) it turns (1) to watch (4);
  within 0x1000 it walks (3) its path as a ring (`TweenActorAlongPath`, 16
  frames a leg whatever its length, height kept, starting at node 0 and
  snapping there if it noticed the player within 0x1000), then finishes
  its leg at 0x16 frames and rests (2). Any `ACTOR_HIT_BY_SPYRO` below
  mode 8 plays its struck animation (8); once that ends it resumes its
  world animation and sings (9) for its song length, then 0x50 frames (10)
  and resumes it again: a driven animation with `back` halts at its last
  key, then plays back. A pair (2; `role`) shares one animation (level 54's
  5): struck, a singer resumes it and sings 0x1C2, or, its partner in mode
  6 or more with nothing pending, waits (`resumePending` 0x48) for it to
  halt, then resumes it and sings 0x14A. The first to end sends the other
  `SINGER_CUE_STOP`; the animation halted below step 0x14 jumps to step
  0x1E, and either way resumes. The builder's halts at steps 0, 10 (its
  middle key) and 20, and is at its middle again on step 30. A two-gate
  singer (4, level 50's pair) resumes animation 1, or, that one moving or
  past step 0, 2, and that one again as its song (0x1C2) ends. Not
  supported: the absent role (6: despawns at
  init) and the carried role (3: it rides between the attach points 1 and
  2 of its `rider` and flies when thrown, `rideMode` 1 and 2). No code in
  the host overlays sets `rideMode`: the originals' one carried walker
  (level 54) names actor 0, a big charging ram (type 45), as its rider and
  only rests; struck, it sets the ram's timer (0x48), and back from a throw
  its saved mode (0x40).
- A charging guard (type 137, `ChargingGuardState`, 0x60 bytes, its
  `PathData` after it, then the shared charge lock after the first one's)
  reads its role (0x00, the `stance`), home (0x04, where it stands: the
  importer's, `Kind.home`), sight range (0x14, in 1024s), path (0x18), charge
  lock (0x40, `Kind.shared`: the originals' guards of a level point at one
  word), target (0x48, -1), trample type (0x4C), lurk flag (0x58) and charge
  speed (0x5C, 0: 0x15E). Standing (0) it turns to the player; patrolling
  (1) it walks to random other path nodes (a one-node path would loop for
  good, so the importer refuses it); holding (2) it charges once the player
  is within 0x5DC of node 1 or 2, steering round node 0. The others charge
  (1) with the lock clear, their cooldown run out, the player grounded,
  within 0x320 up or down and in range; within 0xED8 and lined up they ram
  (3), the hit setting `SPYRO_EV_CHARGE_HIT` and a knockback and pulling
  the camera in, then turn about (4: animation 4 plays out, then `rotZ` +
  0x80) and go home (100). Only `ACTOR_HIT_FLAME` or `ACTOR_HIT_SUPER`
  knocks it away (2, `DROP_TUMBLE_IF_NEAR`), then it bursts. Its follow
  role (3; `leader`) walks after its `target`, a gunner, at 0xA0 (0x8C within
  0xFA0, 0xB4 past 0x1770), sighting the player from path node 0, and
  becomes a patroller as it charges. The others:
  the trample type (level 42's: it super-hits gunners and lurkers in its
  way), the lurk flag (removed, its drop scattered, if the player starts
  within 0x2000) and the charge speed (level 40's 0x104).
- An actor's activation `group` (0x43) wakes the whole group:
  `BuildActiveActorList` marks the group of every active actor in a
  0x20-byte table, then adds every actor in that group's list, the archive's
  pickup list `g_pLevelPickupTableEntries[group]`. The original levels
  number their groups 0..n-1, one list each, and so does the builder; a
  group without a list crashes the game.
- A roaming ram (type 466, `RoamingRamState`, 0x48 bytes, its `PathData`
  right after) is the wandering kind (`mode` 0) with no partner, target or
  trigger slot (-1 each), or with a `partner` the path kind
  (`RAMKIND_PATH`), which runs its path (0x78) once the player is within
  0x1800 and on the ground, and then wakes the partner (`subMode` 1). A
  blast (`ACTOR_HIT_BLAST`, a bolt guard's bolt) knocks it away from its
  `target`, the guard, at 0x8C, dropping nothing; its `partner` is then the
  next ram that guard shoots. With a slot, `IsPointInRotatedBox` tests its position against
  `box` (centre, half width and depth, yaw: 2D) while the slot is set; the
  scene's `trap` mesh gives the box its bounds across, unturned.
- A bomb lobber (type 52, `BombLobberState`: timer, knock heading and
  speed, reload) lobs only while `drawn` (on screen) and its timer is out;
  its lob (animation 1) spawns the bomb (type 55) once `nextFrame` reaches 6,
  so that animation needs at least 7 frames. The bomb (`*life` 0x8C frames)
  starts at the lobber's attach point 0, aimed at the player (yaw, and a
  pitch of at most 0x10), moves 0xE0 a frame and bursts on the player
  (`SPYRO_EV_HIT | SPYRO_EV_CHARGE_HIT` within 0x64), on a wall or the
  floor, or on its timer; it has no collision of its own (`hit_radius` 0).
  Only `ACTOR_HIT_FLAME | ACTOR_HIT_SUPER` knocks the lobber away.
- A shepherd (type 271, `ShepherdState`, 0x4C bytes: `path` 0x00, `home`
  0x04, `heading` 0x10 (-1: its own), `post` 0x14, knock words, `partner`
  0x24, `partner2` 0x28, `timer`, `vz` 0x30, `side` 0x34, `done`,
  `doneFlag` 0x3C, `sub` 0x40, `flankTimer`, `range` 0x48 in 1024s; its
  `PathData` after) keeps its post while `SHEPHERD_IDLE`. The lone ones
  (guard 0, loiter 2, level guard 3, watch 9) read only their home, heading
  and timers. A path runner (1) clears `*doneFlag` (a word its group
  shares, which nothing else reads) and sends its group (2) at 0x3800; each
  runs its path (0x8C) and guards. A pair (6) walks its paths (0x48),
  turning and facing each other (animation 0xE) within 0x8FC, and at 0x1000
  takes a side each (`side`), aiming half a metre to the player's left and
  right; a patroller (7, 0x78) chases within 0x1C00 (0x320 up or down).
  Both move only while the player faces them, and go home (100) 0x320 or
  so off their path. A thrower (4) lets a crook (315) go from attach point 0
  on animation 5's frame 0xE, and at 0x3000 sets its partner's mode 2 (a
  guard captain's `CAPTAIN_ROUSE`: it needs 7 frames of animation 9), then
  watches (6). A leaper (5) at `range` of a grounded player above its path's
  point 0 sets its partner's mode 10 (`CAPTAIN_SET_HOME`), leaps (16) onto
  the partner's attach point 0, sets its mode 11 (`CAPTAIN_STALK`) and rides
  (17); the partner knocked, it is thrown (18), its home the path's point 0,
  and chases. A cover (10) throws toward `partner`, and guards within 0x1800;
  either partner in animation 3, it recovers (7) as a watch. Only
  `ACTOR_HIT_CHARGE | ACTOR_HIT_SUPER` knocks it; its knock sets the death
  drop's `CollectibleState.mode`, so the drop must spawn something. Its
  swing (animation 4) ends when `nextFrame` reaches 0x1C; eight of the
  originals' frames carry a 1400 sphere that pins the player.
- A guard captain's ledge posts: 2 does nothing until a leaper's mode 10
  arms it (`step`), then stalks (11, 0x6E) a grounded player within 0x2800
  above its path's point 0, bashing (7) at 0x7D0 and going home past
  0x2000; 5 faces the player until its `subMode` is set (a role 2
  villager's, 0x46 frames into its talk), then is an armed 2.
- A flight level is one by its id alone (`LEVEL_IN_WORLD(id) ==
  LEVEL_FLIGHT_SLOT`, 15..55): `BuildLoadedLevelRuntime` sets
  `g_nFlightLevelActive`, starts the player flying (`SPYRO_ST_FLY`) 0x400
  below the spawn point and spawns no companion, and the HUD counters give way
  to the flight HUD, which is an actor in the level data (type 358,
  `HudState`: the clock's start in ticks, 60 a second, each class's tally icon
  type at 0x74 and tint word at 0x84). It must not be drawn (`cull_radius` 0:
  it has no model, and a drawn actor without one crashes the sprite pass).
  The icons, the time bonuses (345..347, `TINT_GOLD`) and the results' caret
  glyph (321) are simple models the level carries. Targets tally in their
  state's class (`TallyFlightTarget`); a class lights at 8, and all 32 stop
  the clock and fly the player off (`SPYRO_SUB_FLY_RUN`) to the results. The
  clock reaching 0 (`g_nFlightTimeBonus`), a stuck or drowned player end the
  run in `GS_FLIGHT_RESULTS`. Without a clear time (`g_anFlightClearTimes`)
  every ring and target spawns its time bonus at load, which waits at it
  turning to the player until it pays out. A flying player beyond the world's flight bounds
  (`g_anFlightBoundsCenter` / `_Radius`, by world) is steered back toward the
  centre. A ring or target is taken in its plane (state words 0..3: a normal
  0x400 long and the distance term, `PlaneDistanceAbs` under 0x200); the
  builder puts that plane across the actor's facing. A flight chest's and a
  flame target's hits need the player's flame (contact radius 0xA0) to reach
  the model's hit sphere, centred on the model's origin, so those models
  centre themselves there. Flying into a solid actor or world face the
  player climbs over it (`SPYRO_ST_FLY_CLIMB`) or, head on, bonks and falls.
- A cycling flight target (type 162, level 45's overlay only, `CyclerState`,
  0x44 bytes, then its `PathData`s) flies the path at 0x00 with
  `TweenActorAlongPath` (`TWEEN_FLY`, 10 updates a leg; its `legStep` at
  0x40 starts at 0x10, past a leg, so the first update snaps it onto the
  path's current node). When that path wraps, `pathIdx` (0x14) steps on
  (& 3) and the path becomes `paths[pathIdx]` (0x04..0x10) from node 0.
  The originals lay out five `PathData`s, a copy of the one it starts on
  (often mid-route: `cur` nonzero, `pathIdx` 0..3) and the four; the
  builder points 0x00 at the route itself (`paths[0]`, `cur` 0, or the one
  whose points name the target, `cur` there) and repeats fewer routes in
  turn. It banks by its turns (`roll` / `rollVel` 0x20 / 0x24, `rotX`).
  `ACTOR_HIT_FLAME` or `_SUPER` strikes it: it spawns its time bonus
  (`reward` 0x18) collecting, tallies its class (`tally` 0x1C), throws three
  each of types 359..361 (`TumbleState`: they tumble and expire), plays voice 0 and
  its struck animation (1), then spent (2); meanwhile
  `DriveActorTrackedMove` knocks it on (`moveSpeed` 0x15E along a heading
  between the player's and away from them, `zSpeed` 0xC8, gravity 0xC)
  until it lands on the ground below, where it spawns a splash (type 400,
  gone once its animation ends) and despawns. With no ground below it would
  fall for good.
- A bobbing flight target (type 163, level 55's overlay only, `BobberState`,
  0x24 bytes: `reward` 0x00, `tally` 0x04, `phase` 0x08, its home point
  0x0C..0x14 (the originals' and the builder's: where it stands), then the
  knock's `zSpeed`, `heading` and `moveSpeed`) sets its height each update
  to `baseZ` (0x14) + 0x800 + cos(`phase`) / 2: from its home's height to
  0x1000 above, `phase` stepping by the frame step through 0x1E0 (8 s),
  starting at the top (so its first update lifts it 0x1000). Only
  `ACTOR_HIT_FLAME` strikes it (a superflame adds it): it tallies, spawns its
  time bonus collecting, spawns type 232 (`SpinRunState`, 0x10 bytes: from
  0x400 above it, `rotZ` turning 8 an update, `DriveActorTrackedMove` with
  `zSpeed` 0xC8 along the knock's heading until it lands or 0x78 ticks
  pass), and plays voice 0 and its struck animation (1), then spent (2),
  facing the player; meanwhile it is knocked (`moveSpeed` 0x15E, `zSpeed`
  0x64, gravity 0xC) until it lands, where it splashes (type 400) and
  despawns, falling for good with no ground below. While active it loops
  voice 0. It updates only near the player (`update_dist` 16, as the
  originals'), so one far off holds its height.
- A banking flight target (type 308, the overlays of levels 15, 35 and 45,
  `RollerState`, 0x34 bytes, then its `PathData`: `path` 0x00, `reward`
  0x04, `tally` 0x08, `roll` / `rollVel` 0x0C / 0x10, the knock's `zSpeed`,
  `heading` and `moveSpeed` 0x14..0x1C, `legVec` 0x20, `legStep` 0x2C,
  `ready` 0x30) first sets its path's `cur` to the point nearest it across
  (`ApproxDist2D`, if any is within 30000) and `ready`; with `legStep` 0x10,
  past a leg (as the originals'), that update snaps it onto that point. It
  flies on with `TweenActorAlongPath`, wrapping round: on levels 15 and 45
  `TWEEN_FLY`, 0xC updates a leg; on level 35 0x16 updates a leg without
  it, the legs' height dropped, so it holds the height it starts at. It
  banks by its turns (`roll` springs toward the yaw change, clamped to
  0x200, `rotX` = `roll` >> 4). `ACTOR_HIT_FLAME` or `_SUPER` strikes it
  while flying: it spawns its time bonus collecting, tallies, is knocked
  (`moveSpeed` 0x15E along the heading from the player bent 0x28 toward
  their yaw, `zSpeed` 0, drag and gravity 0xC), throws three each of
  types 481..483 (`EmberState`: from it at random, with a share of the
  player's velocity, falling and tumbling 0x31..0x40 ticks, shedding
  sparks, then a burst of streaks; gone at once if not drawn), plays voice
  0 and its struck animation (1), then flee (2), until it lands, where it
  splashes (type 400) and despawns, falling for good with no ground below.
  The originals' `update_dist` is 16 on level 15 and 255 elsewhere; the
  builder's is 255.
- Trigger lift ground (type 1) only raises the lift event: the lift state
  moves the player only with a scripted actor (a whirlwind or an exit sets
  one each frame), and no code reads the region's data. A ground latch
  (type 2) sets its own data word, which nothing reads either.
- `pete` is shared by every level on the disc, so the player's skin must sit at the
  same VRAM spot in each: the builder packs the engine's textures first.

**Textures and samples**

- Every particle (an emit record) draws with `g_apEmitTextureTable[effect id]`,
  64 entries the bundle's emit-texture section fills. A missing one reads its
  frame from address 0, and the whirlwind's plume then crashes the native
  build, so the builder gives every id the `particle` engine texture. A frame
  is the whole 32 x 32 rectangle on a plain tpage (a world record keeps only
  its top row, `v1 = v0`), and some effects draw unblended, so the particle
  texture's black is transparent (texel colour 0x0000).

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
- Every actor in the archive needs its model in the level's data, and so does
  every actor the engine spawns: the companion (type 120) in every level,
  and a death drop's roll (companion food, a butterfly, a 1-up), so the builder
  adds those models (`actor_kinds.ENGINE_MODELS`) to every level.
- `GetActorAttachPoint(actor, k)` reads vertex k of the actor's current
  frame (an egg thief holds its egg at 0): a model asset's `attach` empties
  lead its vertex lists.
- The player's animations may all live in `pete`: `InstallSpyroAnimStream` keeps
  the resident ones (headers above the work-area top) and installs the
  level's stream over the rest, and an empty stream is fine.
