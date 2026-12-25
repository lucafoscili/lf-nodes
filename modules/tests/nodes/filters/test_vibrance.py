from __future__ import annotations

import colorsys

import pytest
import torch

from modules.utils.filters import vibrance_effect


def _picture(*colours: tuple[float, ...]) -> torch.Tensor:
    return torch.tensor(colours, dtype=torch.float32).reshape(1, 1, -1, 3)


def _saturations(picture: torch.Tensor) -> list[float]:
    return [colorsys.rgb_to_hsv(*pixel)[1] for pixel in picture[0, 0].tolist()]


@pytest.mark.parametrize("clip_soft", [True, False])
@pytest.mark.parametrize(("name", "before", "after"), [
    ("white", (255, 255, 255), (255, 255, 255)),
    ("light grey", (196, 196, 196), (196, 196, 196)),
    ("grey", (128, 128, 128), (128, 128, 128)),
    ("black", (0, 0, 0), (0, 0, 0)),
    ("pale skin", (241, 214, 198), (241, 207, 187)),
    ("skin", (224, 172, 125), (224, 163, 108)),
    ("sky", (135, 190, 235), (78, 164, 235)),
    ("leaf", (104, 142, 78), (83, 142, 43)),
    ("red", (190, 60, 50), (190, 26, 13)),
])
def test_half_a_push_on_colours_everybody_knows(name, before, after, clip_soft):
    pushed = vibrance_effect(_picture(before) / 255, 0.5, True, clip_soft) * 255
    torch.testing.assert_close(pushed, _picture(after), atol=0.51, rtol=0)


@pytest.mark.parametrize("clip_soft", [True, False])
@pytest.mark.parametrize("intensity", [-1.0, -0.3, 0.6, 2.0])
def test_a_grey_stays_grey_and_colours_keep_their_order_and_their_hue(intensity, clip_soft):
    grey = _picture(*[(level / 10,) * 3 for level in range(11)])
    torch.testing.assert_close(vibrance_effect(grey, intensity, False, clip_soft), grey)

    ramp = _picture(*[(1 - s / 20, 1 - s / 20, 1.0) for s in range(1, 20)])
    pushed = vibrance_effect(ramp, intensity, False, clip_soft)
    saturations = _saturations(pushed)
    assert saturations == sorted(saturations)
    assert all((new > old) == (intensity > 0) for new, old in zip(saturations, _saturations(ramp)))
    assert float(pushed.min()) >= 0 and float(pushed.max()) <= 1
    torch.testing.assert_close(pushed[..., 0], pushed[..., 1])
    if clip_soft:
        assert len({round(s, 7) for s in saturations}) == len(saturations)


def test_no_push_changes_nothing_not_even_the_eighth_bit():
    picture = torch.rand((1, 8, 8, 3), generator=torch.Generator().manual_seed(1))
    torch.testing.assert_close(vibrance_effect(picture, 0.0, True, True), picture, atol=1e-5, rtol=0)


def test_protected_skin_moves_less_and_its_edge_does_not_show():
    hues = _picture(*[colorsys.hsv_to_rgb(hue / 360, 0.4, 0.8) for hue in range(360)])
    protected = _saturations(vibrance_effect(hues, 0.6, True, True))
    free = _saturations(vibrance_effect(hues, 0.6, False, True))
    pushed = free[0] - 0.4
    for hue in range(15, 51):
        assert protected[hue] - 0.4 == pytest.approx(0.3 * pushed, abs=1e-4)
    for hue in (*range(0, 5), *range(61, 360)):
        assert protected[hue] == pytest.approx(free[hue], abs=1e-4)
    assert max(abs(one - other) for one, other in zip(protected, protected[1:])) < 0.08 * pushed
