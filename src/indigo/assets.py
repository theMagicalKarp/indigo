"""The editable synthetic-disc assets under ``assets/`` (repo root).

Levels, models and engine textures are committed glTF / PNG / TOML files
(``assets/README.md``); code finds them through ``root()``.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from indigo.binio import FormatError


@cache
def root() -> Path:
    """``assets``: the first ancestor of this file that holds it."""
    for d in Path(__file__).resolve().parents:
        if (d / "assets").is_dir():
            return d / "assets"
    raise FormatError(f"no assets directory above {Path(__file__).parent}")


def level_dir(name: str) -> Path:
    return root() / "levels" / name
