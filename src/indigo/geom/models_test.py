"""geom.models: generated simple and actor models."""

from indigo import mesh, model
from indigo.geom import models as geom_models


def test_octahedron_simple_model() -> None:
    m = geom_models.octahedron(40, (10, 20, 30), shadow=3, normals=True)
    assert model.decode_simple(model.encode_simple(m)) == m
    assert len(m.verts) == 6 and len(m.faces) == 8 and m.normals is not None


def test_box_actor_model_round_trips() -> None:
    m = geom_models.box_actor([3, 5], (120, 120, 200), ((200, 0, 0), (0, 0, 200)), 400, bob=40)
    data = model.encode_model(m)
    back = model.decode_model(data)
    assert isinstance(back, model.Model)
    assert model.encode_model(back) == data
    anims = [back.blocks[a] for a in back.anims if a is not None]
    assert all(isinstance(a, model.ActorAnim) for a in anims)
    actor_anims = [a for a in anims if isinstance(a, model.ActorAnim)]
    assert [len(a.frames) for a in actor_anims] == [3, 5]
    ref = back.collision[0]
    assert ref is not None and ref.hittable
    coll = back.blocks[ref.block]
    assert isinstance(coll, mesh.CollisionModel) and coll.shapes[0].radius == 400

    def top(frame: model.ActorFrame) -> int:
        vs = back.blocks[frame.verts]
        assert isinstance(vs, model.ActorVerts)
        return min(v.z for v in vs.verts if isinstance(v, mesh.FullVertex))

    # the box squashes through an animation: the first frame is the tallest (z down)
    assert top(actor_anims[1].frames[0]) < top(actor_anims[1].frames[2])
