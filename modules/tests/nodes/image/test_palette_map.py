from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest
import torch

# Some focused Workflow Runner tests install a deliberately minimal constants
# stub at module scope. Discard that incomplete test double before importing the
# real image package so this suite remains independent of pytest collection order.
constants_module = sys.modules.get("modules.utils.constants")
if constants_module is not None and not hasattr(constants_module, "CATEGORY_PREFIX"):
    sys.modules.pop("modules.utils.constants", None)
helpers_module = sys.modules.get("modules.utils.helpers")
if helpers_module is not None and getattr(helpers_module, "__path__", None) == []:
    for module_name in tuple(sys.modules):
        if module_name == "modules.utils.helpers" or module_name.startswith(
            "modules.utils.helpers."
        ):
            sys.modules.pop(module_name, None)

if "comfy.samplers" not in sys.modules:
    comfy_samplers = types.ModuleType("comfy.samplers")
    comfy_samplers.KSampler = type(
        "KSampler",
        (),
        {"SAMPLERS": [], "SCHEDULERS": []},
    )
    sys.modules["comfy.samplers"] = comfy_samplers

from modules.nodes.image import palette_map as node_module
from modules.utils.helpers.torch import palette_map as palette_module


@pytest.fixture
def preview_runtime(monkeypatch: pytest.MonkeyPatch, tmp_path):
    saved = []
    sent = []

    def cache_generated_preview(image, **_kwargs):
        path = tmp_path / f"preview_{len(saved)}.png"
        pixels = image[0].clamp(0, 1).mul(255).round().to(torch.uint8).numpy()
        Image.fromarray(pixels).save(path, format="PNG")
        saved.append((path, tuple(image.shape)))
        return SimpleNamespace(url=f"/view?filename={path.name}&type=input&subfolder=preview")

    monkeypatch.setattr(node_module, "cache_generated_preview", cache_generated_preview)
    monkeypatch.setattr(
        node_module,
        "safe_send_sync",
        lambda event, payload, node_id: sent.append((event, payload, node_id)),
    )
    return {"saved": saved, "sent": sent}


def _image(rows, alpha=None) -> torch.Tensor:
    """A [1,H,W,C] tensor from rows of 0..255 RGB triples, with an optional alpha grid (0..1)."""
    rgb = torch.tensor(rows, dtype=torch.float32) / 255.0
    if alpha is not None:
        rgb = torch.cat([rgb, torch.tensor(alpha, dtype=torch.float32)[..., None]], dim=-1)
    return rgb[None]


def _bytes(image: torch.Tensor) -> np.ndarray:
    return image[0].mul(255).round().to(torch.uint8).numpy()


PALETTE = _image([[(0, 0, 0), (255, 255, 255), (200, 30, 30), (30, 30, 200)]])


def test_palette_colours_are_read_once_each_in_first_appearance_order() -> None:
    palette = _image([[(10, 20, 30), (40, 50, 60), (10, 20, 30)], [(70, 80, 90), (1, 2, 3), (40, 50, 60)]],
                     alpha=[[1, 1, 1], [1, 0, 1]])

    colours = palette_module.palette_colours([palette])

    assert colours.tolist() == [[10, 20, 30], [40, 50, 60], [70, 80, 90]]


def test_a_palette_without_colours_or_with_too_many_fails() -> None:
    with pytest.raises(ValueError, match="palette"):
        palette_module.palette_colours([_image([[(1, 2, 3)]], alpha=[[0]])])
    many = torch.rand((1, 80, 80, 3))
    with pytest.raises(ValueError, match="4096"):
        palette_module.palette_colours([many])


def test_each_pixel_takes_its_nearest_palette_colour_in_oklab() -> None:
    image = _image([[(250, 250, 250), (5, 5, 5), (180, 50, 40), (60, 60, 190)]])

    outputs, receipt = palette_module.map_to_palette([image], palette_module.palette_colours([PALETTE]),
                                                     lightness_weight=1.0)

    assert _bytes(outputs[0]).tolist() == [[[255, 255, 255], [0, 0, 0], [200, 30, 30], [30, 30, 200]]]
    item = receipt["images"][0]
    assert item["coloursUsed"] == 4
    assert item["indices"] == [0, 1, 2, 3]
    assert item["meanDistance"] > 0
    assert receipt["paletteColours"] == 4
    assert receipt["space"] == "oklab"


def test_a_palette_colour_maps_onto_itself_exactly() -> None:
    colours = palette_module.palette_colours([PALETTE])
    outputs, receipt = palette_module.map_to_palette([PALETTE], colours, lightness_weight=1.4)
    assert _bytes(outputs[0]).tolist() == _bytes(PALETTE).tolist()
    assert receipt["images"][0]["maxDistance"] == 0


def test_the_lightness_weight_moves_the_choice_towards_matching_lightness() -> None:
    # a mid grey between a darker grey (its hue, not its lightness) and a warm tint (its lightness, not its hue)
    palette = palette_module.palette_colours([_image([[(100, 100, 100), (150, 120, 110)]])])
    image = _image([[(128, 128, 128)]])

    hue_first, _ = palette_module.map_to_palette([image], palette, lightness_weight=0.1)
    lightness_first, _ = palette_module.map_to_palette([image], palette, lightness_weight=4.0)

    assert _bytes(hue_first[0]).tolist() == [[[100, 100, 100]]]
    assert _bytes(lightness_first[0]).tolist() == [[[150, 120, 110]]]


def test_alpha_is_kept_and_rgb_stays_rgb() -> None:
    colours = palette_module.palette_colours([PALETTE])
    rgba = _image([[(250, 250, 250), (5, 5, 5)]], alpha=[[1.0, 0.25]])
    rgb = _image([[(250, 250, 250), (5, 5, 5)]])

    outputs, receipt = palette_module.map_to_palette([rgba, rgb], colours, lightness_weight=1.0)

    assert outputs[0].shape == (1, 1, 2, 4)
    assert outputs[0][0, :, :, 3].tolist() == [[1.0, 0.25]]
    assert outputs[1].shape == (1, 1, 2, 3)
    assert receipt["images"][0]["opaque"] == 1
    assert receipt["images"][1]["opaque"] == 2


def test_a_batch_reports_how_much_changes_from_frame_to_frame_as_a_loop() -> None:
    colours = palette_module.palette_colours([PALETTE])
    black, white = (0, 0, 0), (255, 255, 255)
    frames = [
        _image([[black, black], [black, black]], alpha=[[1, 1], [1, 0]]),
        _image([[black, white], [black, black]], alpha=[[1, 1], [1, 0]]),
        _image([[black, white], [black, black]], alpha=[[1, 1], [1, 1]]),
    ]

    _, receipt = palette_module.map_to_palette(frames, colours, lightness_weight=1.0)

    change = receipt["frameChange"]
    assert change["policy"] == "cyclic"
    # 0->1: 1 of 3 opaque pixels changes; 1->2: the corner appears, 1 of 4; 2->0: two of 4
    assert change["pairs"] == [pytest.approx(1 / 3), pytest.approx(1 / 4), pytest.approx(2 / 4)]
    assert change["mean"] == pytest.approx((1 / 3 + 1 / 4 + 2 / 4) / 3)


def test_frame_change_is_not_comparable_across_sizes() -> None:
    colours = palette_module.palette_colours([PALETTE])
    _, receipt = palette_module.map_to_palette([_image([[(0, 0, 0)]]), _image([[(0, 0, 0), (0, 0, 0)]])],
                                               colours, lightness_weight=1.0)
    assert receipt["frameChange"]["comparable"] is False


def test_large_pictures_match_a_brute_force_mapping() -> None:
    generator = torch.Generator().manual_seed(3)
    image = torch.rand((1, 180, 200, 3), generator=generator)
    colours = palette_module.palette_colours([PALETTE])

    outputs, _ = palette_module.map_to_palette([image], colours, lightness_weight=1.4)

    pixels = image[0].mul(255).round().reshape(-1, 3).numpy()
    lab = palette_module.oklab(pixels)
    target = palette_module.oklab(colours.astype(np.float64))
    distance = (((lab[:, None, :] - target[None]) ** 2) * np.array([1.4, 1.0, 1.0])).sum(-1)
    expected = colours[distance.argmin(-1)].reshape(180, 200, 3)
    assert np.array_equal(_bytes(outputs[0]), expected)


def test_node_returns_batch_list_and_receipt_with_a_masonry_preview(preview_runtime) -> None:
    node = node_module.LF_PaletteMap()
    frames = torch.rand((2, 6, 4, 4))

    result = node.on_exec(image=[frames], palette=[PALETTE], lightness_weight=[1.4], node_id=["3"])

    batch, image_list, receipt = result["result"]
    assert batch.shape == (2, 6, 4, 4)
    assert len(image_list) == 2
    assert receipt["schema"] == "lf.palette_map.receipt.v1"
    assert receipt["lightnessWeight"] == 1.4
    assert len(result["ui"]["lf_output"][0]["dataset"]["nodes"]) == 2
    event, _, node_id = preview_runtime["sent"][0]
    assert (event, node_id) == ("palettemap", "3")


def test_node_metadata_is_aligned() -> None:
    node = node_module.LF_PaletteMap
    assert node_module.NODE_CLASS_MAPPINGS == {"LF_PaletteMap": node}
    assert node.RETURN_NAMES == ("image", "image_list", "receipt")
    assert node.OUTPUT_IS_LIST == (False, True, False)
    assert len(node.RETURN_TYPES) == len(node.OUTPUT_TOOLTIPS) == 3
    assert node.INPUT_TYPES()["required"]["lightness_weight"][1]["default"] == 1.0
