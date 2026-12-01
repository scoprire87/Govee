import pytest

from conftest import load

effects = load("effects")


def test_normalize_requires_name():
    with pytest.raises(effects.EffectError):
        effects.normalize_effect({"type": "rainbow"})


def test_normalize_hex_and_clamp():
    eff = effects.normalize_effect(
        {"name": "x", "type": "gradient", "colors": ["#ff0000", [300, -5, 10]], "brightness": 500}
    )
    assert eff["colors"] == [[255, 0, 0], [255, 0, 10]]
    assert eff["brightness"] == 100


def test_gradient_needs_two_colors():
    with pytest.raises(effects.EffectError):
        effects.normalize_effect({"name": "g", "type": "gradient", "colors": [[1, 2, 3]]})


def test_map_colors_stretch_and_repeat():
    cols = ["a", "b"]
    assert effects.map_colors(cols, 4) == ["a", "a", "b", "b"]
    assert effects.map_colors(cols, 4, "repeat") == ["a", "b", "a", "b"]


def test_static_segments_scaled():
    eff = effects.normalize_effect(
        {"name": "s", "type": "static", "segments": [[255, 0, 0], None, [0, 0, 255]]}
    )
    out = effects.render(eff, 6)
    assert out == [(255, 0, 0), (255, 0, 0), None, None, (0, 0, 255), (0, 0, 255)]


def test_gradient_endpoints():
    out = effects.gradient([(255, 0, 0), (0, 0, 255)], 5)
    assert out[0] == (255, 0, 0)
    assert out[-1] == (0, 0, 255)
    assert out[2] == (128, 0, 128)


def test_rainbow_moves_with_time():
    eff = effects.normalize_effect({"name": "r", "type": "rainbow", "duration": 4})
    assert effects.is_animated(eff)
    assert effects.render(eff, 10, 0) != effects.render(eff, 10, 1)
    assert effects.render(eff, 10, 0) == effects.render(eff, 10, 4)


def test_chase_single_color_block():
    eff = effects.normalize_effect({"name": "c", "type": "chase", "colors": [[0, 255, 0]]})
    out = effects.render(eff, 9, 0)
    assert out[:3] == [(0, 255, 0)] * 3
    assert out[3:] == [(0, 0, 0)] * 6


def test_breathe_uniform_and_dim_at_start():
    eff = effects.normalize_effect({"name": "b", "type": "breathe", "colors": [[200, 100, 0]]})
    out = effects.render(eff, 4, 0)
    assert len(set(out)) == 1
    assert out[0][0] < 20


def test_frames_cycle():
    eff = effects.normalize_effect(
        {"name": "f", "type": "frames",
         "frames": [{"colors": [[255, 0, 0]], "hold": 1}, {"colors": [[0, 0, 255]], "hold": 1}]}
    )
    assert effects.render(eff, 2, 0.5) == [(255, 0, 0)] * 2
    assert effects.render(eff, 2, 1.5) == [(0, 0, 255)] * 2
    assert effects.render(eff, 2, 2.5) == [(255, 0, 0)] * 2


def test_group_and_diff():
    cur = [(1, 1, 1), (2, 2, 2), (1, 1, 1), None]
    assert effects.group_by_color(cur) == {(1, 1, 1): [0, 2], (2, 2, 2): [1]}
    prev = [(1, 1, 1), (3, 3, 3), (1, 1, 1), None]
    assert effects.diff_colors(prev, cur) == [None, (2, 2, 2), None, None]


def test_effect_payload_filters_keys():
    assert effects.effect_payload({"name": "a", "entity_id": "x"}) == {"name": "a"}


def test_reduce_groups_limits_cloud_requests():
    grad = effects.gradient([(255, 0, 0), (0, 0, 255)], 30)
    reduced = effects.reduce_groups(grad, 5)
    assert len(effects.group_by_color(reduced)) <= 5
    assert len(reduced) == 30
    few = [(1, 1, 1), (2, 2, 2)] * 15
    assert effects.reduce_groups(few, 5) == few
    with_none = [None] * 10 + [(9, 9, 9)] * 5
    assert effects.reduce_groups(with_none, 5) == with_none
