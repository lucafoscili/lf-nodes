from __future__ import annotations

import sys
import types
from types import SimpleNamespace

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

# Keep this focused CPU tensor test independent from Comfy's optional CUDA
# sampler stack during module import.
if "comfy.samplers" not in sys.modules:
    comfy_samplers = types.ModuleType("comfy.samplers")
    comfy_samplers.KSampler = type(
        "KSampler",
        (),
        {"SAMPLERS": [], "SCHEDULERS": []},
    )
    sys.modules["comfy.samplers"] = comfy_samplers

from modules.nodes.image import normalize_sprite_batch as normalizer_module
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.helpers.ui import generated_preview


@pytest.fixture
def preview_runtime(monkeypatch: pytest.MonkeyPatch, tmp_path, heard):
    saved_paths = []

    def cache_generated_preview(image):
        path = tmp_path / f"preview_{len(saved_paths)}.png"
        saved_paths.append(path)
        pixels = image[0].clamp(0, 1).mul(255).round().to(torch.uint8).numpy()
        Image.fromarray(pixels).save(path, format="PNG")
        return SimpleNamespace(
            url=f"/view?filename={path.name}&type=input&subfolder=preview",
        )

    monkeypatch.setattr(
        generated_preview, "cache_generated_preview", cache_generated_preview
    )
    return {"saved_paths": saved_paths, "sent": heard}


def _rgba_batch(frame_count: int, height: int, width: int) -> torch.Tensor:
    return torch.zeros((frame_count, height, width, 4), dtype=torch.float32)


def _paint(
    batch: torch.Tensor,
    frame: int,
    *,
    left: int,
    top: int,
    right: int,
    bottom: int,
    color: tuple[float, float, float] = (1.0, 0.25, 0.0),
) -> None:
    batch[frame, top : bottom + 1, left : right + 1, :3] = torch.tensor(color)
    batch[frame, top : bottom + 1, left : right + 1, 3] = 1.0


def _bounds(frame: torch.Tensor) -> tuple[int, int, int, int]:
    positions = torch.nonzero(frame[..., 3] > 1.0 / 255.0, as_tuple=False)
    assert positions.numel() > 0
    return (
        int(positions[:, 1].min()),
        int(positions[:, 0].min()),
        int(positions[:, 1].max()),
        int(positions[:, 0].max()),
    )


def test_one_reference_scale_is_applied_to_the_whole_batch() -> None:
    source = _rgba_batch(2, 12, 12)
    _paint(source, 0, left=4, top=4, right=7, bottom=7)
    _paint(source, 1, left=2, top=2, right=7, bottom=7)

    output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=32,
        canvas_height=32,
        target_reference_alpha_height=8,
        bottom_padding=2,
        reference_frame_index=0,
    )

    assert output.shape == (2, 32, 32, 4)
    assert receipt["uniformScale"] == {
        "numerator": 8,
        "denominator": 4,
        "resizedCanvasWidth": 24,
        "resizedCanvasHeight": 24,
        "filter": "bicubic_antialiased_premultiplied_alpha",
    }
    assert receipt["targetReferenceAlphaHeight"] == 8
    assert receipt["scaledReferenceAlphaBounds"]["height"] == (
        receipt["frames"][0]["scaledAlphaBounds"]["height"]
    )
    scaled_heights = [
        frame["scaledAlphaBounds"]["height"] for frame in receipt["frames"]
    ]
    assert scaled_heights[1] > scaled_heights[0]
    assert scaled_heights[1] / scaled_heights[0] == pytest.approx(1.5, abs=0.2)
    assert {
        frame["translation"]["x"] for frame in receipt["frames"]
    } == {receipt["horizontalPlacement"]["translation"]}
    assert receipt["sourceCanvases"] == [
        {"index": 0, "width": 12, "height": 12, "channels": 4},
        {"index": 1, "width": 12, "height": 12, "channels": 4},
    ]
    assert all(
        plan["changed"] is False
        for plan in receipt["canvasNormalization"]["frames"]
    )
    assert receipt["frames"][0]["sourceAlphaBounds"] == receipt["frames"][0][
        "originalSourceAlphaBounds"
    ]


def test_different_whole_canvases_are_contained_in_reference_canvas_without_crop() -> None:
    front = _rgba_batch(1, 20, 10)
    profile = _rgba_batch(1, 10, 20)
    _paint(front, 0, left=3, top=4, right=6, bottom=15, color=(1.0, 0.0, 0.0))
    _paint(
        profile,
        0,
        left=4,
        top=2,
        right=15,
        bottom=7,
        color=(0.0, 1.0, 0.0),
    )

    output, receipt = normalizer_module.normalize_sprite_batch(
        [front, profile],
        canvas_width=40,
        canvas_height=40,
        target_reference_alpha_height=20,
        bottom_padding=4,
        reference_frame_index=0,
    )

    assert output.shape == (2, 40, 40, 4)
    assert receipt["sourceCanvases"] == [
        {"index": 0, "width": 10, "height": 20, "channels": 4},
        {"index": 1, "width": 20, "height": 10, "channels": 4},
    ]
    canvas_normalization = receipt["canvasNormalization"]
    assert canvas_normalization["policy"] == (
        "reference_canvas_contain_fit_centered_transparent_padding"
    )
    assert canvas_normalization["contentPolicy"] == (
        "whole_canvas_only_alpha_bounds_not_consulted"
    )
    assert canvas_normalization["cropPolicy"] == "never"
    assert canvas_normalization["referenceCanvas"] == {
        "width": 10,
        "height": 20,
    }
    assert canvas_normalization["frames"][0] == {
        "index": 0,
        "source": {"width": 10, "height": 20},
        "resized": {"width": 10, "height": 20},
        "scale": {
            "numerator": 10,
            "denominator": 10,
            "constrainedBy": "width",
        },
        "padding": {"left": 0, "top": 0, "right": 0, "bottom": 0},
        "changed": False,
    }
    assert canvas_normalization["frames"][1] == {
        "index": 1,
        "source": {"width": 20, "height": 10},
        "resized": {"width": 10, "height": 5},
        "scale": {
            "numerator": 10,
            "denominator": 20,
            "constrainedBy": "width",
        },
        "padding": {"left": 0, "top": 7, "right": 0, "bottom": 8},
        "changed": True,
    }
    assert receipt["frames"][1]["originalSourceAlphaBounds"] == {
        "left": 4,
        "top": 2,
        "right": 15,
        "bottom": 7,
        "width": 12,
        "height": 6,
    }
    assert receipt["frames"][1]["canvasNormalizedAlphaBounds"] == receipt[
        "frames"
    ][1]["sourceAlphaBounds"]
    assert output[0, ..., 0].max().item() == pytest.approx(1.0)
    assert output[1, ..., 1].max().item() == pytest.approx(1.0)


def test_shared_x_translation_preserves_cross_frame_horizontal_delta() -> None:
    source = _rgba_batch(2, 10, 16)
    _paint(source, 0, left=3, top=2, right=6, bottom=7)
    _paint(source, 1, left=7, top=2, right=10, bottom=7)

    output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=48,
        canvas_height=20,
        target_reference_alpha_height=12,
        bottom_padding=1,
    )

    frame_0 = _bounds(output[0])
    frame_1 = _bounds(output[1])
    assert frame_1[0] - frame_0[0] == 8
    assert frame_1[2] - frame_0[2] == 8
    assert receipt["frames"][0]["translation"]["x"] == receipt["frames"][1][
        "translation"
    ]["x"]


def test_only_vertical_translation_varies_to_align_every_alpha_baseline() -> None:
    source = _rgba_batch(3, 12, 12)
    _paint(source, 0, left=4, top=2, right=7, bottom=6)
    _paint(source, 1, left=4, top=4, right=7, bottom=8)
    _paint(source, 2, left=4, top=6, right=7, bottom=10)

    output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=16,
        canvas_height=16,
        target_reference_alpha_height=5,
        bottom_padding=3,
    )

    expected_baseline = 12
    assert [_bounds(frame)[3] for frame in output] == [expected_baseline] * 3
    assert receipt["baseline"] == {
        "policy": "per_frame_alpha_bottom",
        "bottomPadding": 3,
        "targetRow": expected_baseline,
    }
    assert [frame["translation"]["y"] for frame in receipt["frames"]] == [
        6,
        4,
        2,
    ]


def test_transparent_edges_and_rgba_are_preserved() -> None:
    source = _rgba_batch(1, 8, 8)
    _paint(source, 0, left=2, top=2, right=5, bottom=5)
    source[0, 2, 2, 3] = 0.5

    output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=20,
        canvas_height=20,
        target_reference_alpha_height=8,
        bottom_padding=2,
    )

    assert output.shape[-1] == 4
    assert torch.count_nonzero(output[..., 3] == 0) > 0
    assert torch.all(output[..., :3][output[..., 3] == 0] == 0)
    assert torch.any((output[..., 3] > 0) & (output[..., 3] < 1))
    assert output[..., 3].max().item() == pytest.approx(1.0)
    assert receipt["source"]["channels"] == 4


@pytest.mark.parametrize(
    ("image", "message"),
    [
        (torch.zeros((1, 8, 8, 3)), "RGBA with 4 channels"),
        (torch.zeros((1, 8, 8, 4)), "empty alpha"),
    ],
)
def test_absent_or_empty_alpha_fails_clearly(
    image: torch.Tensor,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        normalizer_module.normalize_sprite_batch(
            image,
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=12,
            bottom_padding=2,
        )


def test_any_empty_frame_fails_instead_of_publishing_a_partial_batch() -> None:
    source = _rgba_batch(2, 8, 8)
    _paint(source, 0, left=2, top=2, right=5, bottom=5)

    with pytest.raises(ValueError, match="frame 1 has empty alpha"):
        normalizer_module.normalize_sprite_batch(
            source,
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=12,
            bottom_padding=2,
        )


def test_heterogeneous_list_requires_one_dtype_and_device() -> None:
    first = _rgba_batch(1, 8, 8)
    different_dtype = _rgba_batch(1, 6, 10).to(dtype=torch.float64)
    different_device = torch.empty((1, 6, 10, 4), device="meta")
    _paint(first, 0, left=2, top=2, right=5, bottom=5)

    with pytest.raises(TypeError, match="share one dtype"):
        normalizer_module.normalize_sprite_batch(
            [first, different_dtype],
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=8,
            bottom_padding=2,
        )

    with pytest.raises(ValueError, match="share one device"):
        normalizer_module.normalize_sprite_batch(
            [first, different_device],
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=8,
            bottom_padding=2,
        )


def test_nonfinite_frame_in_heterogeneous_list_fails_before_canvas_work() -> None:
    first = _rgba_batch(1, 8, 8)
    second = _rgba_batch(1, 6, 10)
    _paint(first, 0, left=2, top=2, right=5, bottom=5)
    _paint(second, 0, left=3, top=1, right=6, bottom=4)
    second[0, 0, 0, 0] = float("nan")

    with pytest.raises(ValueError, match=r"frame 1 contains NaN"):
        normalizer_module.normalize_sprite_batch(
            [first, second],
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=8,
            bottom_padding=2,
        )


def test_heterogeneous_source_pixel_budget_is_summed_before_canvas_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _rgba_batch(1, 8, 8)
    second = _rgba_batch(1, 7, 7)
    _paint(first, 0, left=2, top=2, right=5, bottom=5)
    _paint(second, 0, left=2, top=2, right=4, bottom=4)
    monkeypatch.setattr(normalizer_module, "MAX_BATCH_PIXELS", 100)

    with pytest.raises(ValueError, match="source image frames"):
        normalizer_module.normalize_sprite_batch(
            [first, second],
            canvas_width=8,
            canvas_height=8,
            target_reference_alpha_height=4,
            bottom_padding=2,
        )


def test_nonzero_reference_frame_owns_scale_and_horizontal_pivot() -> None:
    source = _rgba_batch(2, 12, 16)
    _paint(source, 0, left=1, top=2, right=4, bottom=9)
    _paint(source, 1, left=8, top=4, right=11, bottom=7)

    _output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=40,
        canvas_height=28,
        target_reference_alpha_height=8,
        reference_frame_index=1,
        bottom_padding=4,
    )

    assert receipt["referenceFrameIndex"] == 1
    assert receipt["uniformScale"]["numerator"] == 8
    assert receipt["uniformScale"]["denominator"] == 4
    reference = receipt["frames"][1]["translatedAlphaBounds"]
    assert reference["left"] + reference["right"] in {38, 39, 40}
    assert {
        frame["translation"]["x"] for frame in receipt["frames"]
    } == {receipt["horizontalPlacement"]["translation"]}


def test_subthreshold_alpha_is_preserved_but_does_not_define_bounds() -> None:
    source = _rgba_batch(1, 8, 8)
    _paint(source, 0, left=3, top=2, right=4, bottom=5)
    source[0, 1, 1, :3] = 0.75
    source[0, 1, 1, 3] = 1.0 / 510.0

    output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=12,
        canvas_height=12,
        target_reference_alpha_height=4,
        reference_frame_index=0,
        bottom_padding=2,
    )

    assert receipt["referenceAlphaBounds"]["left"] == 3
    assert output[..., 3].max().item() == pytest.approx(1.0)
    assert torch.any((output[..., 3] > 0) & (output[..., 3] <= 1.0 / 255.0))


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"reference_frame_index": 2}, "reference_frame_index"),
        ({"reference_frame_index": True}, "reference_frame_index"),
        ({"target_reference_alpha_height": True}, "target_reference_alpha_height"),
        (
            {"target_reference_alpha_height": 13, "bottom_padding": 4},
            "plus bottom_padding",
        ),
    ],
)
def test_invalid_geometry_options_fail_before_transform(
    overrides: dict,
    message: str,
) -> None:
    source = _rgba_batch(1, 8, 8)
    _paint(source, 0, left=2, top=2, right=5, bottom=5)
    options = {
        "canvas_width": 16,
        "canvas_height": 16,
        "target_reference_alpha_height": 8,
        "reference_frame_index": 0,
        "bottom_padding": 2,
        **overrides,
    }

    with pytest.raises(ValueError, match=message):
        normalizer_module.normalize_sprite_batch(source, **options)


def test_alpha_content_clipping_fails_instead_of_cropping_motion() -> None:
    source = _rgba_batch(2, 8, 20)
    _paint(source, 0, left=8, top=2, right=11, bottom=5)
    _paint(source, 1, left=16, top=2, right=19, bottom=5)

    with pytest.raises(ValueError, match=r"frame 1.*right"):
        normalizer_module.normalize_sprite_batch(
            source,
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=8,
            reference_frame_index=0,
            bottom_padding=2,
        )


def test_pixel_budgets_fail_before_large_allocations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _rgba_batch(2, 8, 8)
    _paint(source, 0, left=3, top=3, right=4, bottom=4)
    _paint(source, 1, left=3, top=3, right=4, bottom=4)
    monkeypatch.setattr(normalizer_module, "MAX_BATCH_PIXELS", 300)

    with pytest.raises(ValueError, match="output batch"):
        normalizer_module.normalize_sprite_batch(
            source,
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=4,
            reference_frame_index=0,
            bottom_padding=2,
        )

    monkeypatch.setattr(normalizer_module, "MAX_BATCH_PIXELS", 1_000)
    with pytest.raises(ValueError, match="resized intermediate batch"):
        normalizer_module.normalize_sprite_batch(
            source,
            canvas_width=16,
            canvas_height=16,
            target_reference_alpha_height=16,
            reference_frame_index=0,
            bottom_padding=0,
        )


def test_dense_alpha_bounds_reduce_to_rows_and_columns_before_nonzero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = torch.ones((2, 64, 96, 4), dtype=torch.float32)
    original_nonzero = torch.nonzero
    inspected_shapes: list[tuple[int, ...]] = []

    def bounded_nonzero(value, *args, **kwargs):
        inspected_shapes.append(tuple(value.shape))
        assert value.ndim == 1
        return original_nonzero(value, *args, **kwargs)

    monkeypatch.setattr(normalizer_module.torch, "nonzero", bounded_nonzero)

    output, receipt = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=96,
        canvas_height=64,
        target_reference_alpha_height=64,
        reference_frame_index=0,
        bottom_padding=0,
    )

    assert output.shape == source.shape
    assert receipt["referenceAlphaBounds"]["width"] == 96
    assert inspected_shapes
    assert set(inspected_shapes) == {(64,), (96,)}


def test_node_publishes_masonry_history_without_requiring_widget(
    preview_runtime,
) -> None:
    source = _rgba_batch(2, 8, 8)
    _paint(source, 0, left=2, top=2, right=5, bottom=5)
    _paint(source, 1, left=3, top=2, right=6, bottom=5)

    response = run_node(
        normalizer_module.LF_NormalizeSpriteBatch,
        image=source,
        canvas_width=16,
        canvas_height=16,
        target_reference_alpha_height=8,
        reference_frame_index=0,
        bottom_padding=2,
        node_id="normalizer-9",
    )

    normalized, receipt, image_list = response["result"]
    payload = response["ui"]["lf_output"][0]
    assert normalized.shape == (2, 16, 16, 4)
    assert len(image_list) == 2
    assert torch.equal(torch.cat(image_list, dim=0), normalized)
    assert payload["receipt"] is receipt
    assert payload["preview"] == {
        "displayedFrameIndices": [0, 1],
        "displayedFrameCount": 2,
        "totalFrameCount": 2,
        "truncated": False,
    }
    assert [
        node["cells"]["lfImage"]["htmlProps"]["title"]
        for node in payload["dataset"]["nodes"]
    ] == ["Normalized frame 0", "Normalized frame 1"]
    assert preview_runtime["sent"] == [
        ("lf-normalizespritebatch", {**payload, "node": "normalizer-9"})
    ]
    assert len(preview_runtime["saved_paths"]) == 2
    for path in preview_runtime["saved_paths"]:
        with Image.open(path) as preview:
            assert preview.mode == "RGBA"
            assert preview.size == (16, 16)


def test_node_accepts_image_list_and_list_wrapped_comfy_controls(
    preview_runtime,
) -> None:
    front = _rgba_batch(1, 12, 8)
    side = _rgba_batch(1, 8, 12)
    _paint(front, 0, left=2, top=2, right=5, bottom=9, color=(1.0, 0.0, 0.0))
    _paint(side, 0, left=3, top=2, right=8, bottom=5, color=(0.0, 1.0, 0.0))

    response = run_node(
        normalizer_module.LF_NormalizeSpriteBatch,
        image=[[front], [side]],
        canvas_width=[24],
        canvas_height=[24],
        target_reference_alpha_height=[16],
        reference_frame_index=[0],
        bottom_padding=[2],
        node_id="normalizer-list",
    )

    normalized, receipt, image_list = response["result"]
    assert normalized.shape == (2, 24, 24, 4)
    assert len(image_list) == 2
    assert torch.equal(torch.cat(image_list, dim=0), normalized)
    assert [canvas["width"] for canvas in receipt["sourceCanvases"]] == [8, 12]
    assert receipt["canvasNormalization"]["frames"][1]["changed"] is True
    assert preview_runtime["sent"][0][1]["node"] == "normalizer-list"


def test_receipt_and_public_node_contract_are_deterministic_and_generic() -> None:
    source = _rgba_batch(1, 8, 8)
    _paint(source, 0, left=2, top=1, right=5, bottom=6)
    first_output, first = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=16,
        canvas_height=18,
        target_reference_alpha_height=10,
        bottom_padding=2,
    )
    second_output, second = normalizer_module.normalize_sprite_batch(
        source.clone(),
        canvas_width=16,
        canvas_height=18,
        target_reference_alpha_height=10,
        bottom_padding=2,
    )

    assert torch.equal(first_output, second_output)
    assert first == second
    assert first["schema"] == "lf.sprite_batch_normalizer.receipt.v1"
    assert first["boundsPolicy"] == (
        "all_alpha_content_including_props_and_shadows"
    )
    assert first["subthresholdAlphaPolicy"] == (
        "preserved_but_ignored_for_geometry"
    )
    assert first["contentClippingPolicy"] == "fail"
    assert first["targetHeightPolicy"] == (
        "nominal_scale_before_bicubic_rasterization"
    )
    schema = normalizer_module.LF_NormalizeSpriteBatch.INPUT_TYPES()
    assert list(schema["required"]) == [
        "image",
        "canvas_width",
        "canvas_height",
        "target_reference_alpha_height",
        "reference_frame_index",
        "bottom_padding",
    ]
    assert schema["required"]["reference_frame_index"][1]["default"] == 0
    assert schema["optional"]["ui_widget"][0] == "LF_MASONRY"
    assert schema["hidden"] == {
        "unique_id": ("UNIQUE_ID",), "prompt": ("PROMPT",), "extra_pnginfo": ("EXTRA_PNGINFO",)}
    assert normalizer_module.LF_NormalizeSpriteBatch.INPUT_IS_LIST is True
    assert normalizer_module.LF_NormalizeSpriteBatch.OUTPUT_NODE is True
    assert tuple(normalizer_module.LF_NormalizeSpriteBatch.RETURN_TYPES) == (
        "IMAGE",
        "JSON",
        "IMAGE",
    )
    assert tuple(normalizer_module.LF_NormalizeSpriteBatch.RETURN_NAMES) == (
        "image",
        "receipt",
        "image_list",
    )
    assert tuple(normalizer_module.LF_NormalizeSpriteBatch.OUTPUT_IS_LIST) == (
        False,
        False,
        True,
    )
    assert normalizer_module.NODE_CLASS_MAPPINGS == {
        "LF_NormalizeSpriteBatch": normalizer_module.LF_NormalizeSpriteBatch,
    }


def test_an_opaque_figure_scaled_stays_opaque_to_the_last_level() -> None:
    source = _rgba_batch(1, 1216, 832)
    _paint(source, 0, left=100, top=100, right=699, bottom=1099, color=(0.8, 0.5, 0.3))

    output, _ = normalizer_module.normalize_sprite_batch(
        source,
        canvas_width=1024,
        canvas_height=1024,
        target_reference_alpha_height=896,
        bottom_padding=32,
        reference_frame_index=0,
    )

    alpha = output[0, ..., 3]
    inside = alpha[torch.nonzero(alpha > 0.5, as_tuple=True)]
    saved = (inside * 255.0).clamp(0, 255).to(torch.uint8)  # as SaveImage writes it, truncating
    assert float((saved == 255).float().mean()) > 0.99


def test_a_loop_of_every_frame_of_a_five_second_cycle_fits_the_batch_budget() -> None:
    # 120 frames of an 832 x 1216 shot (a five-second cycle at 24 fps, every frame kept) and their 1024 px canvases
    normalizer_module._validate_total_pixel_budget(120 * 832 * 1216, "source image frames")
    normalizer_module._validate_pixel_budget(120, 1024, 1024, "normalized sprite frames")
    with pytest.raises(ValueError, match="safety limit"):
        normalizer_module._validate_pixel_budget(1000, 1024, 1024, "normalized sprite frames")
