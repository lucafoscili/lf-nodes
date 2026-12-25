"""Isolated behavior tests for LF_Blend pairing and durable history."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
import torch

from modules.nodes.filters import blend
from modules.tests.run_node import run_node
from modules.utils import node as shared_node
from modules.utils.helpers.ui import generated_preview


@pytest.fixture
def blend_harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    input_root = tmp_path / "input"
    input_root.mkdir()
    pairs = []
    sent = []

    def blend_effect(image, *, overlay_image, alpha_mask, mode):
        pairs.append(
            (
                float(image[0, 0, 0, 0]),
                float(overlay_image[0, 0, 0, 0]),
                alpha_mask,
                mode,
            )
        )
        return image + overlay_image

    def safe_send_sync(event, payload, node_id=None):
        sent.append((event, payload, node_id))

    monkeypatch.setattr(blend, "blend_effect", blend_effect)
    monkeypatch.setattr(shared_node, "safe_send_sync", safe_send_sync)
    monkeypatch.setattr(generated_preview, "preview_cache_base", lambda: str(input_root))

    return SimpleNamespace(
        module=blend,
        pairs=pairs,
        sent=sent,
        input_root=input_root,
    )


def _batch(values: list[float]) -> torch.Tensor:
    return torch.stack(
        [torch.full((2, 3, 3), value, dtype=torch.float32) for value in values]
    )


def _pair_values(harness) -> list[tuple[float, float]]:
    return [(base, overlay) for base, overlay, _, _ in harness.pairs]


def _assert_pair_values(harness, expected: list[tuple[float, float]]) -> None:
    actual = _pair_values(harness)
    assert [pair[0] for pair in actual] == pytest.approx(
        [pair[0] for pair in expected]
    )
    assert [pair[1] for pair in actual] == pytest.approx(
        [pair[1] for pair in expected]
    )


def _output_values(response) -> list[float]:
    _, image_list = response["result"]
    return [float(image[0, 0, 0, 0]) for image in image_list]


def test_equal_batches_pair_by_position_and_preserve_output_order(
    blend_harness,
) -> None:
    assert blend_harness.module.LF_Blend.INPUT_IS_LIST is True
    response = run_node(blend_harness.module.LF_Blend,
        image=_batch([0.1, 0.2, 0.3]),
        overlay_image=_batch([0.01, 0.02, 0.03]),
        opacity=[0.4],
        blend_mode=["screen"],
    )

    _assert_pair_values(
        blend_harness,
        [(0.1, 0.01), (0.2, 0.02), (0.3, 0.03)]
    )
    assert [call[2:] for call in blend_harness.pairs] == [
        (0.4, "screen"),
        (0.4, "screen"),
        (0.4, "screen"),
    ]
    assert _output_values(response) == pytest.approx([0.11, 0.22, 0.33])
    result = response["result"]
    torch.testing.assert_close(result[0], torch.cat(result[1], dim=0))


def test_single_overlay_broadcasts_across_ordered_base_batch(blend_harness) -> None:
    response = run_node(blend_harness.module.LF_Blend,
        image=_batch([0.1, 0.2, 0.3]),
        overlay_image=_batch([0.05]),
        opacity=0.5,
        blend_mode="normal",
    )

    _assert_pair_values(
        blend_harness,
        [(0.1, 0.05), (0.2, 0.05), (0.3, 0.05)]
    )
    assert _output_values(response) == pytest.approx([0.15, 0.25, 0.35])


def test_single_base_broadcasts_across_ordered_overlay_batch(blend_harness) -> None:
    response = run_node(blend_harness.module.LF_Blend,
        image=_batch([0.1]),
        overlay_image=_batch([0.01, 0.02, 0.03]),
        opacity=0.5,
        blend_mode="normal",
    )

    _assert_pair_values(
        blend_harness,
        [(0.1, 0.01), (0.1, 0.02), (0.1, 0.03)]
    )
    assert _output_values(response) == pytest.approx([0.11, 0.12, 0.13])


def test_incompatible_batch_cardinality_fails_before_processing(blend_harness) -> None:
    with pytest.raises(ValueError, match="same number of images"):
        run_node(blend_harness.module.LF_Blend,
            image=_batch([0.1, 0.2]),
            overlay_image=_batch([0.01, 0.02, 0.03]),
            opacity=0.5,
            blend_mode="normal",
        )

    assert blend_harness.pairs == []
    assert blend_harness.sent == []
    assert not list(blend_harness.input_root.rglob("*.png"))


def test_history_dataset_uses_restart_stable_input_resources_without_widget(
    blend_harness,
) -> None:
    kwargs = {
        "image": _batch([0.1, 0.2]),
        "overlay_image": _batch([0.01, 0.02]),
        "opacity": 0.5,
        "blend_mode": "normal",
        "node_id": "blend-node",
    }

    run_node(blend_harness.module.LF_Blend, **kwargs)
    event, payload, node_id = blend_harness.sent[0]
    first_dataset = payload["dataset"]

    assert (event, node_id) == ("blend", "blend-node")
    assert len(first_dataset["nodes"]) == 2
    resource_paths = []
    for history_node in first_dataset["nodes"]:
        assert set(history_node["cells"]) == {"lfImage", "lfImage_after"}
        for cell in history_node["cells"].values():
            url = cell["lfValue"]
            query = parse_qs(urlparse(url).query)
            assert query["type"] == ["input"]
            assert "nonce" not in query
            resource_path = blend_harness.input_root.joinpath(
                *query["subfolder"][0].split("/"),
                query["filename"][0],
            )
            assert resource_path.is_file()
            assert resource_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            resource_paths.append(resource_path)

    first_mtimes = {path: path.stat().st_mtime_ns for path in resource_paths}
    run_node(blend_harness.module.LF_Blend, **kwargs)
    second_dataset = blend_harness.sent[1][1]["dataset"]

    assert second_dataset == first_dataset
    assert {path: path.stat().st_mtime_ns for path in resource_paths} == first_mtimes
    assert len(set(resource_paths)) == 4
