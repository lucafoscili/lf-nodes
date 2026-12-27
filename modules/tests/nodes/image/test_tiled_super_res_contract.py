from __future__ import annotations

import copy
import re
import sys
from types import SimpleNamespace

import pytest
import torch
import torch.nn.functional as F

from modules.nodes.image import tiled_super_res
from modules.tests.run_node import run_node
from modules.utils.helpers.ui.create_compare_node import create_compare_node


class _FakeUpscaler:
    scale = 2.0

    def __init__(self) -> None:
        self.calls: list[tuple[int, ...]] = []
        self.model = self

    def __call__(self, image: torch.Tensor) -> torch.Tensor:
        self.calls.append(tuple(image.shape))
        return F.interpolate(image, scale_factor=2, mode="nearest")

    def to(self, _device):
        return self


class _PreviewStream:
    def __init__(self, **kwargs) -> None:
        self.input_url = ""

    def save_preview(self, *_args, **_kwargs) -> str:
        return "/preview"

    def update_compare(self, *_args, **_kwargs) -> None:
        return None

    def emit(self) -> None:
        return None


def test_tiled_super_res_sends_only_rgb_to_model_and_preserves_alpha(
    monkeypatch,
) -> None:
    rgba = torch.zeros((1, 2, 3, 4), dtype=torch.float32)
    rgba[..., :3] = 0.25
    rgba[..., 3] = 0.4
    rgb = torch.full((1, 2, 3, 3), 0.75, dtype=torch.float32)
    upscaler = _FakeUpscaler()
    sharpen_shapes: list[tuple[int, ...]] = []

    monkeypatch.setattr(
        tiled_super_res.model_management,
        "get_torch_device",
        lambda: torch.device("cpu"),
        raising=False,
    )
    monkeypatch.setattr(
        tiled_super_res.model_management,
        "module_size",
        lambda _model: 0,
        raising=False,
    )
    monkeypatch.setattr(
        tiled_super_res.model_management,
        "get_free_memory",
        lambda _device: 10**12,
        raising=False,
    )
    monkeypatch.setattr(
        tiled_super_res.model_management,
        "free_memory",
        lambda *_args: None,
        raising=False,
    )
    monkeypatch.setattr(tiled_super_res, "ComparePreviewStream", _PreviewStream)
    monkeypatch.setattr(
        tiled_super_res,
        "cache_generated_preview",
        lambda *_args, **_kwargs: SimpleNamespace(url="/input"),
    )
    monkeypatch.setattr(
        tiled_super_res.LF_TiledSuperRes,
        "_save_compare_images",
        staticmethod(lambda *_args, **_kwargs: ("/clean", "/debug")),
    )

    def fake_sharpen(image: torch.Tensor, **_kwargs) -> torch.Tensor:
        sharpen_shapes.append(tuple(image.shape))
        return image

    monkeypatch.setattr(tiled_super_res, "unsharp_mask_effect", fake_sharpen)

    response = run_node(
        tiled_super_res.LF_TiledSuperRes,
        image=[rgba, rgb],
        upscale_model=[upscaler],
        target_long_edge=[0],
        tile_count=[1],
        sharpen=[0.25],
        node_id="super-res",
    )
    primary, image_list, stats = response["result"]

    assert all(shape[1] == 3 for shape in upscaler.calls)
    assert sharpen_shapes == [(1, 4, 6, 3), (1, 4, 6, 3)]
    assert [image.shape[-1] for image in image_list] == [4, 3]
    torch.testing.assert_close(
        image_list[0][..., 3],
        torch.full((1, 4, 6), 0.4),
    )
    assert primary.shape == (1, 4, 6, 4)
    assert [row["alpha_policy"] for row in stats["runs"]] == [
        "preserve",
        "opaque",
    ]


# What the node gives and sends, held through ComfyUI's two APIs alike: the stand-ins are for what it wants of the host
# (its memory manager, a model, the two places it writes previews), never for the node's own steps.
class _Moody(_FakeUpscaler):
    """An upscaler that answers its n-th call in ``moods[n]``, and plainly once they run out."""

    def __init__(self, *moods: str) -> None:
        super().__init__()
        self.moods, self.devices = list(moods), []

    def __call__(self, image: torch.Tensor) -> torch.Tensor:
        plain = super().__call__(image)
        mood = self.moods.pop(0) if self.moods else "plain"
        return {"plain": plain, "nan": torch.full_like(plain, float("nan")), "bipolar": plain * 2.0 - 1.0,
                "faint": plain * 0.01 - 0.005}[mood]

    def to(self, device):
        self.devices.append(str(device))
        return self


@pytest.fixture
def host(monkeypatch, tmp_path) -> SimpleNamespace:
    """The host's side of a run. ``events`` holds each one as it stood when it was sent."""

    held = SimpleNamespace(events=[], cached=[], freed=[], folder=tmp_path)
    server = SimpleNamespace(client_id=None,
                             send_sync=lambda event, data: held.events.append((event, copy.deepcopy(data))))
    monkeypatch.setattr(sys.modules["server"].PromptServer, "instance", server)

    def cache(image, *, target_size=None):
        held.cached.append((image.clone(), target_size))
        return SimpleNamespace(url=f"cached-{len(held.cached)}")

    def resolve(*, filename_prefix, image, add_counter):
        return str(tmp_path / f"{filename_prefix}.png"), "", f"{filename_prefix}.png"

    memory = tiled_super_res.model_management
    monkeypatch.setattr(memory, "get_torch_device", lambda: torch.device("cpu"), raising=False)
    monkeypatch.setattr(memory, "module_size", lambda _model: 1000, raising=False)
    monkeypatch.setattr(memory, "get_free_memory", lambda _device: 0, raising=False)
    monkeypatch.setattr(memory, "free_memory", lambda *asked: held.freed.append(asked), raising=False)
    monkeypatch.setattr(tiled_super_res, "cache_generated_preview", cache)
    monkeypatch.setattr(tiled_super_res, "resolve_filepath", resolve)
    return held


def _run(upscaler, images, **settings):
    given = {"image": images, "upscale_model": [upscaler], "target_long_edge": [0], "tile_count": [1],
             "sharpen": [0.0], **settings}
    return run_node(tiled_super_res.LF_TiledSuperRes, node_id="super:7", **given)


def _plain_url(url: str) -> str:
    return re.sub(r"&nonce=\w+", "", url)


def _temp_url(kind: str, index: int) -> str:
    return f"/view?filename=tiled_super_res_{kind}_super_7_{index}.png&type=temp&subfolder="


def test_tiled_super_res_holds_what_it_gives_and_sends(host) -> None:
    rgba = torch.full((1, 8, 12, 4), 0.25)
    rgba[..., 3] = 0.4
    rgb = torch.full((1, 6, 4, 3), 0.75)
    upscaler = _Moody()

    response = _run(upscaler, [rgba, rgb], target_long_edge=[36], tile_count=[3], sharpen=[0.5])

    primary, image_list, stats = response["result"]
    assert [tuple(image.shape) for image in image_list] == [(1, 24, 36, 4), (1, 36, 24, 3)]
    assert torch.equal(primary, image_list[0])
    # sharpening goes through 8 bits and cuts the fraction off: 0.25 comes out as 63/255, 0.75 as 191/255
    torch.testing.assert_close(image_list[0][..., :3], torch.full((1, 24, 36, 3), 63 / 255))
    torch.testing.assert_close(image_list[0][..., 3], torch.full((1, 24, 36), 0.4))
    torch.testing.assert_close(image_list[1], torch.full((1, 36, 24, 3), 191 / 255))

    # an odd tile_count goes up to the next even one, and the plan is each picture's own
    assert [{key: value for key, value in row.items() if key != "duration"} for row in stats["runs"]] == [
        {"index": 0, "input_size": [8, 12], "output_size": [24, 36], "tiles": 4, "grid": [2, 2], "model_scale": 2.0,
         "alpha_policy": "preserve"},
        {"index": 1, "input_size": [6, 4], "output_size": [36, 24], "tiles": 4, "grid": [2, 2], "model_scale": 2.0,
         "alpha_policy": "opaque"},
    ]
    assert all(list(row) == ["index", "input_size", "output_size", "tiles", "grid", "model_scale", "alpha_policy",
                             "duration"] and row["duration"] >= 0 for row in stats["runs"])
    assert len(upscaler.calls) == 8 and all(shape[:2] == (1, 3) for shape in upscaler.calls)
    assert upscaler.devices == ["cpu", "cpu"]
    # the model, the largest tile in and out, two canvases at the model's scale, the output with its alpha, a margin
    plan = tiled_super_res.plan_input_tiles(12, 8, 4)
    tile = max(spec.width * spec.height for spec in plan.tiles)
    needed = 1000 + tile * 3 * 4 + tile * 4 * 3 * 4 + 16 * 24 * 3 * 4 * 2 + 24 * 36 * 4 * 4 + 64 * 1024 * 1024
    assert host.freed == [(needed, torch.device("cpu"))]

    # per picture: its debug and clean pictures, then its input anew, for the URLs that outlive the run
    assert [(tuple(image.shape), size) for image, size in host.cached] == [
        ((1, 24, 36, 4), None), ((1, 24, 36, 3), None), ((1, 8, 12, 4), (8, 12)),
        ((1, 36, 24, 3), None), ((1, 36, 24, 3), None), ((1, 6, 4, 3), (6, 4)),
    ]
    assert sorted(path.name for path in host.folder.glob("*.png")) == [
        "tiled_super_res_input_super_7_1.png", "tiled_super_res_input_super_7_2.png",
        "tiled_super_res_preview_super_7_1.png", "tiled_super_res_preview_super_7_2.png",
    ]

    finished = [create_compare_node("cached-3", "cached-1", 0, debug="cached-2"),
                create_compare_node("cached-6", "cached-4", 1, debug="cached-5")]
    payload = response["ui"]["lf_output"][0]
    assert payload == {"dataset": {"nodes": finished}}

    # an event after each tile, one when a picture is done, and the whole at the end
    assert [event for event, _ in host.events] == ["lf-tiledsuperres"] * 11
    assert all(sent["node"] == "super:7" and set(sent) == {"dataset", "node"} for _, sent in host.events)
    shown = []
    for _, sent in host.events:
        shown.append([{name: _plain_url(cell["lfValue"]) for name, cell in node["cells"].items()}
                      for node in sent["dataset"]["nodes"]])
    first_running = {"lfImage": _temp_url("input", 1), "lfImage_after": _temp_url("preview", 1)}
    first_done = {"lfImage": "cached-3", "lfImage_after": "cached-1", "lfImage_debug": "cached-2"}
    second_running = {"lfImage": _temp_url("input", 2), "lfImage_after": _temp_url("preview", 2)}
    second_done = {"lfImage": "cached-6", "lfImage_after": "cached-4", "lfImage_debug": "cached-5"}
    assert shown == ([[first_running]] * 4 + [[first_done]] + [[first_done, second_running]] * 4
                     + [[first_done, second_done]] * 2)


@pytest.mark.parametrize("moods, calls, level", [
    (("nan",), 2, 0.25),  # not a number: once more in float32
    (("nan", "nan"), 2, 0.25),  # still not one: the patch itself, resized
    (("bipolar",), 1, 0.25),  # -1..1 is read as 0..1
    (("faint",), 1, 0.499375),  # next to nothing, partly below zero: a sigmoid
])
def test_tiled_super_res_mends_what_a_model_answers(host, moods, calls, level) -> None:
    upscaler = _Moody(*moods)

    response = _run(upscaler, [torch.full((1, 4, 4, 3), 0.25)])

    primary, _, stats = response["result"]
    assert len(upscaler.calls) == calls and stats["runs"][0]["output_size"] == [8, 8]
    torch.testing.assert_close(primary, torch.full((1, 8, 8, 3), level))


@pytest.mark.parametrize("images, model, message", [
    ([torch.zeros((1, 4, 4, 3))], None, "Upscale model is required."),
    ([], _Moody(), "No images provided for super-resolution."),
])
def test_tiled_super_res_refuses_to_run_on_nothing(host, images, model, message) -> None:
    with pytest.raises(RuntimeError, match=message):
        _run(model, images)
    assert host.events == [] and host.freed == []
