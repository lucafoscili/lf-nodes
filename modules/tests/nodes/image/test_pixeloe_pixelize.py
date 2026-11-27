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

if "comfy.samplers" not in sys.modules:
    comfy_samplers = types.ModuleType("comfy.samplers")
    comfy_samplers.KSampler = type(
        "KSampler",
        (),
        {"SAMPLERS": [], "SCHEDULERS": []},
    )
    sys.modules["comfy.samplers"] = comfy_samplers

from modules.nodes.image import pixeloe_pixelize as node_module
from modules.utils.helpers.torch import pixeloe_pixelize as pixelize_module


class _StubPixelOE:
    """PixelOE's contract without PixelOE: [B,3,H,W] in, [B,3,H/p,W/p] out (cell means)."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, image, *, pixel_size, **settings):
        self.calls.append({"shape": tuple(image.shape), "pixel_size": pixel_size, **settings})
        batch, channels, height, width = image.shape
        assert height % pixel_size == 0 and width % pixel_size == 0
        return image.reshape(
            batch, channels, height // pixel_size, pixel_size, width // pixel_size, pixel_size
        ).mean(dim=(3, 5))


@pytest.fixture
def stub_pixeloe(monkeypatch: pytest.MonkeyPatch) -> _StubPixelOE:
    stub = _StubPixelOE()
    monkeypatch.setattr(pixelize_module, "load_pixeloe", lambda: (stub, "stub"))
    return stub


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


def _canvas(height: int, width: int, channels: int = 4, fill: float = 0.0) -> torch.Tensor:
    return torch.full((1, height, width, channels), fill, dtype=torch.float32)


def _figure(image: torch.Tensor, *, left: int, top: int, right: int, bottom: int,
            color=(0.8, 0.2, 0.1)) -> torch.Tensor:
    image[0, top:bottom + 1, left:right + 1, :3] = torch.tensor(color)
    if image.shape[-1] == 4:
        image[0, top:bottom + 1, left:right + 1, 3] = 1.0
    return image


def _run(images, **overrides):
    settings = dict(
        target_height=10,
        pixel_size=4,
        thickness=2,
        mode="contrast",
        color_match=True,
        alpha_source="image",
        flood_threshold=60,
        alpha_cut=0.5,
        fit="shared",
        matte="#000000",
        masks=None,
    )
    settings.update(overrides)
    sprites, _figures, receipt = pixelize_module.pixelize_sprites(images, **settings)
    return sprites, receipt


def _opaque_rows(image: torch.Tensor) -> int:
    rows = torch.nonzero((image[0, ..., 3] > 0).any(dim=1)).flatten()
    return int(rows[-1] - rows[0] + 1)


def test_a_missing_pixeloe_fails_loud_naming_its_requirements_file(monkeypatch) -> None:
    real_import = pixelize_module.importlib.import_module

    def refuse(name, *args, **kwargs):
        if name.startswith("pixeloe"):
            raise ModuleNotFoundError("No module named 'pixeloe'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(pixelize_module.importlib, "import_module", refuse)
    with pytest.raises(RuntimeError, match="requirements-pixeloe.txt"):
        pixelize_module.load_pixeloe()


def test_the_figure_stands_at_the_target_height_with_binary_alpha(stub_pixeloe) -> None:
    image = _figure(_canvas(64, 48), left=10, top=8, right=29, bottom=47)  # 40 tall, 20 wide

    outputs, receipt = _run([image], target_height=10, pixel_size=4)

    sprite = outputs[0]
    assert sprite.shape == (1, 10, 5, 4)
    assert _opaque_rows(sprite) == 10
    assert set(torch.unique(sprite[..., 3]).tolist()) <= {0.0, 1.0}
    transparent = sprite[0, ..., 3] == 0
    assert torch.all(sprite[0][transparent][:, :3] == 0)
    item = receipt["images"][0]
    assert item["box"] == {"left": 10, "top": 8, "right": 29, "bottom": 47, "width": 20, "height": 40}
    assert item["scale"] == pytest.approx(1.0)
    assert item["output"] == {"width": 5, "height": 10}
    assert receipt["targetHeight"] == 10


def test_probe_settings_reach_pixeloe_with_a_margin_of_matte_around_the_box(stub_pixeloe) -> None:
    image = _figure(_canvas(64, 48), left=10, top=8, right=29, bottom=47)

    _run([image], target_height=10, pixel_size=4, thickness=2, mode="contrast", color_match=True)

    call = stub_pixeloe.calls[0]
    # 40 x 20 box at scale 1, one 4-pixel cell of margin on every side
    assert call["shape"] == (1, 3, 48, 28)
    assert call["pixel_size"] == 4
    assert call["thickness"] == 2
    assert call["mode"] == "contrast"
    assert call["do_color_match"] is True
    assert call["do_quant"] is False
    assert call["no_post_upscale"] is True
    assert call["backend"] == "torch"


def test_a_shared_fit_scales_every_frame_by_the_batch_box_so_a_loop_never_jitters(stub_pixeloe) -> None:
    first = _figure(_canvas(64, 64), left=8, top=8, right=23, bottom=47)  # 40 tall
    second = _figure(_canvas(64, 64), left=16, top=28, right=31, bottom=47)  # 20 tall, moved right 8

    outputs, receipt = _run([first, second], target_height=12, pixel_size=2, fit="shared")

    assert outputs[0].shape == outputs[1].shape
    assert [item["scale"] for item in receipt["images"]] == [pytest.approx(12 * 2 / 40)] * 2
    assert receipt["images"][0]["box"] == receipt["images"][1]["box"]
    assert _opaque_rows(outputs[0]) == 12
    assert _opaque_rows(outputs[1]) == 6
    columns = [torch.nonzero((frame[0, ..., 3] > 0).any(dim=0)).flatten() for frame in outputs]
    # 8 source pixels at 24/40 scale are 4.8 intermediate pixels, 2.4 cells: the figure moves, it does not resize
    assert int(columns[1][0] - columns[0][0]) in (2, 3)
    assert abs(len(columns[0]) - len(columns[1])) <= 1


def test_each_fit_stands_every_picture_at_the_target_height(stub_pixeloe) -> None:
    tall = _figure(_canvas(80, 40), left=5, top=0, right=24, bottom=79)
    short = _figure(_canvas(80, 40), left=5, top=50, right=14, bottom=69)

    outputs, receipt = _run([tall, short], target_height=8, pixel_size=2, fit="each")

    assert [_opaque_rows(sprite) for sprite in outputs] == [8, 8]
    assert receipt["images"][0]["scale"] != receipt["images"][1]["scale"]


def test_each_figure_comes_out_as_cut_at_the_sources_resolution(stub_pixeloe) -> None:
    image = _canvas(48, 40, channels=3, fill=0.98)
    _figure(image, left=6, top=4, right=29, bottom=43, color=(0.3, 0.5, 0.2))

    _, figures, _ = pixelize_module.pixelize_sprites(
        [image], target_height=10, pixel_size=4, thickness=2, mode="contrast", color_match=True,
        alpha_source="corner_flood", flood_threshold=60, alpha_cut=0.5, fit="each", matte="#000000")

    figure = figures[0]
    assert figure.shape == (1, 40, 24, 4)
    assert torch.all(figure[0, ..., 3] == 1)
    assert torch.allclose(figure[0, 0, 0, :3], torch.tensor([0.3, 0.5, 0.2]))


def test_a_shared_fit_refuses_canvases_of_different_sizes(stub_pixeloe) -> None:
    with pytest.raises(ValueError, match="one canvas"):
        _run([_figure(_canvas(32, 32), left=1, top=1, right=9, bottom=9),
              _figure(_canvas(32, 40), left=1, top=1, right=9, bottom=9)], fit="shared")


def test_corner_flood_cuts_a_flat_background_and_keeps_enclosed_holes(stub_pixeloe) -> None:
    image = _canvas(48, 48, channels=3, fill=0.97)
    image[0, :, :, 0] -= torch.linspace(0, 0.05, 48)  # a soft gradient, within the threshold
    _figure(image, left=12, top=8, right=35, bottom=39, color=(0.2, 0.3, 0.7))
    image[0, 20:28, 20:28, :] = 0.97  # a hole as pale as the background, but enclosed by the figure

    outputs, receipt = _run([image], alpha_source="corner_flood", flood_threshold=60, target_height=0,
                            pixel_size=4)

    alpha = outputs[0][0, ..., 3]
    assert alpha.shape == (12, 12)
    assert alpha[0, 0] == 0 and alpha[11, 11] == 0
    assert torch.all(alpha[2:10, 3:9] == 1)  # the figure and its enclosed hole
    assert receipt["alphaSource"] == "corner_flood"
    assert receipt["floodThreshold"] == 60


def test_a_mask_gives_the_alpha_and_must_be_wired(stub_pixeloe) -> None:
    image = _canvas(32, 32, channels=3, fill=0.5)
    mask = torch.zeros((1, 32, 32))
    mask[0, 8:24, 8:16] = 1.0

    outputs, _ = _run([image], alpha_source="mask", masks=mask, target_height=8, pixel_size=2)
    assert _opaque_rows(outputs[0]) == 8

    with pytest.raises(ValueError, match="mask"):
        _run([image], alpha_source="mask", masks=None)


def test_image_alpha_on_an_rgb_picture_fails_naming_the_other_sources(stub_pixeloe) -> None:
    with pytest.raises(ValueError, match="corner_flood"):
        _run([_canvas(16, 16, channels=3)], alpha_source="image")


def test_an_empty_figure_fails_naming_its_picture(stub_pixeloe) -> None:
    with pytest.raises(ValueError, match="image 1"):
        _run([_figure(_canvas(16, 16), left=2, top=2, right=8, bottom=8), _canvas(16, 16)], fit="each")


def test_without_a_target_height_the_picture_is_pixelized_at_its_own_scale(stub_pixeloe) -> None:
    image = _figure(_canvas(30, 22), left=3, top=3, right=12, bottom=20)

    outputs, receipt = _run([image], target_height=0, pixel_size=4)

    assert outputs[0].shape == (1, 8, 6, 4)  # 30 x 22 padded to 32 x 24
    assert receipt["images"][0]["box"] is None
    assert receipt["images"][0]["scale"] == 1.0


@pytest.mark.parametrize("name, overrides", [
    ("matte", {"matte": "black"}),
    ("pixel_size", {"pixel_size": 1}),
    ("mode", {"mode": "smudge"}),
    ("alpha_source", {"alpha_source": "magic"}),
    ("fit", {"fit": "loose"}),
    ("alpha_cut", {"alpha_cut": 1.5}),
])
def test_bad_settings_fail_by_name(stub_pixeloe, name, overrides) -> None:
    with pytest.raises(ValueError, match=name):
        _run([_figure(_canvas(16, 16), left=2, top=2, right=8, bottom=8)], **overrides)


def test_the_real_pixeloe_makes_a_sprite_at_the_target_height() -> None:
    pytest.importorskip("pixeloe")
    image = _canvas(96, 64)
    _figure(image, left=16, top=6, right=47, bottom=89, color=(0.9, 0.6, 0.4))
    _figure(image, left=22, top=12, right=41, bottom=30, color=(0.2, 0.1, 0.1))

    outputs, receipt = _run([image], target_height=21, pixel_size=4)

    sprite = outputs[0]
    assert sprite.shape[1] == 21
    assert _opaque_rows(sprite) == 21
    assert torch.all((sprite >= 0) & (sprite <= 1))
    assert receipt["pixeloe"]


def test_node_returns_batch_list_and_receipt_with_a_masonry_preview(stub_pixeloe, preview_runtime) -> None:
    node = node_module.LF_PixelOE()
    first = _figure(_canvas(64, 48), left=10, top=8, right=29, bottom=47)
    second = _figure(_canvas(64, 48), left=12, top=8, right=31, bottom=47)

    result = node.on_exec(
        image=[torch.cat([first, second])],
        target_height=[10],
        pixel_size=[4],
        thickness=[2],
        mode=["contrast"],
        color_match=[True],
        alpha_source=["image"],
        flood_threshold=[60],
        alpha_cut=[0.5],
        fit=["shared"],
        matte=["#000000"],
        node_id=["7"],
    )

    batch, image_list, receipt, figure, figure_list = result["result"]
    assert batch.shape[0] == 2 and batch.shape[-1] == 4
    assert figure.shape == (2, 40, 22, 4) and len(figure_list) == 2
    assert len(image_list) == 2 and image_list[0].shape[0] == 1
    assert receipt["schema"] == "lf.pixeloe_pixelize.receipt.v1"
    payload = result["ui"]["lf_output"][0]
    assert len(payload["dataset"]["nodes"]) == 2
    event, sent_payload, node_id = preview_runtime["sent"][0]
    assert (event, node_id) == ("pixeloe", "7")
    assert sent_payload["receipt"] == receipt
    # small sprites are previewed enlarged by a whole factor, nearest
    assert preview_runtime["saved"][0][1][1] == 10 * 25


def test_node_metadata_is_aligned() -> None:
    node = node_module.LF_PixelOE
    assert node_module.NODE_CLASS_MAPPINGS == {"LF_PixelOE": node}
    assert node.RETURN_NAMES == ("image", "image_list", "receipt", "figure", "figure_list")
    assert node.OUTPUT_IS_LIST == (False, True, False, False, True)
    assert len(node.RETURN_TYPES) == len(node.OUTPUT_TOOLTIPS) == 5
    inputs = node.INPUT_TYPES()
    assert inputs["required"]["pixel_size"][1]["default"] == 4
    assert inputs["required"]["thickness"][1]["default"] == 2
    assert inputs["required"]["mode"][1]["default"] == "contrast"
    assert inputs["required"]["color_match"][1]["default"] is True
    assert inputs["required"]["flood_threshold"][1]["default"] == 60
    assert "mask" in inputs["optional"]
