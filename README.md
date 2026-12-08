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
| `exe`: `SCUS_942.28` | every disc | [open-spyro](https://github.com/theMagicalKarp/open-spyro) `make build` |
| `overlays`: `<name>.ovl` directory | every disc | open-spyro `make build` |
| `native`: native game binary | `check`, `play` | open-spyro `make native` |

Set each with a command-line option (`indigo --exe ... check`), an
`INDIGO_<NAME>` environment variable, or `indigo.toml`.

## Use

```sh
mise disc                # build every scenario's disc and play it headless
mise play playground     # play an asset level, rebuilt on every save
mise blender playground  # open it in Blender
```

### Blank discs

CI and releases publish **blank discs**: each scenario's disc with zeros where
open-spyro's EXE and overlays go, so they carry no game code. Download one
(the CI run's `indigo-discs` artifact, or a release's zip) and fill it with
your own build:

```sh
indigo --exe ... --overlays ... fill arena/synthetic.cue
```

`mise blank` builds them locally (`indigo disc --blank`).

- `assets/README.md`: authoring levels and models.
- `docs/synthetic-disc.md`: the formats, builder, importer and scenarios.

## Development

```sh
mise check    # lint + typecheck + test, as CI runs it
mise format   # apply formatting and lint fixes
mise build    # wheel and sdist into dist/
```

`mise tasks` lists everything. The `indigo` CLI works directly too: `uv run indigo --help`.

`src/indigo/game.py` holds the few facts about the engine's EXE indigo needs
(RAM addresses, state and animation names, the WAD's slots).

## License

Code is [MIT](LICENSE). Assets under `assets/` are [CC0 1.0](assets/LICENSE).

## Legal

indigo is an unofficial, fan-made project. It is **not affiliated with,
authorized, sponsored, or endorsed by** the owners of the _Spyro the Dragon_
trademarks and copyrights, which belong to their respective owners.

Every asset in this repository is original, made for it. indigo never reads
or redistributes original game data: discs it builds contain only these
assets plus the EXE and overlays you build yourself from open-spyro. Treat
those discs as local build products, not releases. The published blank discs
contain only indigo's data, with zeros in place of the EXE and overlays.
