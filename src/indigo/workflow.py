"""``indigo edit`` / ``indigo play``: the edit loop for an asset level.

``edit`` opens the level's glTF in Blender with an "Export to indigo"
operator that writes it back with the right settings (``blender/edit.py``);
a level that does not exist yet starts from a ground plane and a spawn point.
``play`` builds the level's disc and runs it in the native build, windowed,
from the spawn point; ``--watch`` rebuilds and relaunches whenever a file of
the level (or an engine texture) changes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from indigo import areas, assets, config, gltf, run, scenario
from indigo.binio import FormatError
from indigo.scenarios import data

BLENDER_APP = Path("/Applications/Blender.app/Contents/MacOS/Blender")
EDIT_SCRIPT = Path(__file__).parent / "blender/edit.py"
POLL_S = 0.5
SPYRO_CONFIG = "spyro.toml"  # open-spyro's settings for play, at the repo root (gitignored)
SPYRO_EXAMPLE = "spyro.example.toml"  # the committed defaults it starts from


def level_dir(level: str) -> Path:
    """A level name (``assets/levels/<name>``) or a directory."""
    p = Path(level)
    return p.resolve() if p.is_dir() or os.sep in level else assets.level_dir(level)


def blender() -> str:
    """Blender's executable: ``$BLENDER``, ``blender`` on PATH or the macOS app."""
    found = os.environ.get("BLENDER") or shutil.which("blender")
    if found:
        return found
    if BLENDER_APP.is_file():
        return str(BLENDER_APP)
    sys.exit("indigo edit: Blender not found (install it, or set BLENDER=/path/to/blender)")


def scene_file(target: str) -> Path:
    """The glTF ``indigo edit`` opens: a .gltf path, a directory's one .gltf
    (``level.gltf`` when it has none yet) or a level name."""
    p = Path(target)
    if p.suffix == ".gltf":
        return p.resolve()
    d = level_dir(target)
    found = sorted(d.glob("*.gltf")) if d.is_dir() else []
    if len(found) > 1:
        sys.exit(f"indigo edit: {d} holds several .gltf files; name one")
    return found[0] if found else d / "level.gltf"


def edit(level: str) -> None:
    scene = scene_file(level)
    d = scene.parent
    if not scene.is_file():
        print(f"indigo edit: {scene} does not exist yet: starting a new level")
        d.mkdir(parents=True, exist_ok=True)
        toml = d / "scenario.toml"
        if not toml.is_file():
            toml.write_text(f'what = "{d.name}"\n')
    schema = write_schema()
    subprocess.run(
        [blender(), "--python", str(EDIT_SCRIPT), "--", str(scene), "--schema", str(schema)],
        check=False,
    )


def write_schema() -> Path:
    """``conventions.schema()`` as JSON for the Blender add-on (``build/edit/``)."""
    from indigo import conventions

    path = config.build_dir() / "edit/schema.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(conventions.schema(), indent=1))
    return path


def _build(d: Path, out: Path) -> tuple[Path, int] | None:
    """The level's disc (.cue) and level id, or None (reported) if it does
    not build."""
    try:
        sc = data.load(d)
        cue = scenario.write_disc(d.name, sc, None, out)
    except FormatError as e:
        print(f"indigo play: {d.name} does not build: {e}", flush=True)
        return None
    return cue, json.loads((out / "scenario.json").read_text())["level_id"]


def spyro_config() -> Path:
    """The local ``spyro.toml``, first copied from ``spyro.example.toml`` if missing."""
    path = config.root() / SPYRO_CONFIG
    if not path.is_file():
        shutil.copyfile(config.root() / SPYRO_EXAMPLE, path)
        print(f"indigo play: created {path} from {SPYRO_EXAMPLE}", flush=True)
    return path


def launch(cue: Path, level_id: int, args: list[str]) -> subprocess.Popen:
    cmd = [str(run.binary()), "--config", str(spyro_config()), "--disc", str(cue),
           "--set", f"debug.start.level={level_id}", "--set", "debug.start.direct=true",
           *args]  # fmt: skip
    return subprocess.Popen(cmd)


def _stamp(dirs: list[Path]) -> dict[Path, float]:
    out = {}
    for d in dirs:
        for f in d.rglob("*"):
            try:
                if f.is_file():
                    out[f] = f.stat().st_mtime
            except FileNotFoundError:  # a temporary file (Blender's save) went away
                pass
    return out


def _watched(d: Path) -> list[Path]:
    """The level's folder, its linked destinations', those of the scenes they include
    as areas, its ending's and the shared textures."""
    try:
        linked = data.load(d).linked
    except FormatError:
        linked = []
    try:
        finale = data.ending_dir(d, data.read(d))
    except FormatError:
        finale = None
    out = [d, *linked, *([finale] if finale else [])]
    for level in (d, *linked):
        try:
            names = areas.scene_names(gltf.load(level / "level.gltf"))
        except FormatError:  # half-written or broken: its next save rebuilds
            names = []
        out += [assets.level_dir(name) for name in names]
    return list(dict.fromkeys([*out, assets.root() / "textures"]))


def _restamp(seen: dict[Path, float], before: list[Path], now: list[Path]) -> dict[Path, float]:
    """``seen`` for the directories watched ``now``: only those not watched
    ``before`` are read, so a file saved during a build still counts as changed."""
    kept = {f: t for f, t in seen.items() if any(f.is_relative_to(d) for d in now)}
    return _stamp([d for d in now if d not in before]) | kept


def play(level: str, watch: bool, args: list[str]) -> None:
    d = level_dir(level)
    if not (d / "level.gltf").is_file():
        sys.exit(f"indigo play: no {d / 'level.gltf'} (create it with `indigo edit`)")
    if not run.binary().is_file():
        sys.exit(f"indigo play: {run.binary()} missing (set the native input: see indigo.config)")
    out = config.build_dir() / "play" / d.name
    built = _build(d, out)
    if not watch:
        if built is None:
            sys.exit(1)
        sys.exit(launch(*built, args).wait())
    watched = _watched(d)
    proc = launch(*built, args) if built else None
    seen = _stamp(watched)
    print(f"indigo play: watching {d} (Ctrl-C to stop)", flush=True)
    try:
        while True:
            time.sleep(POLL_S)
            now = _stamp(watched)
            if now == seen:
                continue
            time.sleep(POLL_S)  # let the exporter finish writing
            seen = _stamp(watched)
            print("indigo play: changed, rebuilding", flush=True)
            if proc and proc.poll() is None:
                proc.terminate()
                proc.wait()
            built = _build(d, out)
            proc = launch(*built, args) if built else None
            before, watched = watched, _watched(d)  # scenario.toml may have changed them
            seen = _restamp(seen, before, watched)
    except KeyboardInterrupt:
        if proc and proc.poll() is None:
            proc.terminate()
