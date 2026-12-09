"""geom.player: the box player and the EXE's animation table."""

from indigo import mesh
from indigo.geom import player as geom_player
from indigo.synth_test import FRAMES, fake_exe, fake_ram


def test_frame_counts_from_descriptor_table() -> None:
    assert geom_player.frame_counts(fake_ram(FRAMES)) == [n + 1 for n in FRAMES]


def test_exe_frame_counts_from_descriptor_table() -> None:
    assert geom_player.exe_frame_counts(fake_exe(FRAMES)) == [n + 1 for n in FRAMES]


def test_box_player_frame_round_trips_to_its_vertices() -> None:
    fr = geom_player.frame(1, 4)
    raw = mesh.encode_player_frame(fr)
    counts = [8, 8, 8]
    back, end = mesh.decode_player_frame(raw, 0, fr.start_flags(), counts)
    assert end == len(raw) and back == fr
    want = [v for b in geom_player.PLAYER_BOXES for v in geom_player.box_verts(b, 24)]
    ops = [op for part in back.parts for op in part]
    assert all(isinstance(op, mesh.LongOp) for op in ops)
    got = [(op.x, op.y, op.z * 2) for op in ops if isinstance(op, mesh.LongOp)]
    assert all(
        abs(g - w) <= 1
        for gv, wv in zip(got, want, strict=True)
        for g, w in zip(gv, wv, strict=True)
    )
