from __future__ import annotations

from types import SimpleNamespace

import pytest
import torch

from modules.nodes.llm import stability_api as stability_module
from modules.nodes.llm.stability_api import LF_StabilityAPI
from modules.tests.nodes.llm.fake_proxy import FakeSession, logged, no_secrets
from modules.tests.run_node import run_node
from modules.tests.page import heard  # noqa: F401  (fixture)
from modules.utils.constants import Input


def test_stability_api_exposes_the_code_logger_widget() -> None:
    schema = LF_StabilityAPI.INPUT_TYPES()

    assert schema["optional"]["ui_widget"] == (
        Input.LF_CODE,
        {"default": ""},
    )
    assert schema["hidden"] == {"unique_id": ("UNIQUE_ID",)}
    assert LF_StabilityAPI.RETURN_TYPES == [Input.IMAGE, Input.IMAGE]
    assert LF_StabilityAPI.RETURN_NAMES == ["images", "image_list"]
    assert LF_StabilityAPI.OUTPUT_IS_LIST == [False, True]


def test_stability_success_returns_primary_batch_and_lossless_public_list(
    monkeypatch,
) -> None:
    first = torch.zeros((1, 2, 3, 3), dtype=torch.float32)
    second = torch.ones((1, 2, 3, 3), dtype=torch.float32)
    decoded = {"first-image": first, "second-image": second}
    session = FakeSession(
        {
            "artifacts": [
                {"base64": "first-image"},
                {"base64": "second-image"},
            ]
        }
    )
    logs: list[str] = []
    monkeypatch.setenv("STABILITY_PROXY_URL", "https://stability.invalid/proxy")
    monkeypatch.setattr(
        stability_module,
        "create_ui_logger",
        lambda *_args: SimpleNamespace(log=logs.append),
    )
    no_secrets(monkeypatch)
    monkeypatch.setattr(
        stability_module,
        "base64_to_tensor",
        lambda value: decoded[value],
    )

    result = run_node(
        LF_StabilityAPI,
        prompt="two ordered images",
        samples=2,
        _test_session=session,
        node_id="stability-node",
    )

    assert isinstance(result, tuple)
    assert len(result) == len(LF_StabilityAPI.RETURN_TYPES) == 2
    batch, image_list = result
    assert batch.shape == (2, 2, 3, 3)
    assert torch.equal(batch[0:1], first)
    assert torch.equal(batch[1:2], second)
    assert isinstance(image_list, list)
    assert [tuple(image.shape) for image in image_list] == [
        (1, 2, 3, 3),
        (1, 2, 3, 3),
    ]
    assert torch.equal(image_list[0], first)
    assert torch.equal(image_list[1], second)
    assert LF_StabilityAPI.OUTPUT_IS_LIST == [False, True]
    assert len(session.sent) == 1
    url, request = session.sent[0]
    assert url == "https://stability.invalid/proxy"
    assert request["json"]["samples"] == 2
    assert logs[-1] == "Successfully generated 2 image(s)."


def test_stability_preserves_heterogeneous_artifact_order(monkeypatch) -> None:
    first = torch.zeros((1, 2, 3, 3), dtype=torch.float32)
    middle = torch.full((1, 4, 5, 4), 0.5, dtype=torch.float32)
    last = torch.ones((1, 2, 3, 3), dtype=torch.float32)
    decoded = {
        "first-image": first,
        "middle-image": middle,
        "last-image": last,
    }
    session = FakeSession(
        {
            "artifacts": [
                {"base64": "first-image"},
                {"base64": "middle-image"},
                {"base64": "last-image"},
            ]
        }
    )
    monkeypatch.setenv("STABILITY_PROXY_URL", "https://stability.invalid/proxy")
    monkeypatch.setattr(
        stability_module,
        "create_ui_logger",
        lambda *_args: SimpleNamespace(log=lambda _message: None),
    )
    no_secrets(monkeypatch)
    monkeypatch.setattr(
        stability_module,
        "base64_to_tensor",
        lambda value: decoded[value],
    )

    batch, image_list = run_node(
        LF_StabilityAPI,
        prompt="three ordered images",
        samples=3,
        _test_session=session,
        node_id="stability-node",
    )

    assert batch.shape == (2, 2, 3, 3)
    assert torch.equal(batch[0:1], first)
    assert torch.equal(batch[1:2], last)
    assert [tuple(image.shape) for image in image_list] == [
        (1, 2, 3, 3),
        (1, 4, 5, 4),
        (1, 2, 3, 3),
    ]
    assert torch.equal(image_list[0], first)
    assert torch.equal(image_list[1], middle)
    assert torch.equal(image_list[2], last)


def test_stability_gives_and_sends_every_setting(monkeypatch, heard) -> None:
    no_secrets(monkeypatch)
    monkeypatch.setenv("STABILITY_PROXY_URL", "https://stability.invalid/proxy")
    monkeypatch.setenv("STABILITY_PROXY_SECRET", "stability-secret")
    pictures = {"one": torch.full((1, 2, 3, 3), 0.25)}
    monkeypatch.setattr(stability_module, "base64_to_tensor", pictures.__getitem__)
    session = FakeSession({"artifacts": [{"base64": "one"}, {"seed": 1}, {"base64": "broken"}]})

    batch, image_list = run_node(
        LF_StabilityAPI, node_id="9", prompt="a fox", model="sd3", negative_prompt="blur", width=640.0, height="768",
        steps=30, cfg_scale=5, samples=3, style_preset="anime", timeout=0, _test_session=session,
    )

    assert torch.equal(batch, pictures["one"]) and len(image_list) == 1
    assert session.sent == [("https://stability.invalid/proxy", {
        "headers": {"Content-Type": "application/json", "X-LF-Proxy-Secret": "stability-secret"},
        "json": {"model": "sd3", "text_prompts": [{"text": "a fox", "weight": 1}, {"text": "blur", "weight": -1}],
                 "cfg_scale": 5.0, "height": 768, "width": 640, "samples": 3, "steps": 30, "style_preset": "anime"},
        "timeout": 120,
    })]
    assert heard == logged("lf-stabilityapi", "9", "Sending generation request...", "Failed to decode image: 'broken'",
                           "Successfully generated 1 image(s).")


def test_stability_sends_its_own_defaults_when_nothing_is_fed(monkeypatch, heard) -> None:
    no_secrets(monkeypatch)
    monkeypatch.setenv("STABILITY_PROXY_URL", "https://stability.invalid/proxy")
    session = FakeSession({"artifacts": []})

    with pytest.raises(ValueError, match="No images were generated from Stability AI."):
        run_node(LF_StabilityAPI, prompt="a fox", _test_session=session)

    assert session.sent[0][1] == {
        "headers": {"Content-Type": "application/json"},
        # Not the model the widget starts with (stable-diffusion-xl-1024-v1-0): the node's own fallback.
        "json": {"model": "stable-diffusion-v1-6", "text_prompts": [{"text": "a fox", "weight": 1}], "cfg_scale": 7.0,
                 "height": 512, "width": 512, "samples": 1, "steps": 20},
        "timeout": 120,
    }


@pytest.mark.parametrize("status, data, body, error, line", [
    (500, {"message": "down"}, '{"message": "down"}', 'Stability API error: 500 - {"message": "down"}',
     'Error from Stability API: 500 {"message": "down"}'),
    (200, ValueError("no JSON"), "<html>", "Failed to parse response: <html>", "Failed to parse JSON response."),
])
def test_stability_failures_raise_and_are_logged(monkeypatch, heard, status, data, body, error, line) -> None:
    monkeypatch.setenv("STABILITY_PROXY_URL", "https://stability.invalid/proxy")

    with pytest.raises(ValueError) as raised:
        run_node(LF_StabilityAPI, prompt="a fox", _test_session=FakeSession(data, status, body))

    assert str(raised.value) == error
    assert heard == logged("lf-stabilityapi", "1", "Sending generation request...", line)
