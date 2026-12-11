"""conventions: the schema, the README tables generated from it."""

import pytest

from indigo import assets, conventions


def test_readme_tables_are_current() -> None:
    text = (assets.root() / "README.md").read_text()
    assert conventions.update_readme(text) == text, "assets/README.md is stale: run `indigo docs`"


def test_update_readme_needs_every_table() -> None:
    with pytest.raises(ValueError, match="no markers"):
        conventions.update_readme(
            "<!-- BEGIN conventions:scene -->\n<!-- END conventions:scene -->"
        )


def test_keys_are_unique_per_scope() -> None:
    for scope in conventions.SCOPES:
        keys = [p.key for p in conventions.by_scope(scope)]
        if scope == conventions.ACTOR:
            keys += list(conventions.FIELDS)
        assert len(keys) == len(set(keys)), scope


def test_role_by_name() -> None:
    role = conventions.role_by_name
    assert role("Spawn.001", mesh=False) == "spawn" and role("Gem_5", mesh=False) == "gem"
    assert role("Enemy", mesh=False) == "point" and role("Floor", mesh=True) is None
    assert role("Pool-nocol", mesh=True) == "render" and role("Wall_col", mesh=True) == "collision"


def test_hazard_data_check() -> None:
    check = conventions.GROUNDS["hazard"].check
    assert check is not None
    assert check([0, 0]) is None and check([1, 2]) is None
    assert check([0]) and check([0, 3])
