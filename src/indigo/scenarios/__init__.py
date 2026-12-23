"""Scenario levels: builder scripts the synthetic disc carries (``indigo disc``).

Each module defines ``SCENARIO``: how to build its level, the input script
``indigo check`` plays on it and what the run must end with. Asset-backed
levels (``assets/levels/<name>/``: a glTF scene and ``scenario.toml``,
``scenarios.data``) sit beside them under their directory's name.
``registry()`` names them all (read on first use, so a broken
``scenario.toml`` only stops the commands that need every level).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from indigo import run
from indigo.builder import Level
from indigo.ending import Ending

# Extra pass conditions: the finished run -> problems (empty = pass).
Check = Callable[[run.RunResult], list[str]]


@dataclass
class Scenario:
    build: Callable[[], Level]
    what: str  # one line for the docs / report
    script: run.Script | None = None  # None: run.SCRIPT
    frames: int = run.FRAMES
    # The player's centre height at the end (or a function giving it); None: the spawn point's
    end_z: int | Callable[[], int] | None = None
    check: Check | None = None
    # more levels the disc carries (each with its host overlay), e.g. a portal's
    # destination; the run boots into ``build``'s level
    more_levels: list[Callable[[], Level]] = field(default_factory=list)
    ending: Callable[[], Ending] | None = None  # what the warlord or the vault ends on
    source: Path | None = None  # an asset-backed scenario's directory
    linked: list[Path] = field(default_factory=list)  # its ``more_levels``' directories

    def end_height(self, spawn_z: int) -> int:
        if self.end_z is None:
            return spawn_z
        return self.end_z if isinstance(self.end_z, int) else self.end_z()


@cache
def registry() -> dict[str, Scenario]:
    from indigo import assets
    from indigo.binio import expect
    from indigo.scenarios import (
        data,
        enemy,
        gems,
        ground,
        lift,
        portal,
        slopes,
        testbed0,
        vis,
        walls,
    )

    out = {
        "testbed0": testbed0.SCENARIO,
        "slopes": slopes.SCENARIO,
        "walls": walls.SCENARIO,
        "gems": gems.SCENARIO,
        "ground": ground.SCENARIO,
        "enemy": enemy.SCENARIO,
        "vis": vis.SCENARIO,
        "portal": portal.SCENARIO,
        "lift": lift.SCENARIO,
    }
    for toml in sorted(assets.root().glob("levels/*/scenario.toml")):
        name = toml.parent.name
        expect(name not in out, f"asset level {name!r} clashes with a Python scenario")
        out[name] = data.load(toml.parent)
    return out
