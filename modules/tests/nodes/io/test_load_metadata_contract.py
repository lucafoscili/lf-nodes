from __future__ import annotations

import torch

from modules.nodes.io import _uploads, load_metadata
from modules.tests.run_node import run_node
from modules.utils.constants import Input


def test_load_metadata_returns_first_item_full_list_and_durable_payload(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        load_metadata,
        "extract_jpeg_metadata",
        lambda _image, file_name: {"source": file_name},
    )
    image = torch.stack(
        (
            torch.zeros((2, 3, 3), dtype=torch.float32),
            torch.ones((2, 3, 3), dtype=torch.float32),
        )
    )

    response = run_node(
        load_metadata.LF_LoadMetadata,
        image=image,
        node_id="metadata-node",
    )

    expected = [
        {
            "file": "input_image_0",
            "metadata": {"source": "input_image_0"},
        },
        {
            "file": "input_image_1",
            "metadata": {"source": "input_image_1"},
        },
    ]
    node = load_metadata.LF_LoadMetadata
    assert tuple(node.RETURN_TYPES) == (Input.JSON, Input.JSON)
    assert tuple(node.RETURN_NAMES) == ("metadata", "metadata_list")
    assert tuple(node.OUTPUT_IS_LIST) == (False, True)
    assert response == {
        "ui": {"lf_output": [{"metadata": expected}]},
        "result": (expected[0], expected),
    }
    assert isinstance(response["result"][0], dict)
    assert isinstance(response["result"][1], list)


def test_load_metadata_uses_empty_object_as_the_singular_default(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(_uploads, "get_comfy_dir", lambda _kind: str(tmp_path))

    response = run_node(
        load_metadata.LF_LoadMetadata,
        file_names="",
        upload_dir="temp",
    )

    assert response == {
        "ui": {"lf_output": [{"metadata": []}]},
        "result": ({}, []),
    }
