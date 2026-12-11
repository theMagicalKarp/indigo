# indigo

Original, runnable assets for the
[open-spyro](https://github.com/theMagicalKarp/open-spyro) engine. Levels, the
player character and models are glTF files you edit in Blender; indigo encodes
them into the engine's WAD formats, writes a bootable `.cue/.bin` and plays it
headless to check the level works. No original game data is used, read or
committed.

## Setup

Tooling is pinned in `mise.toml`; install [mise](https://mise.jdx.dev), then:

```sh
mise install && mise setup
cp indigo.example.toml indigo.toml   # then point it at your inputs
```

indigo does not build the game itself. It needs:

| Input | Used by | Where to get it |
| --- | --- | --- |
| `native`: native game binary | `check`, `play` | [open-spyro](https://github.com/theMagicalKarp/open-spyro) `make native` |
| `exe`: `SCUS_942.28` | emulator discs only | open-spyro `make build` |
| `overlays`: `<name>.ovl` directory | emulator discs only | open-spyro `make build` |

Set each with a command-line option (`indigo --exe ... check`), an
`INDIGO_<NAME>` environment variable, or `indigo.toml`.

## Use

```sh
mise disc                # build every scenario's disc and play it headless
mise play playground     # play an asset level, rebuilt on every save
mise blender playground  # open it in Blender
```

### Blank discs

indigo's discs are **blank**: each scenario's assets and no game code (no
EXE, empty overlay slots). open-spyro's native build carries the game's code
and data, so it plays one as is. CI and releases publish them; download one
(the CI run's `indigo-discs` artifact, or a release's zip) and run it,
starting in its `scenario.json`'s `level_id`:

```sh
spyro --disc arena/synthetic.cue --set debug.start.direct=true --set debug.start.level=10
```

`mise blank` builds them locally (`indigo disc --blank`). For an emulator
(DuckStation, hardware), rebuild one with your own open-spyro EXE and
overlays, laid out for their sizes:

```sh
indigo --exe ... --overlays ... fill arena/synthetic.cue
```

- `assets/README.md`: authoring levels and models.
- `docs/synthetic-disc.md`: the formats, builder, importer and scenarios.

## Development

```sh
mise check    # lint + typecheck + test, as CI runs it
mise format   # apply formatting and lint fixes
mise build    # wheel and sdist into dist/
mise docs     # regenerate assets/README.md's tables from conventions.py
```

`mise tasks` lists everything. The `indigo` CLI works directly too: `uv run indigo --help`.

`src/indigo/game.py` holds the few facts about the engine indigo needs
(RAM addresses, state and animation names, the WAD's slots).

## License

Code is [MIT](LICENSE). Assets under `assets/` are [CC0 1.0](assets/LICENSE).

## Legal

indigo is an unofficial, fan-made project. It is **not affiliated with,
authorized, sponsored, or endorsed by** the owners of the _Spyro the Dragon_
trademarks and copyrights, which belong to their respective owners.

Every asset in this repository is original, made for it. indigo never reads
or redistributes original game data: blank discs contain only these assets,
and emulator discs add the EXE and overlays you build yourself from
open-spyro. Treat emulator discs as local build products, not releases. The
published blank discs contain only indigo's data.
