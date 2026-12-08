"""The built-in scenario levels."""

from indigo import level, pete
from indigo.scenarios import registry


def test_every_scenario_builds() -> None:
    for sc in registry().values():
        built = sc.build().build()
        level.encode(built.slot)
        pete.encode(built.pete)


def test_arena_asset_imports_and_builds() -> None:
    lvl = registry()["arena"].build()
    assert len(lvl.movers) == 2 and len(lvl.triggers) == 1
    gems = [a for a in lvl.actors if a.type in (83, 85, 87)]
    assert len(gems) == 3
    (enemy,) = [a for a in lvl.actors if a.type == 114]
    assert 114 in lvl.models and enemy.bytes_["render_list"] == 0x20
    slot = level.decode(level.encode(lvl.build().slot))
    assert sorted(slot.archive.anims) == ["collision_morphs", "detail_verts", "lod_verts"]
