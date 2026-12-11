"""The ``indigo`` command line."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from indigo import config

app = typer.Typer(
    help="Original assets for the open-spyro engine: levels, models and their discs.",
    no_args_is_help=True,
)


@app.callback()
def inputs(
    exe: Annotated[
        Path | None, typer.Option(help="the open-spyro EXE, SCUS_942.28 (emulator discs)")
    ] = None,
    overlays: Annotated[
        Path | None, typer.Option(help="overlay .ovl directory (emulator discs)")
    ] = None,
    native: Annotated[Path | None, typer.Option(help="native game binary")] = None,
) -> None:
    """Inputs not given here come from INDIGO_<NAME> or indigo.toml (see indigo.example.toml)."""
    for name, path in [
        ("exe", exe),
        ("overlays", overlays),
        ("native", native),
    ]:
        config.give(name, path)


@app.command("disc")
def disc_cmd(
    scenarios: Annotated[
        list[str] | None, typer.Argument(help="scenario levels (default: all)")
    ] = None,
    blank: Annotated[
        bool,
        typer.Option("--blank", help="blank discs even when exe and overlays are set"),
    ] = False,
) -> None:
    """Build each scenario's disc (build/disc/<scenario>/synthetic.cue): blank (assets
    only, for the native build), or for emulators when exe and overlays are set."""
    from indigo import scenario

    emulator = scenario.emulator_inputs(blank)
    for name in scenarios or list(scenario.scenarios_or_exit()):
        cue = scenario.build_disc(name, emulator, scenario.out_root() / name)
        print(f"indigo disc: {cue}")


@app.command("fill")
def fill_cmd(
    cues: Annotated[list[Path], typer.Argument(help="blank discs (.cue) to fill, in place")],
) -> None:
    """Rebuild blank discs as emulator discs, with your open-spyro EXE and overlays."""
    from indigo import config, iso, scenario
    from indigo.binio import FormatError

    exe = scenario.exe_bytes(config.resolve("exe"))
    overlays = config.resolve("overlays")
    for cue in cues:
        try:
            iso.fill(cue, exe, lambda index: scenario.overlay_bytes(overlays, index))
        except FormatError as e:
            raise SystemExit(f"indigo fill: {e}") from e
        print(f"indigo fill: {cue}")


@app.command("check")
def check_cmd(
    scenarios: Annotated[
        list[str] | None, typer.Argument(help="scenario levels (default: all)")
    ] = None,
) -> None:
    """Build each scenario's blank disc and play it headless; fail unless it plays."""
    from indigo import scenario

    scenario.check(scenarios or [])


@app.command("docs")
def docs_cmd(
    check: Annotated[
        bool, typer.Option("--check", help="only report whether the tables are up to date")
    ] = False,
) -> None:
    """Regenerate assets/README.md's reference tables from src/indigo/conventions.py."""
    from indigo import assets, conventions

    readme = assets.root() / "README.md"
    text = readme.read_text()
    new = conventions.update_readme(text)
    if new == text:
        print(f"indigo docs: {readme} is up to date")
    elif check:
        raise SystemExit(f"indigo docs: {readme} is stale: run `indigo docs`")
    else:
        readme.write_text(new)
        print(f"indigo docs: updated {readme}")


@app.command("edit")
def edit_cmd(
    level: Annotated[
        str, typer.Argument(help="asset level name, or a directory / .gltf (e.g. a model asset)")
    ],
) -> None:
    """Open an asset in Blender, with an "Export to indigo" operator (new level: a stub)."""
    from indigo import workflow

    workflow.edit(level)


@app.command("play", context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def play_cmd(
    ctx: typer.Context,
    level: Annotated[str, typer.Argument(help="asset level (assets/levels/<name>) or dir")],
    watch: Annotated[
        bool, typer.Option("--watch", help="rebuild and relaunch when the level's files change")
    ] = False,
) -> None:
    """Build an asset level's disc and play it in the native build (extra args go to it)."""
    from indigo import workflow

    workflow.play(level, watch, list(ctx.args))


if __name__ == "__main__":
    app()
