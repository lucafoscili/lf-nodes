from __future__ import annotations

import json
from pathlib import Path

import pytest


from modules.nodes import io as saving
from modules.nodes.io import save_json
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node
from modules.workflow_runner.services.lifecycle import build_output_manifest


def test_saves_json_and_publishes_portable_runner_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    heard: list,
) -> None:
    output_root = tmp_path / "output"
    output_file = output_root / "receipts" / "sequence.json"
    output_file.parent.mkdir(parents=True)
    resolve_calls: list[dict] = []

    monkeypatch.setattr(
        saving,
        "get_comfy_dir",
        lambda kind: str(output_root) if kind == "output" else pytest.fail(kind),
    )

    def resolve_filepath(**kwargs):
        resolve_calls.append(kwargs)
        return str(output_file), "receipts", "sequence.json"

    monkeypatch.setattr(saving, "resolve_filepath", resolve_filepath)
    payload = {"title": "café", "indices": [0, 3, 7]}
    response = run_node(
        save_json.LF_SaveJSON,
        json_data=payload,
        filename_prefix="receipts/sequence",
        add_timestamp=False,
        node_id="save-json-1",
    )

    assert json.loads(output_file.read_text(encoding="utf-8")) == payload
    assert response["result"] == (payload,)
    assert response["result"][0] is payload
    assert resolve_calls == [
        {
            "filename_prefix": "receipts/sequence",
            "base_output_path": str(output_root.resolve()),
            "add_timestamp": False,
            "extension": "json",
        }
    ]

    lf_output = response["ui"]["lf_output"][0]
    expected_receipt = {
        "schema": "lf.json_file.receipt.v1",
        "file_name": "receipts/sequence.json",
        "storage_type": "output",
        "byte_length": output_file.stat().st_size,
    }
    assert lf_output["file_names"] == ["receipts/sequence.json"]
    assert lf_output["receipt"] == expected_receipt
    assert lf_output["dataset"]["nodes"][0]["children"] == [
        {
            "description": f"{output_file.stat().st_size} bytes",
            "icon": "code",
            "id": "receipts/sequence.json",
            "value": "receipts/sequence.json",
        }
    ]
    assert heard == [("lf-savejson", {"dataset": lf_output["dataset"], "node": "save-json-1"})]
    assert str(output_root.resolve()) not in json.dumps(response)

    manifest = build_output_manifest(
        "submission-1",
        "prompt-1",
        {
            "body": {
                "payload": {
                    "preferred_output": "save-json-1",
                    "history": {"outputs": {"save-json-1": response["ui"]}},
                }
            }
        },
    )
    assert manifest["artifacts"] == [
        {
            "node_id": "save-json-1",
            "path": "lf_output[0].file_names[0]",
            "filename": "sequence.json",
            "subfolder": "receipts",
            "storage_type": "output",
            "media_type": "application/json",
        }
    ]
    assert manifest["outputs"]["save-json-1"]["lf_output"][0]["receipt"] == (
        expected_receipt
    )


def test_rejects_resolved_json_path_outside_output_root_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    heard: list,
) -> None:
    output_root = tmp_path / "output"
    output_root.mkdir()
    outside_file = tmp_path / "outside.json"

    monkeypatch.setattr(saving, "get_comfy_dir", lambda _kind: str(output_root))
    monkeypatch.setattr(
        saving,
        "resolve_filepath",
        lambda **_kwargs: (str(outside_file), "..", "outside.json"),
    )

    with pytest.raises(ValueError, match="must remain inside"):
        run_node(
            save_json.LF_SaveJSON,
            json_data={"safe": True},
            filename_prefix="../outside",
            add_timestamp=False,
            node_id="save-json-2",
        )

    assert not outside_file.exists()
    assert heard == []


def test_public_inputs_and_json_result_socket_remain_unchanged() -> None:
    inputs = save_json.LF_SaveJSON.INPUT_TYPES()

    assert set(inputs["required"]) == {
        "json_data",
        "filename_prefix",
        "add_timestamp",
    }
    assert inputs["optional"]["ui_widget"][0] == "LF_TREE"
    assert inputs["hidden"]["unique_id"] == ("UNIQUE_ID",)
    assert tuple(save_json.LF_SaveJSON.RETURN_NAMES) == ("json",)
    assert tuple(save_json.LF_SaveJSON.RETURN_TYPES) == ("JSON",)
    assert save_json.NODE_CLASS_MAPPINGS == {"LF_SaveJSON": save_json.LF_SaveJSON}
