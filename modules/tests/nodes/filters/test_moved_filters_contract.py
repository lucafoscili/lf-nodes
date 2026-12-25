"""What a filter that moved to ComfyUI's new API still takes from a graph, beyond what its record runs."""

import importlib
from types import SimpleNamespace

import pytest
import torch

from modules.nodes.filters.bloom import LF_Bloom
from modules.nodes.filters.brightness import LF_Brightness
from modules.nodes.filters.clarity import LF_Clarity
from modules.nodes.filters.contrast import LF_Contrast
from modules.nodes.filters.desaturation import LF_Desaturation
from modules.nodes.filters.film_grain import LF_FilmGrain
from modules.nodes.filters.gaussian_blur import LF_GaussianBlur
from modules.nodes.filters.line import LF_Line
from modules.nodes.filters.saturation import LF_Saturation
from modules.nodes.filters.sepia import LF_Sepia
from modules.nodes.filters.split_tone import LF_SplitTone
from modules.nodes.filters.tilt_shift import LF_TiltShift
from modules.nodes.filters.unsharp_mask import LF_UnsharpMask
from modules.nodes.filters.vibrance import LF_Vibrance
from modules.nodes.filters.vignette import LF_Vignette
from modules.tests.run_node import run_node
from modules.utils import node as node_module

saving = importlib.import_module("modules.utils.helpers.torch.process_and_save_image")

SLIDERS = {"clarity_strength": 0.5, "sharpen_amount": 1.0, "blur_kernel_size": 7}
ENDS = {"start_x": [0.2], "start_y": [0.0], "end_x": [0.8], "end_y": [1.0]}
STROKE = {"size": 3, "color": "00FF00", "opacity": 0.5}
BLOOM = {"threshold": 0.5, "radius": 5, "intensity": 1.5}
GRAIN = {"intensity": 0.2, "size": 2.0}
SPLIT = {"shadows_tint": "112233", "highlights_tint": "445566", "balance": 0.3, "softness": 0.1, "intensity": 1.1}
TILT = {"focus_position": 0.4, "focus_size": 0.3, "blur_radius": 9}
SHARPEN = {"amount": 1.5, "radius": 3, "sigma": 2.0, "threshold": 0.1}


def listed(settings: dict) -> dict:
    return {name: [value] for name, value in settings.items()}


# (node, its effect, what a graph hands it, what the effect is asked for)
ASKED = [
    pytest.param(LF_Brightness, "brightness_effect", {"brightness_strength": [0.2], "gamma": [1.5]},
                 {"brightness_strength": 0.2, "gamma": 1.5, "midpoint": 0.5, "localized_brightness": False}, id="brightness"),
    pytest.param(LF_Clarity, "clarity_effect", {**SLIDERS, "clarity_amount": 0.0}, SLIDERS, id="clarity-sliders"),
    *(pytest.param(LF_Clarity, "clarity_effect", {**SLIDERS, "clarity_amount": amount},
                   {"clarity_strength": strength, "sharpen_amount": sharpen, "blur_kernel_size": size},
                   id=f"clarity-amount-{amount}")
      for amount, strength, sharpen, size in ((-2.0, 4.0, 0.0, 11), (-0.5, 2.0, 0.0, 9), (0.25, -1.0, 0.1875, 7),
                                              (0.5, -2.0, 0.375, 9), (1.0, -4.0, 0.75, 11))),
    pytest.param(LF_Clarity, "clarity_effect",
                 {"clarity_strength": [0.5], "sharpen_amount": [1.0], "blur_kernel_size": [7], "clarity_amount": [0.0]},
                 SLIDERS, id="clarity-lists"),
    pytest.param(LF_Contrast, "contrast_effect", {"contrast_strength": [0.4], "midpoint": [0.3]},
                 {"contrast_strength": 0.4, "midpoint": 0.3, "localized_contrast": False}, id="contrast"),
    pytest.param(LF_Desaturation, "desaturate_effect",
                 {"global_level": [0.7], "r_channel": [0.1], "g_channel": 0.2, "b_channel": 0.3},
                 {"global_level": 0.7, "channel_levels": [0.1, 0.2, 0.3]}, id="desaturation"),
    pytest.param(LF_Saturation, "saturation_effect", {"intensity": [1.5]}, {"intensity": 1.5}, id="saturation"),
    pytest.param(LF_Sepia, "sepia_effect", {"intensity": [0.3]}, {"intensity": 0.3}, id="sepia"),
    pytest.param(LF_Vibrance, "vibrance_effect", {"intensity": [0.3]},
                 {"intensity": 0.3, "protect_skin": True, "clip_soft": True}, id="vibrance-defaults"),
    pytest.param(LF_Vibrance, "vibrance_effect", {"intensity": 0.3, "protect_skin": [False], "clip_soft": [False]},
                 {"intensity": 0.3, "protect_skin": False, "clip_soft": False}, id="vibrance-switches"),
    pytest.param(LF_Vignette, "vignette_effect",
                 {"intensity": [0.4], "radius": [0.6], "shape": ["circular"], "color": ["ff0000"]},
                 {"intensity": 0.4, "radius": 0.6, "shape": "circular", "color": "ff0000"}, id="vignette"),
    pytest.param(LF_Bloom, "bloom_effect", listed(BLOOM), {**BLOOM, "tint": "FFFFFF"}, id="bloom-defaults"),
    pytest.param(LF_Bloom, "bloom_effect", listed({**BLOOM, "tint": "FFCCAA"}), {**BLOOM, "tint": "FFCCAA"},
                 id="bloom-tint"),
    pytest.param(LF_FilmGrain, "film_grain_effect", listed({**GRAIN, "tint": "abc", "soft_blend": True}),
                 {**GRAIN, "tint": "abc", "soft_blend": True}, id="film-grain"),
    pytest.param(LF_GaussianBlur, "gaussian_blur_effect", {"blur_kernel_size": [5], "blur_sigma": [0.0]},
                 {"blur_kernel_size": 5, "blur_sigma": 0.0}, id="gaussian-blur"),
    pytest.param(LF_Line, "line_effect",
                 {**ENDS, **listed(STROKE), "smooth": [False], "mid_x": [0.1], "mid_y": [0.9]},
                 {"points": [(0.2, 0.0), (0.8, 1.0)], **STROKE, "smooth": False}, id="line-straight"),
    pytest.param(LF_Line, "line_effect",
                 {**ENDS, **listed(STROKE), "smooth": [True], "mid_x": [0.1], "mid_y": [0.9]},
                 {"points": [(0.2, 0.0), (0.1, 0.9), (0.8, 1.0)], **STROKE, "smooth": True}, id="line-smooth"),
    pytest.param(LF_Line, "line_effect", {**ENDS, **listed(STROKE), "smooth": [True]},
                 {"points": [(0.2, 0.0), (0.5, 0.5), (0.8, 1.0)], **STROKE, "smooth": True}, id="line-halfway"),
    pytest.param(LF_SplitTone, "split_tone_effect", listed(SPLIT), SPLIT, id="split-tone"),
    pytest.param(LF_TiltShift, "tilt_shift_effect", listed({**TILT, "feather": "expo"}),
                 {**TILT, "feather": "expo", "orient": "horizontal"}, id="tilt-shift-defaults"),
    pytest.param(LF_TiltShift, "tilt_shift_effect", listed({**TILT, "feather": "linear", "orientation": "circular"}),
                 {**TILT, "feather": "linear", "orient": "circular"}, id="tilt-shift-circular"),
    pytest.param(LF_UnsharpMask, "unsharp_mask_effect", listed(SHARPEN), SHARPEN, id="unsharp-mask"),
]


@pytest.fixture
def sent(monkeypatch) -> list[tuple]:
    """The events a node sends, its previews left unwritten."""

    events: list[tuple] = []
    monkeypatch.setattr(node_module, "safe_send_sync", lambda *event: events.append(event))
    monkeypatch.setattr(saving, "cache_generated_preview", lambda _image: SimpleNamespace(url="a preview"))
    return events


@pytest.mark.parametrize(("node", "effect", "given", "asked"), ASKED)
def test_a_filter_asks_its_effect_for_what_the_graph_says(monkeypatch, sent, node, effect, given, asked) -> None:
    calls: list[dict] = []
    monkeypatch.setattr(importlib.import_module(node.__module__), effect,
                        lambda image, **settings: calls.append(settings) or image)
    image = torch.rand(1, 4, 6, 3)

    shown = run_node(node, node_id="7", image=image, gone_input=1.0, **given)

    assert calls == [asked]
    batch, images = shown["result"]
    assert torch.equal(batch, image) and len(images) == 1
    (payload,) = shown["ui"]["lf_output"]
    assert sent == [(node.__name__.removeprefix("LF_").lower(), payload, "7")]
    assert len(payload["dataset"]["nodes"]) == 1


def test_clarity_still_fails_without_its_amount(sent) -> None:
    with pytest.raises(TypeError):
        run_node(LF_Clarity, image=torch.rand(1, 4, 6, 3), **SLIDERS)
