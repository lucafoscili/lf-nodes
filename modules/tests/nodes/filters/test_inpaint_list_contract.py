from __future__ import annotations

import pytest
import torch

from modules.nodes.filters import _inpaint
from modules.nodes.filters.inpaint import LF_Inpaint
from modules.nodes.filters.inpaint_advanced import LF_InpaintAdvanced
from modules.tests.page import compared, heard, previews  # noqa: F401 (fixtures)
from modules.tests.run_node import run_node
from modules.utils.filters import inpaint as inpaint_filter

# (node, what its widgets hold as a list-mode graph hands them over)
WIDGETS = [
    pytest.param(
        LF_Inpaint,
        {
            "steps": [8],
            "denoise_percentage": [40.0],
            "cfg": [1.0],
            "sampler": ["euler"],
            "scheduler": ["normal"],
            "upsample_target": [0],
        },
        id="simple",
    ),
    pytest.param(
        LF_InpaintAdvanced,
        {
            "steps": [8],
            "denoise": [0.4],
            "cfg": [1.0],
            "sampler": ["euler"],
            "scheduler": ["normal"],
            "seed": [42],
            "roi_auto": [True],
            "roi_padding": [0],
            "roi_align": [8],
            "roi_align_auto": [False],
            "roi_min_size": [1],
            "dilate": [0],
            "feather": [0],
            "upsample_target": [0],
        },
        id="advanced",
    ),
]
# What a node must have beside its pictures and models.
MUST = {
    LF_Inpaint: {"steps": [8], "denoise_percentage": [40.0], "cfg": [1.0]},
    LF_InpaintAdvanced: {"steps": [8], "denoise": [0.4], "cfg": [1.0], "sampler": ["euler"], "scheduler": ["normal"],
                         "seed": [42]},
}
NO_PROMPTS = {"positive_prompt": "", "negative_prompt": "", "positive_conditioning": None,
              "negative_conditioning": None}


def stand_in(monkeypatch, fake) -> None:
    """``fake`` in place of the inpainting itself, which wants a model."""

    monkeypatch.setattr(_inpaint, "apply_inpaint_filter_tensor", fake)


@pytest.fixture
def calls(monkeypatch) -> list[dict]:
    """What each picture is inpainted with; it comes out darker by half."""

    asked: list[dict] = []

    def fake(**kwargs):
        asked.append(kwargs)
        return kwargs["image"] * 0.5, {}

    stand_in(monkeypatch, fake)
    return asked


def models() -> dict[str, list]:
    return {"model": [object()], "clip": [object()], "vae": [object()]}


@pytest.mark.parametrize(("node", "controls"), WIDGETS)
def test_inpaint_nodes_preserve_semantic_conditioning_in_true_list_mode(heard, previews, calls, node, controls) -> None:
    images = torch.zeros((2, 3, 4, 3), dtype=torch.float32)
    masks = torch.ones((2, 3, 4), dtype=torch.float32)
    given = models()
    positive = [[torch.tensor([1.0]), {"label": "positive"}]]
    negative = [[torch.tensor([0.0]), {"label": "negative"}]]

    response = run_node(
        node,
        image=[images],
        mask=[masks],
        positive_prompt=["edit"],
        negative_prompt=[""],
        positive_conditioning=[positive],
        negative_conditioning=[negative],
        **given,
        **controls,
    )

    assert node.INPUT_IS_LIST is True
    assert len(response["result"][1]) == 2
    assert len(calls) == 2
    assert all(call[name] is given[name][0] for call in calls for name in ("model", "clip", "vae"))
    assert all(call["settings"]["positive_conditioning"] is positive for call in calls)
    assert all(call["settings"]["negative_conditioning"] is negative for call in calls)


@pytest.mark.parametrize(("node", "settings"), [
    pytest.param(
        LF_Inpaint,
        {"steps": 8, "denoise": 0.4, "cfg": 1.0, "sampler": "dpmpp_2m", "scheduler": "karras", **NO_PROMPTS,
         "upsample_target": 0},
        id="simple",
    ),
    pytest.param(
        LF_InpaintAdvanced,
        {"steps": 8, "denoise": 0.4, "cfg": 1.0, "sampler": "euler", "scheduler": "normal", "seed": 42, **NO_PROMPTS,
         "roi_auto": True, "roi_padding": 32, "roi_align": 8, "roi_align_auto": False, "roi_min_size": 64, "dilate": 0,
         "feather": 0, "upsample_target": 0},
        id="advanced",
    ),
])
def test_a_graph_with_no_more_than_it_must_have_gets_the_nodes_own_fallbacks(heard, previews, calls, node,
                                                                            settings) -> None:
    run_node(node, image=[torch.zeros(1, 3, 4, 3)], mask=[torch.ones(1, 3, 4)], older_input=["gone"], **models(),
             **MUST[node])

    (call,) = calls
    assert call["settings"] == settings
    assert [type(value) for value in call["settings"].values()] == [type(value) for value in settings.values()]


@pytest.mark.parametrize(("node", "given", "asked"), [
    pytest.param(
        LF_Inpaint,
        {"steps": [3.9], "denoise_percentage": [150], "cfg": [2], "sampler": ["heun"], "scheduler": ["simple"],
         "positive_prompt": ["a"], "negative_prompt": ["b"], "upsample_target": [512.7]},
        {"steps": 3, "denoise": 1.0, "cfg": 2.0, "sampler": "heun", "scheduler": "simple", "positive_prompt": "a",
         "negative_prompt": "b", "positive_conditioning": None, "negative_conditioning": None, "upsample_target": 512},
        id="simple",
    ),
    pytest.param(
        LF_Inpaint,
        {"steps": [1], "denoise_percentage": [-5.0], "cfg": [0.0], "sampler": None, "scheduler": None,
         "positive_prompt": None, "negative_prompt": [None]},
        {"steps": 1, "denoise": 0.0, "cfg": 0.0, "sampler": "dpmpp_2m", "scheduler": "karras", "positive_prompt": "",
         "negative_prompt": None, "positive_conditioning": None, "negative_conditioning": None, "upsample_target": 0},
        id="simple-nothing",
    ),
    pytest.param(
        LF_InpaintAdvanced,
        {"steps": [3.9], "denoise": [2], "cfg": [2], "sampler": ["heun"], "scheduler": ["simple"], "seed": [-1],
         "positive_prompt": ["a"], "negative_prompt": ["b"], "roi_auto": [0], "roi_padding": [1.5], "roi_align": [2.5],
         "roi_align_auto": [1], "roi_min_size": [3.5], "dilate": [4.5], "feather": [5.5], "upsample_target": [512.7]},
        {"steps": 3, "denoise": 2.0, "cfg": 2.0, "sampler": "heun", "scheduler": "simple", "seed": -1,
         "positive_prompt": "a", "negative_prompt": "b", "positive_conditioning": None, "negative_conditioning": None,
         "roi_auto": False, "roi_padding": 1, "roi_align": 2, "roi_align_auto": True, "roi_min_size": 3, "dilate": 4,
         "feather": 5, "upsample_target": 512},
        id="advanced",
    ),
])
def test_each_setting_reaches_the_inpainting_as_the_node_reads_it(heard, previews, calls, node, given, asked) -> None:
    run_node(node, image=[torch.zeros(1, 3, 4, 3)], mask=[torch.ones(1, 3, 4)], **models(), **given)

    (call,) = calls
    assert call["settings"] == asked
    assert [type(value) for value in call["settings"].values()] == [type(value) for value in asked.values()]


@pytest.mark.parametrize(("node", "controls"), WIDGETS)
def test_an_inpaint_gives_its_pictures_and_shows_each_beside_its_source(heard, previews, calls, node, controls) -> None:
    images = [torch.full((1, 3, 4, 3), 0.8), torch.full((1, 5, 2, 3), 0.6), torch.full((1, 3, 4, 3), 0.4)]
    masks = [torch.full((1, 3, 4), 0.1), torch.full((1, 5, 2), 0.2), torch.full((1, 3, 4), 0.3)]

    response = run_node(node, node_id=["7"], image=images, mask=masks, **models(), **controls)

    batch, image_list = response["result"]
    assert torch.equal(batch, torch.cat((images[0], images[2])) * 0.5)
    assert all(torch.equal(out, source * 0.5) for out, source in zip(image_list, images, strict=True))
    assert all(call["mask"].equal(mask) for call, mask in zip(calls, masks, strict=True))
    payload = {"dataset": {"nodes": compared(3)}}
    assert response["ui"] == {"lf_output": [payload]}
    assert heard == [(f"lf-{node.__name__.removeprefix('LF_').lower()}", {**payload, "node": "7"})]


@pytest.mark.parametrize(("node", "controls"), WIDGETS)
def test_one_mask_serves_every_picture(heard, previews, calls, node, controls) -> None:
    mask = torch.ones(1, 3, 4)

    run_node(node, image=[torch.zeros(3, 3, 4, 3)], mask=[mask], **models(), **controls)

    assert len(calls) == 3 and all(call["mask"].equal(mask) for call in calls)


@pytest.mark.parametrize(("node", "controls"), WIDGETS)
@pytest.mark.parametrize(("given", "words"), [
    pytest.param({"model": [None]}, "Model, CLIP and VAE are required.", id="no-model"),
    pytest.param({"clip": [None]}, "Model, CLIP and VAE are required.", id="no-clip"),
    pytest.param({"vae": [None]}, "Model, CLIP and VAE are required.", id="no-vae"),
    pytest.param({"mask": None}, "Mask is required for inpaint filter node.", id="no-mask"),
    pytest.param({"mask": [torch.ones(2, 3, 4)]},
                 r"Mask count mismatch: got 2 mask\(s\) for 3 image\(s\). Provide one mask \(broadcast\) or one per image.",
                 id="two-masks"),
])
def test_an_inpaint_refuses_what_it_cannot_work_with(heard, previews, calls, node, controls, given, words) -> None:
    said = {"image": [torch.zeros(3, 3, 4, 3)], "mask": [torch.ones(1, 3, 4)], **models(), **controls, **given}

    with pytest.raises(ValueError, match=words):
        run_node(node, **said)

    assert calls == [] and heard == [] and previews == []


@pytest.mark.parametrize(("node", "words"), [
    pytest.param(LF_Inpaint, "Model, CLIP and VAE are required.", id="simple"),
    pytest.param(LF_InpaintAdvanced, "Mask is required for inpaint filter node.", id="advanced"),
])
def test_with_neither_mask_nor_model_each_node_names_what_it_looks_at_first(node, words) -> None:
    with pytest.raises(ValueError, match=words):
        run_node(node, image=[torch.zeros(1, 3, 4, 3)], mask=None, model=[None], clip=[None], vae=[None], **MUST[node])


def test_tensor_inpaint_treats_a_zero_mask_as_a_model_free_noop(monkeypatch) -> None:
    image = torch.tensor([[[[0.2, 0.4, 0.6, 0.8]]]], dtype=torch.float32)
    mask = torch.zeros((1, 1, 1), dtype=torch.float32)

    def fail_if_sampled(**_kwargs):
        raise AssertionError("an empty mask must not enter the diffusion/VAE path")

    monkeypatch.setattr(inpaint_filter, "perform_inpaint", fail_if_sampled)

    processed, info = inpaint_filter.apply_inpaint_filter_tensor(
        image=image,
        mask=mask,
        model=object(),
        clip=object(),
        vae=object(),
        settings={},
    )

    assert torch.equal(processed, image)
    assert processed.shape == (1, 1, 1, 4)
    assert info == {"status": "noop", "reason": "empty_mask"}


def test_zero_source_mask_still_allows_an_explicit_outpaint_band(monkeypatch) -> None:
    image = torch.full((1, 16, 16, 3), 0.25, dtype=torch.float32)
    mask = torch.zeros((1, 16, 16), dtype=torch.float32)
    sampled_masks = []

    def fake_sample(*, image, mask, **_kwargs):
        sampled_masks.append(mask.clone())
        return image

    monkeypatch.setattr(inpaint_filter, "perform_inpaint", fake_sample)

    processed, info = inpaint_filter.apply_inpaint_filter_tensor(
        image=image,
        mask=mask,
        model=object(),
        clip=object(),
        vae=object(),
        settings={
            "outpaint_amount": 8,
            "outpaint_top": True,
            "roi_auto": False,
            "dilate": 0,
            "feather": 0,
            "apply_unsharp_mask": False,
        },
    )

    assert len(sampled_masks) == 1
    assert bool((sampled_masks[0] > 0.5).any())
    assert processed.shape == (1, 24, 16, 3)
    assert info.get("status") != "noop"


@pytest.mark.parametrize(("node", "controls"), WIDGETS)
def test_inpaint_nodes_share_the_zero_mask_noop_contract(monkeypatch, heard, previews, node, controls) -> None:
    image = torch.tensor([[[[0.1, 0.3, 0.7]]]], dtype=torch.float32)
    mask = torch.zeros((1, 1, 1), dtype=torch.float32)

    def fail_if_sampled(**_kwargs):
        raise AssertionError("an empty mask must not enter the diffusion/VAE path")

    monkeypatch.setattr(inpaint_filter, "perform_inpaint", fail_if_sampled)

    response = run_node(node, image=[image], mask=[mask], **models(), **controls)

    primary_batch, image_list = response["result"]
    assert torch.equal(primary_batch, image)
    assert len(image_list) == 1
    assert torch.equal(image_list[0], image)
