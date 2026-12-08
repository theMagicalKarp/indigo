"""world_tables: encode -> decode round trips."""

from indigo import world_tables
from indigo.synth_test import sample_vis_zones


def test_world_tables_round_trip() -> None:
    for vz in (sample_vis_zones(), world_tables.VisZones(), None):
        data = world_tables.encode_vis_zones(vz)
        assert len(data) % 4 == 0
        assert world_tables.decode_vis_zones(data) == vz
    trig = [world_tables.TriggerRegion(0, [1, 2]), world_tables.TriggerRegion(5)]
    assert world_tables.decode_triggers(world_tables.encode_triggers(trig)) == trig
    emit = [world_tables.EmitTexture(-1), world_tables.EmitTexture(7, [(1, 2), (3, 4)])]
    assert world_tables.decode_emit_textures(world_tables.encode_emit_textures(emit)) == emit
