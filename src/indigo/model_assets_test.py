"""model_assets: the bundled actor model assets."""

from indigo import model_assets


def test_walker_asset() -> None:
    g, spec = model_assets.load("actors/walker")
    assert len(spec.anims) == 10 and spec.hit_radius == 400
    baked = model_assets.baked("actors/walker", tuple(spec.anims))
    assert baked.texture is not None
    heads = [a for a in baked.model.anims if a is not None]
    assert len(heads) == 10 == len(set(heads))
