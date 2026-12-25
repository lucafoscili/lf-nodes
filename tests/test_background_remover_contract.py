"""Contract test for LF_BackgroundRemover batch/list outputs, with a stand-in for its models."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
import torch

from modules.nodes.filters import background_remover as node_module
from modules.nodes.filters.background_remover import LF_BackgroundRemover
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.constants import Input

MODEL_INPUTS = ("diffusion_model", "text_encoder", "vae")
OUTPUT_NAMES = ("image", "image_list", "cutout_list", "mask", "mask_list", "stats", "cutout")


def compare_row(before: str, after: str, index: int) -> dict:
    return {
        "id": f"image_{index + 1}",
        "cells": {
            "lfImage": {"lfValue": before},
            "lfImage_after": {"lfValue": after},
        },
    }


def removed(image: torch.Tensor) -> tuple[torch.Tensor, dict]:
    """What the stand-in makes of a picture: its mark, the first pixel's red, names its cutout and its mask."""

    alpha = torch.full((*image.shape[:-1], 1), 0.75, dtype=image.dtype)
    marker = float(image[0, 0, 0, 0])
    return image + 0.1, {
        "cutout_tensor": torch.cat((image, alpha), dim=-1),
        "mask_tensor": alpha[..., 0],
        "stats": {"marker": marker},
        "cutout": f"input-cutout-{marker}",
        "mask": f"input-mask-{marker}",
    }


@pytest.fixture
def backend(monkeypatch) -> SimpleNamespace:
    """Stand-ins for the model's session, its effect and the previews of a comparison."""

    held = SimpleNamespace(session_events=[], session_inputs=[], effect_calls=[])
    remover = object()

    @contextmanager
    def session(model, **kwargs):
        held.session_events.append(("open", model))
        held.session_inputs.append(kwargs)
        try:
            yield remover
        finally:
            held.session_events.append(("close", model))

    def apply_filter(image, **settings):
        assert settings.pop("remover") is remover
        held.effect_calls.append(settings)
        return removed(image)

    monkeypatch.setattr(node_module, "background_removal_session", session)
    monkeypatch.setattr(node_module, "background_remover_effect", apply_filter)
    monkeypatch.setattr(node_module, "create_cached_compare_node",
                        lambda _before, _after, *, index: compare_row(f"before-{index}", f"after-{index}", index))
    monkeypatch.setattr(node_module, "create_compare_node", compare_row)
    return held


@pytest.mark.parametrize("model", ["u2net", "RMBG-2.0"])
def test_background_remover_preserves_published_outputs_and_appends_cutout_batch(heard, backend, model) -> None:
    first = torch.full((4, 5, 3), 0.2)
    second = torch.full((4, 5, 3), 0.6)
    image_batch = torch.stack((first, second))

    response = run_node(
        LF_BackgroundRemover,
        image=[image_batch],
        transparent_background=[True],
        background_color=["#000000"],
        model=[model],
        node_id=["bg-node"],
    )

    assert set(response) == {"ui", "result"}
    result = response["result"]
    assert len(result) == 7
    composite_batch, composite_list, cutout_list, mask_batch, mask_list, stats, cutout_batch = result
    assert composite_batch.shape == (2, 4, 5, 3)
    assert [tuple(image.shape) for image in composite_list] == [
        (1, 4, 5, 3),
        (1, 4, 5, 3),
    ]
    assert [tuple(image.shape) for image in cutout_list] == [
        (1, 4, 5, 4),
        (1, 4, 5, 4),
    ]
    assert cutout_batch.shape == (2, 4, 5, 4)
    assert mask_batch.shape == (2, 4, 5)
    assert [tuple(mask.shape) for mask in mask_list] == [(1, 4, 5), (1, 4, 5)]
    assert torch.equal(composite_batch, image_batch + 0.1)
    assert torch.equal(cutout_batch[..., :3], image_batch)
    assert torch.equal(mask_batch, torch.full((2, 4, 5), 0.75))
    markers = [float(first[0, 0, 0]), float(second[0, 0, 0])]
    assert stats == {"runs": [{"marker": marker, "index": index} for index, marker in enumerate(markers)]}
    payload = {"dataset": {"nodes": [
        compare_row("before-0", "after-0", 0),
        compare_row(f"input-cutout-{markers[0]}", f"input-mask-{markers[0]}", 1),
        compare_row("before-2", "after-2", 2),
        compare_row(f"input-cutout-{markers[1]}", f"input-mask-{markers[1]}", 3),
    ]}}
    assert response["ui"] == {"lf_output": [payload]}
    assert heard == [("lf-backgroundremover", {**payload, "node": "bg-node"})]
    assert backend.session_events == [("open", model), ("close", model)]
    assert len(backend.effect_calls) == 2
    assert all(call == {
        "transparent_background": True,
        "background_color": "#000000",
        "model_name": model,
    } for call in backend.effect_calls)

    assert tuple(LF_BackgroundRemover.RETURN_TYPES) == (
        Input.IMAGE,
        Input.IMAGE,
        Input.IMAGE,
        Input.MASK,
        Input.MASK,
        Input.JSON,
        Input.IMAGE,
    )
    assert tuple(LF_BackgroundRemover.RETURN_NAMES) == OUTPUT_NAMES
    assert tuple(LF_BackgroundRemover.OUTPUT_IS_LIST) == (
        False,
        True,
        True,
        False,
        True,
        False,
        False,
    )


def test_background_remover_only_appends_model_choice_to_published_schema():
    schema = LF_BackgroundRemover.INPUT_TYPES()
    assert list(schema["required"]) == ["image", "transparent_background", "background_color", "model"]
    assert schema["required"]["image"][0] == Input.IMAGE
    assert schema["required"]["transparent_background"][0] == Input.BOOLEAN
    assert schema["required"]["transparent_background"][1]["default"] is True
    assert schema["required"]["background_color"][0] == Input.STRING
    assert schema["required"]["background_color"][1]["default"] == "#000000"
    assert schema["required"]["model"][1]["options"] == [
        "u2net", "u2netp", "u2net_human_seg", "silueta", "isnet-general-use", "isnet-anime", "RMBG-2.0", "RMBG-3.0",
    ]
    assert schema["required"]["model"][1]["default"] == "u2net"
    assert list(schema["optional"]) == ["ui_widget", "diffusion_model", "text_encoder", "vae"]
    assert schema["optional"]["ui_widget"] == (Input.LF_COMPARE, {"default": {}})
    assert [schema["optional"][name][0] for name in MODEL_INPUTS] == [Input.MODEL, Input.CLIP, Input.VAE]
    assert schema["hidden"] == {"unique_id": ("UNIQUE_ID",)}
    assert LF_BackgroundRemover.INPUT_IS_LIST is True


@pytest.mark.parametrize(("given", "asked"), [
    pytest.param({}, (True, "#000000", "u2net"), id="nothing"),
    pytest.param({"transparent_background": [None], "background_color": [""], "model": [""]},
                 (True, "#000000", "u2net"), id="empty"),
    pytest.param({"transparent_background": [False], "background_color": ["not a colour"], "model": ["silueta"]},
                 (False, "not a colour", "silueta"), id="as-said"),
])
def test_each_setting_reaches_the_effect_as_the_node_reads_it(heard, backend, given, asked) -> None:
    run_node(LF_BackgroundRemover, image=[torch.zeros(1, 4, 5, 3)], older_input=["gone"], **given)

    (call,) = backend.effect_calls
    assert (call["transparent_background"], call["background_color"], call["model_name"]) == asked
    assert backend.session_events == [("open", asked[2]), ("close", asked[2])]


def test_rmbg2_keeps_mixed_sizes_in_order_with_one_model_session(heard, backend):
    images = [torch.full((1, height, width, 3), value) for height, width, value in (
        (4, 5, 0.2), (7, 3, 0.6), (4, 5, 0.8),
    )]
    result = run_node(LF_BackgroundRemover, image=images, model=["RMBG-2.0"])["result"]
    assert result[0].shape == (2, 4, 5, 3)
    assert [tuple(item.shape) for item in result[2]] == [(1, 4, 5, 4), (1, 7, 3, 4), (1, 4, 5, 4)]
    assert [row["marker"] for row in result[5]["runs"]] == pytest.approx([0.2, 0.6, 0.8])
    assert result[3].shape == (2, 4, 5)
    assert [tuple(item.shape) for item in result[4]] == [(1, 4, 5), (1, 7, 3), (1, 4, 5)]
    assert result[6].shape == (2, 4, 5, 4)
    assert backend.session_events == [("open", "RMBG-2.0"), ("close", "RMBG-2.0")]
    assert len(heard) == 1


def test_a_picture_with_no_stats_or_previews_still_has_its_row(monkeypatch, heard, backend) -> None:
    def bare(image, **_settings):
        composite, payload = removed(image)
        return composite, {name: payload[name] for name in ("cutout_tensor", "mask_tensor", "cutout")}

    monkeypatch.setattr(node_module, "background_remover_effect", bare)

    response = run_node(LF_BackgroundRemover, image=[torch.zeros(2, 4, 5, 3)])

    assert response["result"][5] == {"runs": [{"index": 0}, {"index": 1}]}
    assert response["ui"]["lf_output"][0]["dataset"]["nodes"] == [
        compare_row("before-0", "after-0", 0), compare_row("before-1", "after-1", 1),
    ]  # without a mask preview there is no second row for a picture


def fails(*_args, **_kwargs):
    raise RuntimeError("inference failed")


def lacks_its_mask(image, **_settings):
    composite, payload = removed(image)
    return composite, {name: value for name, value in payload.items() if name != "mask_tensor"}


@pytest.mark.parametrize(("effect", "words"), [
    pytest.param(fails, "inference failed", id="the-model-fails"),
    pytest.param(lacks_its_mask, "Background remover filter response missing required tensors.", id="no-mask"),
])
def test_rmbg2_releases_session_when_processing_fails(monkeypatch, heard, backend, effect, words):
    monkeypatch.setattr(node_module, "background_remover_effect", effect)
    with pytest.raises(RuntimeError, match=words):
        run_node(LF_BackgroundRemover, image=[torch.zeros(1, 4, 5, 3)], model=["RMBG-2.0"])
    assert backend.session_events == [("open", "RMBG-2.0"), ("close", "RMBG-2.0")]
    assert heard == []


def test_no_picture_is_refused_before_a_model_is_opened(heard, backend) -> None:
    with pytest.raises(RuntimeError, match="No images provided for background removal."):
        run_node(LF_BackgroundRemover, image=[])

    assert backend.session_events == [] and heard == []


def test_rmbg3_session_gets_every_image_and_the_three_models_up_front(heard, backend):
    images = [torch.full((1, 4, 5, 3), value) for value in (0.2, 0.6)]
    models = {"diffusion_model": object(), "text_encoder": object(), "vae": object()}
    run_node(LF_BackgroundRemover, image=images, model=["RMBG-3.0"],
             **{name: [value] for name, value in models.items()})
    assert backend.session_events == [("open", "RMBG-3.0"), ("close", "RMBG-3.0")]
    (given,) = backend.session_inputs
    assert len(given["images"]) == 2
    assert all(torch.equal(image, source) for image, source in zip(given["images"], images))
    assert {name: given[name] for name in models} == models


def test_unconnected_models_reach_the_session_as_none(heard, backend):
    run_node(LF_BackgroundRemover, image=[torch.zeros(1, 4, 5, 3)], model=["u2net"])
    (given,) = backend.session_inputs
    assert {name: given[name] for name in MODEL_INPUTS} == {name: None for name in MODEL_INPUTS}
