"""The built-in scenario levels."""

from dataclasses import replace
from pathlib import Path

import pytest

from indigo import game, level, pete, scenario
from indigo.binio import FormatError
from indigo.run import Probe, RunResult
from indigo.scenarios import registry


@pytest.mark.parametrize("name", list(registry()))
def test_every_scenario_builds(name: str) -> None:
    built = registry()[name].build().build()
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


def test_core_loop_assets_build() -> None:
    hub, meadow = registry()["hub"], registry()["meadow"]
    assert [d.name for d in hub.linked] == ["meadow"] and len(hub.build().portals) == 1
    lvl = meadow.build()
    types = {a.type for a in lvl.actors}
    assert {9, 15, 33, 113} <= types
    (dest,) = meadow.more_levels
    assert dest().sky_dome  # a level transition needs the arriving level's sky chunks
    assert lvl.sky_dome and hub.build().sky_dome  # the same booted directly


def test_an_exit_needs_its_hub_on_the_disc(tmp_path: Path) -> None:
    sc = replace(registry()["meadow"], more_levels=[])
    with pytest.raises(FormatError, match="returns to level 10, which the disc does not carry"):
        scenario.write_disc("meadow", sc, None, tmp_path)


def test_an_ending_needs_what_starts_it_and_its_hub(tmp_path: Path) -> None:
    scenarios = registry()
    lost = replace(scenarios["warlord_ending"], more_levels=[])
    with pytest.raises(FormatError, match="return to level 60"):
        scenario.write_disc("lost", lost, None, tmp_path)
    idle = replace(scenarios["arena"], ending=scenarios["warlord_ending"].ending)
    with pytest.raises(FormatError, match="nothing that starts one"):
        scenario.write_disc("idle", idle, None, tmp_path)


def test_a_portal_shows_its_destinations_sky(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    from dataclasses import replace

    from indigo.builder import STONE_HILL

    def modelled():  # noqa: ANN202
        lvl = registry()["skies"].build()
        lvl.level_id = STONE_HILL
        return lvl

    slots = {}
    monkeypatch.setattr(scenario.iso, "wad", lambda s: slots.update(s) or b"")
    monkeypatch.setattr(scenario.iso, "write", lambda *a: tmp_path / "disc.cue")
    portal = registry()["portal"]
    scenario.write_disc("portal", replace(portal, more_levels=[modelled]), None, tmp_path)
    (gate,) = level.decode(slots[game.data_slot(portal.build().level_id)]).bundle.portals
    dest = level.decode(slots[game.data_slot(STONE_HILL)]).bundle.sky
    assert gate.level_id == STONE_HILL and gate.sky == dest  # as the originals' portals
    assert len(dest.chunks) == len(modelled().built_sky().chunks)


def test_updraft_asset_builds() -> None:
    lvl = registry()["updraft"].build()
    assert {a.type for a in lvl.actors} == {300}
    assert [t.type for t in lvl.triggers] == [5] and 234 in lvl.models
    lvl.build()


def test_breakables_assets_build() -> None:
    lvl = registry()["breakables"].build()
    assert sorted(a.type for a in lvl.actors) == [136, 312, 401]
    lvl.build()
    urns = registry()["urns"].build()
    assert {a.type for a in urns.actors} == {146}
    urns.build()


def test_switch_assets_build() -> None:
    pads = registry()["pads"].build()
    assert sorted(a.type for a in pads.actors) == [18] * 5 + [350]
    assert [(m.halts, len(m.steps())) for m in pads.movers] == [(frozenset({0, 9}), 0xF0)]
    pads.build()
    lamps = registry()["lamps"].build()
    assert sorted(a.type for a in lamps.actors) == [129, 157]
    lamps.build()
    braziers = registry()["braziers"].build()
    assert [m.tag for m in braziers.movers] == [0]  # FCSWITCH_CHUNK
    braziers.build()


def test_drums_asset_builds() -> None:
    lvl = registry()["drums"].build()
    assert [a.type for a in lvl.actors] == [461]
    assert [(t.type, t.data) for t in lvl.triggers] == [(7, [1])]  # damage ground, slot 1
    assert [(m.tag, m.holds) for m in lvl.movers] == [(1, frozenset({3}))] * 2  # the drum's slot
    assert [m.still for m in lvl.movers] == [True, False]  # the plate glows, the spikes rise
    lvl.build()


def test_superflame_asset_builds() -> None:
    lvl = registry()["superflame"].build()
    assert sorted(a.type for a in lvl.actors) == [136, 241, 401]
    lvl.build()


def test_checkpoint_asset_builds() -> None:
    lvl = registry()["checkpoint"].build()
    assert sorted(a.type for a in lvl.actors) == [85, 331]  # the gem, the checkpoint
    lvl.build()


def test_flight_asset_builds() -> None:
    lvl = registry()["flight"].build()
    assert lvl.level_id in game.FLIGHT_LEVELS
    assert sorted(a.type for a in lvl.actors) == [299, 340, 340, 353, 397]
    built = lvl.build()
    hud = built.slot.archive.actors[-1]
    assert hud.type == 358  # ACTOR_TYPE_FLIGHT_HUD, added by the build


def test_a_flight_level_may_end_flying() -> None:
    flying = Probe(500, 0, (0, 0, 9000), 32, 1, 3, 0, -1, b"", 4, 0, b"")  # SPYRO_ST_FLY
    r = RunResult(0, 500, 9, probes=[flying])
    assert scenario.verdict(r, 4000, flight=True) == []
    assert "not standing" in scenario.verdict(r, 4000)[0]


def test_walkers_asset_builds() -> None:
    lvl = registry()["walkers"].build()
    assert [a.type for a in lvl.actors] == [36]
    lvl.build()


def test_rams_asset_builds() -> None:
    lvl = registry()["rams"].build()
    assert sorted(a.type for a in lvl.actors) == [461, 466, 466]
    lvl.build()


def test_lobbers_asset_builds() -> None:
    lvl = registry()["lobbers"].build()
    assert [a.type for a in lvl.actors] == [52] and 55 in lvl.models
    lvl.build()


def test_shepherds_asset_builds() -> None:
    lvl = registry()["shepherds"].build()
    assert [a.type for a in lvl.actors] == [271]
    lvl.build()


def test_patrollers_asset_builds() -> None:
    lvl = registry()["patrollers"].build()
    assert [a.type for a in lvl.actors] == [10] * 3
    assert {a.bytes_["group"] for a in lvl.actors} == {0}
    lvl.build()


def test_guards_asset_builds() -> None:
    lvl = registry()["guards"].build()
    assert [a.type for a in lvl.actors] == [283, 283, 328]  # and a floor marker
    assert set(lvl.models) >= {283, 38}  # the guards and their split shots
    lvl.build()


def test_swoopers_asset_builds() -> None:
    lvl = registry()["swoopers"].build()
    assert [a.type for a in lvl.actors] == [230]
    assert set(lvl.models) >= {230, 288, 289}  # the swooper and its feathers
    lvl.build()


def test_singers_asset_builds() -> None:
    lvl = registry()["singers"].build()
    assert [a.type for a in lvl.actors] == [126]
    assert [m.tag for m in lvl.movers] == [1]  # the gate the singer drives: 1 + its index
    lvl.build()


def test_chargers_asset_builds() -> None:
    lvl = registry()["chargers"].build()
    assert [a.type for a in lvl.actors] == [137] * 2
    lvl.build()


def test_cyclers_asset_builds() -> None:
    lvl = registry()["cyclers"].build()
    assert lvl.level_id == 45
    assert [a.type for a in lvl.actors] == [162] * 2
    built = lvl.build()
    assert built.slot.archive.actors[-1].type == 358  # the flight HUD


def test_bobbers_asset_builds() -> None:
    lvl = registry()["bobbers"].build()
    assert lvl.level_id == 55
    assert [a.type for a in lvl.actors] == [163] * 2
    built = lvl.build()
    assert built.slot.archive.actors[-1].type == 358  # the flight HUD


def test_trains_asset_builds() -> None:
    lvl = registry()["trains"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (15, [78, 78, 407, 408, 408])
    assert lvl.build().slot.archive.actors[-1].type == 358  # the flight HUD


def test_bankers_asset_builds() -> None:
    lvl = registry()["bankers"].build()
    assert lvl.level_id == 15
    assert [a.type for a in lvl.actors] == [308] * 2
    built = lvl.build()
    assert built.slot.archive.actors[-1].type == 358  # the flight HUD


def test_barrels_asset_builds() -> None:
    lvl = registry()["barrels"].build()
    assert lvl.level_id == 61
    assert [a.type for a in lvl.actors] == [202] * 4
    assert {151, 152, 153} <= set(lvl.models)  # what they burst into


def test_balloons_assets_build() -> None:
    sc = registry()["balloons"]
    lvl = sc.build()
    assert lvl.level_id == 60
    assert sorted(a.type for a in lvl.actors) == [192, 416]
    assert [d.name for d in sc.linked] == ["airfield"]
    (dest,) = sc.more_levels
    airfield = dest()
    assert airfield.level_id == 20 and airfield.sky_dome
    # the airfield's spawn is where a flight to level 20 sets the player down
    # (on the collision's grid)
    land = (*game.BALLOON_LANDING[20], 63040 - game.BALLOON_DESCENT)
    assert all(abs(a - b) <= 8 for a, b in zip(airfield.spawn.pos, land, strict=True))


def test_a_balloon_flight_lands_by_a_balloon(tmp_path: Path) -> None:
    from dataclasses import replace

    def bare():  # noqa: ANN202
        lvl = registry()["balloons"].more_levels[0]()
        lvl.actors = [a for a in lvl.actors if a.type != 416]
        return lvl

    sc = replace(registry()["balloons"], more_levels=[bare])
    with pytest.raises(FormatError, match="flies to level 20, which places no balloon"):
        scenario.write_disc("balloons", sc, None, tmp_path)


def test_balloon_flights_include_hubs_goals_unlock() -> None:
    from indigo.actor_kinds import balloon_flights

    assert balloon_flights(10) == (20, 30, 40, 50, 60)
    assert balloon_flights(30) == (10, 20, 40, 50, 60, 11, 21, 22)


def test_way_stations_stand_in_for_what_a_balloonist_may_fly_to() -> None:
    sc = registry()["balloons"]
    levels = [sc.build().build(), sc.more_levels[0]().build()]
    stations = {b.level_id: b for b in scenario.way_stations(levels)}
    assert sorted(stations) == [10, 11, 21, 22, 30, 40, 50]
    types = {k: sorted(a.type for a in b.slot.archive.actors) for k, b in stations.items()}
    assert types[30] == [189, 416] and types[21] == [416]  # level 21 runs no balloonist
    for k, b in stations.items():
        x, y, _ = b.slot.archive.spawn.pos
        assert max(abs(x - game.BALLOON_LANDING[k][0]), abs(y - game.BALLOON_LANDING[k][1])) <= 8
    assert scenario.way_stations([registry()["arena"].build().build()]) == []


def test_cages_asset_builds() -> None:
    lvl = registry()["cages"].build()
    assert lvl.level_id == 52
    assert sorted(a.type for a in lvl.actors) == [61] * 3 + [88] * 3 + [300]


def test_pursuers_asset_builds() -> None:
    lvl = registry()["pursuers"].build()
    assert lvl.level_id == 52
    assert [a.type for a in lvl.actors] == [62, 62]


def test_horns_asset_builds() -> None:
    lvl = registry()["horns"].build()
    assert lvl.level_id == 54
    assert sorted(a.type for a in lvl.actors) == [45, 46, 46]


def test_yaks_asset_builds() -> None:
    lvl = registry()["yaks"].build()
    assert lvl.level_id == 23
    assert sorted(a.type for a in lvl.actors) == [198, 231]


def test_lungers_asset_builds() -> None:
    lvl = registry()["lungers"].build()
    assert lvl.level_id == 14
    assert sorted(a.type for a in lvl.actors) == [335, 335]


def test_shooters_asset_builds() -> None:
    lvl = registry()["shooters"].build()
    assert lvl.level_id == 21
    assert sorted(a.type for a in lvl.actors) == [186, 186]


def test_followers_asset_builds() -> None:
    lvl = registry()["followers"].build()
    assert lvl.level_id == 12
    assert sorted(a.type for a in lvl.actors) == [13, 13, 13, 13, 194, 194]


def test_pods_asset_builds() -> None:
    lvl = registry()["pods"].build()
    assert lvl.level_id == 13
    assert sorted(a.type for a in lvl.actors) == [329, 329]


def test_spinners_asset_builds() -> None:
    lvl = registry()["spinners"].build()
    assert lvl.level_id == 21
    assert sorted(a.type for a in lvl.actors) == [186, 390]


def test_saves_asset_builds() -> None:
    lvl = registry()["saves"].build()
    assert lvl.level_id == 11
    assert sorted(a.type for a in lvl.actors) == [110, 250, 331]


def test_respawns_asset_builds() -> None:
    lvl = registry()["respawns"].build()
    assert lvl.level_id == 12
    assert sorted(a.type for a in lvl.actors) == [323, 412]


def test_birds_asset_builds() -> None:
    lvl = registry()["birds"].build()
    assert lvl.level_id == 23
    assert sorted(a.type for a in lvl.actors) == [213, 213]


def test_bolts_asset_builds() -> None:
    lvl = registry()["bolts"].build()
    assert lvl.level_id == 41
    assert sorted(a.type for a in lvl.actors) == [35, 35, 35]


def test_beetles_asset_builds() -> None:
    lvl = registry()["beetles"].build()
    assert lvl.level_id == 14
    assert sorted(a.type for a in lvl.actors) == [349, 349]


def test_sentries_asset_builds() -> None:
    lvl = registry()["sentries"].build()
    assert lvl.level_id == 11
    assert sorted(a.type for a in lvl.actors) == [121, 121]


def test_soldiers_asset_builds() -> None:
    lvl = registry()["soldiers"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (20, [146, 214, 216])


def test_fireballs_asset_builds() -> None:
    lvl = registry()["fireballs"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (20, [214, 214, 225, 225, 417])


def test_hums_asset_builds() -> None:
    lvl = registry()["hums"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (34, [328, 497])


def test_guard_captains_asset_builds() -> None:
    lvl = registry()["guard_captains"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [253, 253])


def test_post_grabbers_asset_builds() -> None:
    lvl = registry()["post_grabbers"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (51, [50, 53, 122])


def test_boulder_throwers_asset_builds() -> None:
    lvl = registry()["boulder_throwers"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (43, [100, 100, 101])


def test_lunging_guards_asset_builds() -> None:
    lvl = registry()["lunging_guards"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (50, [92, 92, 130])


def test_comets_asset_builds() -> None:
    lvl = registry()["comets"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (50, [91, 92])


def test_barrel_set_asset_builds() -> None:
    lvl = registry()["barrel_set"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (
        61,
        [154, 199, 200, 201, 202, 207],
    )


def test_fleeing_walkers_asset_builds() -> None:
    lvl = registry()["fleeing_walkers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (32, [305])


def test_portal_names_asset_builds() -> None:
    lvl = registry()["portal_names"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (20, [1])


def test_alarm_post_guards_asset_builds() -> None:
    lvl = registry()["alarm_post_guards"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (14, [314, 314])


def test_path_runners_asset_builds() -> None:
    lvl = registry()["path_runners"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (43, [293, 100])


def test_chunk_operators_asset_builds() -> None:
    lvl = registry()["chunk_operators"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (32, [194, 302, 302])


def test_runner_spawners_asset_builds() -> None:
    lvl = registry()["runner_spawners"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (32, [303, 301, 303])


def test_carriers_asset_builds() -> None:
    lvl = registry()["carriers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (32, [109, 109, 109])


def test_annex_and_gated_hall_assets_build() -> None:
    annex, hall = registry()["annex"], registry()["gated_hall"]
    assert annex.build().level_id == 11 and [d.name for d in annex.linked] == ["gated_hall"]
    assert 49 in [a.type for a in hall.build().actors]


def test_first_flight_asset_builds() -> None:
    flight, hub = registry()["first_flight"], registry()["sunk_gate"]
    assert flight.build().level_id == 15 and [d.name for d in flight.linked] == ["sunk_gate"]
    assert [a.type for a in hub.build().actors] == [398, 350]


def test_ambience_asset_builds() -> None:
    lvl = registry()["ambience"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (11, [286, 286, 286, 286, 286])


def test_garden_asset_builds() -> None:
    from indigo.actor_kinds import STATIC_PROPS

    lvl = registry()["garden"].build()
    types = {a.type for a in lvl.actors}
    assert all(types & set(ts) for ts in STATIC_PROPS.values())  # one of each model


def test_vault_asset_builds() -> None:
    lvl = registry()["vault"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (64, [179, 181, 185])


def test_heist_asset_builds() -> None:
    lvl = registry()["heist"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (64, [177, 181, 185, 177])


def test_clinic_asset_builds() -> None:
    lvl = registry()["clinic"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (24, [351, 351, 371])


def test_storm_asset_builds() -> None:
    lvl = registry()["storm"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (34, [351, 351, 495])


def test_jester_asset_builds() -> None:
    lvl = registry()["jester"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (54, [150])


def test_foundry_asset_builds() -> None:
    lvl = registry()["foundry"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (44, [48, 65, 65, 65, 65, 170, 102, 102])


def test_warlord_hall_asset_builds() -> None:
    lvl = registry()["warlord_hall"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (63, [161, 159, 181, 185, 13, 13, 13])


def test_callers_asset_builds() -> None:
    lvl = registry()["callers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (44, [170, 170, 102, 102])


def test_bog_watch_asset_builds() -> None:
    lvl = registry()["bog_watch"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (42, [137, 28, 28, 487, 466])


def test_ram_shoot_asset_builds() -> None:
    lvl = registry()["ram_shoot"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (41, [35, 35, 466, 466, 466, 35])


def test_escort_asset_builds() -> None:
    lvl = registry()["escort"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (53, [142, 134])


def test_captives_asset_builds() -> None:
    lvl = registry()["captives"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [270, 326, 328])


def test_gunner_posts_asset_builds() -> None:
    lvl = registry()["gunner_posts"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (62, [145, 148])


def test_shepherd_flocks_asset_builds() -> None:
    lvl = registry()["shepherd_flocks"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [271, 271, 271, 271, 271])


def test_shepherd_riders_asset_builds() -> None:
    lvl = registry()["shepherd_riders"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [253, 271])


def test_crooks_asset_builds() -> None:
    lvl = registry()["crooks"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [271, 253, 253, 253, 271])


def test_lookouts_asset_builds() -> None:
    lvl = registry()["lookouts"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [253, 270])


def test_choir_asset_builds() -> None:
    lvl = registry()["choir"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (54, [126, 126])


def test_duet_asset_builds() -> None:
    lvl = registry()["duet"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (50, [126, 126])


def test_fence_break_asset_builds() -> None:
    lvl = registry()["fence_break"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (53, [203])


def test_volley_asset_builds() -> None:
    lvl = registry()["volley"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (53, [204, 203])


def test_goal_runner_asset_builds() -> None:
    lvl = registry()["goal_runner"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (43, [294])


def test_foundry_return_asset_builds() -> None:
    lvl = registry()["foundry_return"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (
        44,
        [331, 48, 65, 65, 65, 65, 170, 102, 102],
    )


def test_storm_return_asset_builds() -> None:
    lvl = registry()["storm_return"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (34, [333, 351, 351, 495])


def test_platform_charge_asset_builds() -> None:
    lvl = registry()["platform_charge"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (52, [298, 296])


def test_duel_asset_builds() -> None:
    lvl = registry()["duel"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (20, [225, 225, 214, 214])


def test_hop_thrower_asset_builds() -> None:
    lvl = registry()["hop_thrower"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (44, [102])


def test_mine_run_asset_builds() -> None:
    lvl = registry()["mine_run"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (61, [202, 154, 207, 199, 202])


def test_barrel_brawl_asset_builds() -> None:
    lvl = registry()["barrel_brawl"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (61, [202, 201])


def test_villagers_asset_builds() -> None:
    lvl = registry()["villagers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (30, [270, 270])


def test_lane_runners_asset_builds() -> None:
    lvl = registry()["lane_runners"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (63, [85, 159])


def test_captains_asset_builds() -> None:
    lvl = registry()["captains"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (53, [204, 203, 203])


def test_fence_guards_asset_builds() -> None:
    lvl = registry()["fence_guards"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (53, [203] * 3)


def test_sentinels_asset_builds() -> None:
    lvl = registry()["sentinels"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (33, [285, 285])


def test_tethered_asset_builds() -> None:
    lvl = registry()["tethered"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (33, [66, 66, 194, 284])


def test_rock_throwers_asset_builds() -> None:
    lvl = registry()["rock_throwers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (53, [134, 134])


def test_bog_gunners_asset_builds() -> None:
    lvl = registry()["bog_gunners"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (42, [28, 28, 487])


def test_platforms_asset_builds() -> None:
    lvl = registry()["platforms"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (52, [296, 296, 298, 298])


def test_tossers_asset_builds() -> None:
    lvl = registry()["tossers"].build()
    # a gem worth 10 and two tossers
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (23, [86, 205, 205])


def test_post_guards_asset_builds() -> None:
    lvl = registry()["post_guards"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (12, [165] * 4)


def test_flocks_asset_builds() -> None:
    lvl = registry()["flocks"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (10, [339] * 2 + [351] * 5)


def test_critters_asset_builds() -> None:
    lvl = registry()["critters"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (64, [83, 86, 179, 179])


def test_squires_asset_builds() -> None:
    lvl = registry()["squires"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (13, [395, 23])


def test_wards_asset_builds() -> None:
    lvl = registry()["wards"].build()
    assert lvl.level_id == 13
    assert sorted(a.type for a in lvl.actors) == [23, 23]


def test_quiet_rams_asset_builds() -> None:
    lvl = registry()["quiet_rams"].build()
    assert lvl.level_id == 43
    assert [a.type for a in lvl.actors] == [453]


def test_boars_asset_builds() -> None:
    lvl = registry()["boars"].build()
    assert lvl.level_id == 12
    assert [a.type for a in lvl.actors] == [166]


def test_snowballs_asset_builds() -> None:
    lvl = registry()["snowballs"].build()
    assert lvl.level_id == 23
    assert sorted(a.type for a in lvl.actors) == [211, 212]


def test_bells_asset_builds() -> None:
    lvl = registry()["bells"].build()
    assert lvl.level_id == 21
    assert sorted(a.type for a in lvl.actors) == [206, 239]


def test_posts_and_ferns_assets_build() -> None:
    lvl = registry()["posts"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (40, [475, 475])
    lvl = registry()["ferns"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (10, [11, 336, 342, 391])


def test_lanterns_asset_builds() -> None:
    lvl = registry()["lanterns"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (51, [122, 122])


def test_fences_asset_builds() -> None:
    lvl = registry()["fences"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (42, [487])


def test_cannons_asset_builds() -> None:
    lvl = registry()["cannons"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (41, [401, 402])


def test_catapults_asset_builds() -> None:
    lvl = registry()["catapults"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (22, [86, 218])


def test_gated_updraft_asset_builds() -> None:
    lvl = registry()["gated_updraft"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (11, [83, 300])


def test_idle_updraft_asset_builds() -> None:
    lvl = registry()["idle_updraft"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (11, [300])


def test_runners_asset_builds() -> None:
    lvl = registry()["runners"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (22, [226, 226, 226, 229])


def test_sorcerers_asset_builds() -> None:
    lvl = registry()["sorcerers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [326, 326, 326])


def test_casters_asset_builds() -> None:
    lvl = registry()["casters"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (32, [194, 301, 301])


def test_brutes_asset_builds() -> None:
    lvl = registry()["brutes"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (12, [115])


def test_brawlers_asset_builds() -> None:
    lvl = registry()["brawlers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (21, [184])


def test_tramplers_asset_builds() -> None:
    lvl = registry()["tramplers"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (42, [137, 137, 403])


def test_lurkers_asset_builds() -> None:
    lvl = registry()["lurkers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (42, [403, 403])


def test_bolt_sentries_asset_builds() -> None:
    lvl = registry()["bolt_sentries"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (41, [467] * 4)


def test_grabbers_asset_builds() -> None:
    lvl = registry()["grabbers"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (42, [476])


def test_gunners_asset_builds() -> None:
    lvl = registry()["gunners"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (62, [145, 145, 147])


def test_lob_gunners_asset_builds() -> None:
    lvl = registry()["lob_gunners"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (62, [148])


def test_hooded_guards_asset_builds() -> None:
    lvl = registry()["hooded_guards"].build()
    assert (lvl.level_id, sorted(a.type for a in lvl.actors)) == (24, [370, 372])


def test_gossips_asset_builds() -> None:
    lvl = registry()["gossips"].build()
    assert (lvl.level_id, [a.type for a in lvl.actors]) == (31, [270, 270])
