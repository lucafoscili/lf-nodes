"""What a final-preview node sends its widget is what ComfyUI keeps in the history."""

import sys
from types import ModuleType, SimpleNamespace

import pytest
import torch

from modules.nodes.filters.brightness import LF_Brightness
from modules.nodes.image.view_images import LF_ViewImages
from modules.tests.run_node import run_node
from modules.utils.helpers.ui import generated_preview


@pytest.mark.parametrize("node, event, inputs", [
    (LF_Brightness, "lf-brightness", {"brightness_strength": 0.1, "gamma": 1.0}),
    (LF_ViewImages, "lf-viewimages", {}),
])
def test_history_reuses_event_payload_and_result_tuple(monkeypatch, tmp_path, node, event, inputs) -> None:
    sent = []
    server = ModuleType("server")
    server.PromptServer = SimpleNamespace(instance=SimpleNamespace(send_sync=lambda *said: sent.append(said)))
    monkeypatch.setitem(sys.modules, "server", server)
    monkeypatch.setattr(generated_preview, "get_comfy_dir", lambda _kind: str(tmp_path))
    pictures = torch.stack([torch.full((2, 3, 3), level) for level in (0.2, 0.7)])

    given = run_node(node, node_id="a place", image=pictures, **inputs)

    [payload] = given["ui"]["lf_output"]
    assert sent == [(event, {**payload, "node": "a place"})]
    assert len(payload["dataset"]["nodes"]) == 2
    batch, images = given["result"]
    assert batch.shape == (2, 2, 3, 3) and [image.shape for image in images] == [(1, 2, 3, 3)] * 2
    assert torch.equal(torch.cat(images), batch)
