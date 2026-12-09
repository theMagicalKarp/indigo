"""Where indigo finds its inputs, and where it writes.

indigo plays its discs in open-spyro's native build, which carries the game's
code and data (the ``native`` input). Emulator discs also need open-spyro's EXE
and overlays (``exe``, ``overlays``). None of those live here. Each input
resolves, first match wins, from:

1. the command-line option (``--exe``, ``--overlays``, ...);
2. an environment variable (``INDIGO_EXE``, ``INDIGO_OVERLAYS``,
   ``INDIGO_NATIVE``);
3. ``indigo.toml`` at the repo root, with the same names as keys. Relative
   paths are relative to the file.
"""

from __future__ import annotations

import os
import sys
import tomllib
from functools import cache
from pathlib import Path

CONFIG = "indigo.toml"
_given: dict[str, Path] = {}

_HELP = {
    "exe": "the open-spyro EXE, SCUS_942.28",
    "overlays": "a directory of overlay .ovl files",
    "native": "the native game binary",
}


@cache
def root() -> Path:
    """The indigo checkout: the first ancestor holding ``pyproject.toml`` and ``assets/``."""
    for d in Path(__file__).resolve().parents:
        if (d / "pyproject.toml").is_file() and (d / "assets").is_dir():
            return d
    sys.exit(f"indigo: no checkout (pyproject.toml + assets/) above {Path(__file__).parent}")


def build_dir() -> Path:
    """Everything indigo writes (gitignored)."""
    return root() / "build"


@cache
def _file() -> tuple[Path, dict]:
    path = root() / CONFIG
    if not path.is_file():
        return path, {}
    try:
        return path, tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        sys.exit(f"indigo: {path}: {e}")


def give(name: str, path: Path | None) -> None:
    """Record a command-line option's path for input ``name`` (None: not given)."""
    if path is not None:
        _given[name] = path


def optional(name: str) -> Path | None:
    """The path for input ``name`` (see the module doc), or None if it is not set."""
    given = _given.get(name)
    if given is not None:
        return given
    env = os.environ.get(f"INDIGO_{name.upper()}")
    if env:
        return Path(env)
    path, cfg = _file()
    if name in cfg:
        return (path.parent / cfg[name]).resolve()
    return None


def resolve(name: str) -> Path:
    """The path for input ``name`` (see the module doc); exits naming every way to set it."""
    found = optional(name)
    if found is not None:
        return found
    path, _ = _file()
    flag = f"--{name}"
    sys.exit(
        f"indigo: no {_HELP[name]}. Pass {flag}, set INDIGO_{name.upper()}, "
        f'or set {name} = "..." in {path}'
    )
