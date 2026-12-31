"""What a world level has to find: the wisps, gems and eggs in it, counted against
what the game holds each level to (``game.LEVEL_TOTALS``).

The HUD and the inventory show a level's finds beside those totals, and the game's
goals are sums of them: the last ones take every gem, wisp and egg there is.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import NamedTuple

from indigo import actor_kinds, game
from indigo.archive import Actor
from indigo.builder import GEM_TYPES

GEM_WORTH = {type_: value for value, type_ in GEM_TYPES.items()}
DROP_NONE = 0xFF  # DROP_GEM_ROLL: companion food, a butterfly or a 1-up, whichever is drawn
DROP_TYPE = 0x7F  # the actor type in drop_kind


class Finds(NamedTuple):
    wisps: int
    gems: int
    eggs: int


def total(level_id: int) -> Finds:
    """What the game counts level ``level_id``'s finds against."""
    return Finds(*game.LEVEL_TOTALS[level_id])


def count(level_id: int, actors: Iterable[Actor]) -> Finds:
    """What ``actors`` hold in all: gems lying about, dropped by what breaks or falls
    and paid for a flight's targets."""
    wisps = gems = eggs = 0
    targets: dict[int, int] = {}  # a flight's, by type
    for a in actors:
        drop = a.bytes_.get("drop_kind", DROP_NONE)
        wisps += a.type == actor_kinds.WISP_STATUE
        eggs += a.type == actor_kinds.EGG_THIEF and (drop & DROP_TYPE) == actor_kinds.DRAGON_EGG
        gems += GEM_WORTH.get(a.type, 0)
        gems += GEM_WORTH.get(drop & DROP_TYPE, 0) if drop != DROP_NONE else 0
        kind = actor_kinds.KINDS.get(a.type)
        if kind is not None and kind.tally is not None:
            targets[a.type] = targets.get(a.type, 0) + 1
    if level_id in game.FLIGHT_LEVELS:
        full = sum(n == actor_kinds.FLIGHT_CLASS_TARGETS for n in targets.values())
        gems += game.FLIGHT_BONUS * (full + (full == actor_kinds.FLIGHT_CLASSES))
    return Finds(wisps, gems, eggs)


def problems(level_id: int, found: Finds) -> list[str]:
    """How ``found`` differs from the level's total (empty: it does not)."""
    return [
        f"level {level_id} holds {have} {what}, {abs(want - have)} "
        f"{'short of' if have < want else 'over'} its {want}"
        for what, have, want in zip(Finds._fields, found, total(level_id), strict=True)
        if have != want
    ]


def table(finds: Mapping[int, Finds]) -> str:
    """Each level's finds beside its totals, a ``!`` by what differs, and the sums."""
    rows = [["level", *Finds._fields]]
    sums = [(0, 0)] * len(Finds._fields)
    for k, found in sorted(finds.items()):
        pairs = list(zip(found, total(k), strict=True))
        rows.append([str(k), *(f"{a}/{b}{'' if a == b else '!'}" for a, b in pairs)])
        sums = [(s + a, t + b) for (s, t), (a, b) in zip(sums, pairs, strict=True)]
    rows.append(["all", *(f"{a}/{b}{'' if a == b else '!'}" for a, b in sums)])
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    return "\n".join("  ".join(v.rjust(w) for v, w in zip(r, widths, strict=True)) for r in rows)
