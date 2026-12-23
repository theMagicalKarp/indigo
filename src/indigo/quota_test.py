"""What a world level has to find."""

import pytest

from indigo import actor_kinds, game, quota, world
from indigo.archive import Actor
from indigo.binio import FormatError
from indigo.builder import LEVEL_IDS
from indigo.quota import Finds

GEM_10, GEM_25 = 86, 87


def _actor(type_: int, **fields: int) -> Actor:
    return Actor(type_, (0, 0, 0), 0, bytes_=fields)


def test_the_levels_totals_are_the_games() -> None:
    assert set(game.LEVEL_TOTALS) == LEVEL_IDS
    sums = [sum(t[c] for t in game.LEVEL_TOTALS.values()) for c in range(3)]
    assert sums == [80, 14000, 12]


def test_what_lies_about_and_what_is_dropped_count() -> None:
    actors = [
        _actor(actor_kinds.WISP_STATUE),
        _actor(GEM_25),
        _actor(actor_kinds.EGG_THIEF, drop_kind=actor_kinds.DRAGON_EGG),
        _actor(actor_kinds.GEM_HOLDER, drop_kind=GEM_10),
        _actor(actor_kinds.GEM_HOLDER, drop_kind=quota.DROP_NONE),
        _actor(actor_kinds.GEM_HOLDER, drop_kind=16),  # a butterfly
    ]
    assert quota.count(11, actors) == Finds(1, 35, 1)


def test_a_flight_pays_for_full_classes_only() -> None:
    kinds = [
        actor_kinds.FLIGHT_TARGET,
        actor_kinds.FLIGHT_CHEST,
        actor_kinds.BANKING_FLIGHT_TARGET,
        actor_kinds.CAR_TARGET,
    ]
    full = [_actor(t) for t in kinds for _ in range(actor_kinds.FLIGHT_CLASS_TARGETS)]
    assert quota.count(15, full).gems == quota.total(15).gems == 300
    assert quota.count(15, full[1:]).gems == 180


def test_a_level_must_hold_its_totals_exactly() -> None:
    assert quota.problems(12, Finds(3, 100, 0)) == []
    assert quota.problems(12, Finds(2, 115, 0)) == [
        "level 12 holds 2 wisps, 1 short of its 3",
        "level 12 holds 115 gems, 15 over its 100",
    ]
    head, row, sums = quota.table({12: Finds(3, 115, 0)}).splitlines()
    assert head.split() == ["level", "wisps", "gems", "eggs"]
    assert row.split() == ["12", "3/3", "115/100!", "0/0"] and sums.split()[0] == "all"


@pytest.mark.parametrize("level_id", range(10, 16))
def test_world_1_is_complete(level_id: int) -> None:
    w = world.load()
    assert 1 in w.complete
    world.check_quotas(w, {level_id: world.import_place(level_id, w.levels[level_id])})


def test_only_a_complete_world_is_held_to_its_totals() -> None:
    w = world.load()
    lvl = world.import_place(12, w.levels[12])
    lvl.actors = [a for a in lvl.actors if a.type != actor_kinds.WISP_STATUE]
    with pytest.raises(FormatError, match="level 12 holds 0 wisps, 3 short of its 3"):
        world.check_quotas(w, {12: lvl})
    w.complete = []
    world.check_quotas(w, {12: lvl})
