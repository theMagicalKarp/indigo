"""The budget report."""

from indigo import budget, level
from indigo.scenarios import registry


def test_a_level_within_its_limits_has_no_mark() -> None:
    built = registry()["arena"].build().build()
    use = budget.used(built, level.encode(built.slot))
    assert set(use) == set(budget.LIMITS)
    assert use["actors"] == len(built.slot.archive.actors) and 0 < use["RAM KiB"] < 400
    assert budget.over(use) == []
    past = {**use, "chunks": 256}
    assert budget.over(past) == ["chunks"]
    head, limit, row = budget.table({10: past}).splitlines()
    assert head.split()[0] == "level" and limit.split()[1] == "255"
    assert row.split()[:2] == ["10", "256!"]
