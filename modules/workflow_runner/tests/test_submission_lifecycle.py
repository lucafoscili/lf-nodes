from __future__ import annotations

import json

import pytest
import pytest_asyncio

from modules.workflow_runner.services import lifecycle


pytestmark = pytest.mark.anyio


@pytest_asyncio.fixture(autouse=True)
async def reset_lifecycle():
    await lifecycle.reset_for_tests()
    yield
    await lifecycle.reset_for_tests()


async def test_stable_submission_id_is_an_idempotent_request_handle():
    payload = {
        "workflowId": "remove_bg",
        "submissionId": "example:portrait:subject-001:front:v1",
        "inputs": {"image": "same-input"},
    }

    first, created = await lifecycle.reserve_submission(payload, "remove_bg")
    replay, replay_created = await lifecycle.reserve_submission(payload, "remove_bg")

    assert created is True
    assert replay_created is False
    assert first["submission_id"] == "example:portrait:subject-001:front:v1"
    assert replay["submission_id"] == first["submission_id"]
    assert replay["event_count"] == 1


async def test_stable_submission_id_rejects_a_different_request():
    base = {
        "workflowId": "remove_bg",
        "submissionId": "example:portrait:subject-001:front:v1",
        "inputs": {"image": "first"},
    }
    await lifecycle.reserve_submission(base, "remove_bg")

    with pytest.raises(lifecycle.SubmissionConflictError) as error:
        await lifecycle.reserve_submission(
            {**base, "inputs": {"image": "different"}},
            "remove_bg",
        )

    assert error.value.detail == "submission_id_conflict"


async def test_stable_submission_id_cannot_replay_across_owners():
    payload = {
        "workflowId": "portrait",
        "submissionId": "portrait-owner-bound",
        "inputs": {},
    }
    await lifecycle.reserve_submission(payload, "portrait", owner_id="owner-a")

    with pytest.raises(lifecycle.SubmissionConflictError) as error:
        await lifecycle.reserve_submission(payload, "portrait", owner_id="owner-b")

    assert error.value.detail == "submission_id_conflict"


async def test_events_and_output_manifest_cover_the_useful_lifecycle():
    payload = {
        "workflowId": "portrait",
        "submissionId": "portrait-001",
        "inputs": {},
    }
    await lifecycle.reserve_submission(payload, "portrait")
    await lifecycle.bind_prompt("portrait-001", "prompt-abc", "http://comfy:8188")
    await lifecycle.record_running("prompt-abc")
    await lifecycle.record_terminal(
        "prompt-abc",
        "succeeded",
        result={
            "http_status": 200,
            "body": {
                "payload": {
                    "preferred_output": "9",
                    "history": {
                        "outputs": {
                            "9": {
                                "images": [
                                    {
                                        "filename": "subject.png",
                                        "subfolder": "workflow-runner",
                                        "type": "output",
                                    }
                                ],
                                "caption": ["Subject"],
                            }
                        }
                    },
                }
            },
        },
    )

    snapshot = await lifecycle.get_submission("portrait-001")
    assert snapshot is not None
    assert snapshot["run_id"] == "prompt-abc"
    assert snapshot["status"] == "succeeded"
    assert [event["type"] for event in snapshot["events"]] == [
        "accepted",
        "submitted",
        "running",
        "succeeded",
    ]
    assert [event["seq"] for event in snapshot["events"]] == [1, 2, 3, 4]

    manifest = snapshot["output_manifest"]
    assert manifest["schema"] == lifecycle.MANIFEST_SCHEMA_VERSION
    assert manifest["preferred_output"] == "9"
    assert manifest["outputs"]["9"]["caption"] == ["Subject"]
    assert manifest["outputs_truncated"] is False
    assert manifest["artifacts_truncated"] is False
    assert manifest["output_nodes_truncated"] is False
    assert manifest["traversal_truncated"] is False
    assert manifest["preferred_output_truncated"] is False
    assert manifest["manifest_truncated"] is False
    assert manifest["artifacts"] == [
        {
            "node_id": "9",
            "path": "images[0]",
            "filename": "subject.png",
            "subfolder": "workflow-runner",
            "storage_type": "output",
            "media_type": "image/png",
        }
    ]


def test_output_manifest_bounds_large_metadata_without_losing_descriptors():
    result = {
        "body": {
            "payload": {
                "history": {
                    "outputs": {
                        "9": {
                            "images": [
                                {
                                    "filename": "subject.png",
                                    "subfolder": "workflow-runner",
                                    "type": "output",
                                }
                            ],
                            "metadata": "x" * (2 * 1024 * 1024),
                        }
                    }
                }
            }
        }
    }

    manifest = lifecycle.build_output_manifest("submission-1", "prompt-1", result)

    assert manifest["outputs_truncated"] is True
    assert manifest["manifest_truncated"] is True
    assert manifest["outputs"]["_truncated"] is True
    assert manifest["artifacts"][0]["filename"] == "subject.png"
    assert len(json.dumps(manifest).encode("utf-8")) < 300_000


def test_output_manifest_bounds_large_artifact_collections_and_identifiers():
    descriptor_count = 10_000
    result = {
        "body": {
            "payload": {
                "preferred_output": "preferred-" + ("x" * 10_000),
                "history": {
                    "outputs": {
                        "9": {
                            "images": [
                                {
                                    "filename": f"candidate-{index}.png",
                                    "subfolder": "workflow-runner/candidates",
                                    "type": "output",
                                }
                                for index in range(descriptor_count)
                            ]
                        },
                        **{
                            f"node-{index}": {"value": index}
                            for index in range(1_000)
                        },
                    }
                },
            }
        }
    }

    manifest = lifecycle.build_output_manifest("submission-1", "prompt-1", result)
    serialized_size = len(json.dumps(manifest).encode("utf-8"))

    assert 0 < len(manifest["artifacts"]) <= lifecycle._MAX_ARTIFACTS
    assert len(manifest["output_nodes"]) <= lifecycle._MAX_OUTPUT_NODES
    assert manifest["preferred_output"] is None
    assert manifest["artifacts_truncated"] is True
    assert manifest["output_nodes_truncated"] is True
    assert manifest["preferred_output_truncated"] is True
    assert manifest["outputs_truncated"] is True
    assert manifest["manifest_truncated"] is True
    assert serialized_size <= 512 * 1024


@pytest.mark.parametrize("node_output", [list(range(5_000)), None])
def test_output_manifest_bounds_artifact_discovery_traversal(node_output):
    if node_output is None:
        node_output = {"leaf": "value"}
        for _ in range(lifecycle._MAX_MANIFEST_TRAVERSAL_DEPTH + 2):
            node_output = {"nested": node_output}

    result = {
        "body": {
            "payload": {
                "history": {
                    "outputs": {"9": node_output},
                }
            }
        }
    }

    manifest = lifecycle.build_output_manifest("submission-1", "prompt-1", result)

    assert manifest["traversal_truncated"] is True
    assert manifest["traversal_cut_nodes"] == ["9"]
    assert manifest["manifest_truncated"] is True
    assert len(json.dumps(manifest).encode("utf-8")) <= 512 * 1024


def _descriptors(prefix, count, storage_type):
    return [
        {"filename": f"{prefix}-{index}.png", "subfolder": "", "type": storage_type}
        for index in range(count)
    ]


def _manifest_of(outputs):
    result = {"body": {"payload": {"history": {"outputs": outputs}}}}
    return lifecycle.build_output_manifest("submission-1", "prompt-1", result)


def test_output_manifest_lists_saved_files_before_any_preview():
    manifest = _manifest_of(
        {
            "1": {"images": _descriptors("preview", 1_000, "temp")},
            "2": {"images": _descriptors("palette", 300, "temp")},
            "3": {"images": _descriptors("frame", 24, "output")},
        }
    )

    saved = [a for a in manifest["artifacts"] if a["storage_type"] == "output"]
    assert [a["filename"] for a in saved] == [f"frame-{i}.png" for i in range(24)]
    assert manifest["artifacts"][:24] == saved
    assert len(manifest["artifacts"]) == lifecycle._MAX_ARTIFACTS
    assert manifest["artifacts_truncated"] is False
    assert manifest["previews_truncated"] is True
    assert manifest["traversal_truncated"] is False
    assert manifest["traversal_cut_nodes"] == []
    assert manifest["manifest_truncated"] is True


def test_output_manifest_names_the_node_whose_walk_was_cut():
    manifest = _manifest_of(
        {
            "1": {"values": list(range(5_000))},
            "2": {"images": _descriptors("frame", 2, "output")},
        }
    )

    assert [a["filename"] for a in manifest["artifacts"]] == ["frame-0.png", "frame-1.png"]
    assert manifest["traversal_truncated"] is True
    assert manifest["traversal_cut_nodes"] == ["1"]
    assert manifest["traversal_cut_nodes_truncated"] is False
    assert manifest["artifacts_truncated"] is False


def test_output_manifest_cuts_every_node_past_the_total_walk_budget(monkeypatch):
    monkeypatch.setattr(lifecycle, "_MAX_MANIFEST_TRAVERSAL_TOTAL", 10)
    manifest = _manifest_of(
        {
            "1": {"images": _descriptors("frame", 1, "output")},
            "2": {"images": _descriptors("frame-b", 5, "output")},
            "3": {"images": _descriptors("frame-c", 1, "output")},
        }
    )

    assert [a["filename"] for a in manifest["artifacts"]] == ["frame-0.png", "frame-b-0.png"]
    assert manifest["traversal_cut_nodes"] == ["2", "3"]
    assert manifest["traversal_truncated"] is True


async def test_cancel_request_is_additive_and_idempotent():
    payload = {
        "workflowId": "portrait",
        "submissionId": "portrait-cancel",
        "inputs": {},
    }
    await lifecycle.reserve_submission(payload, "portrait")
    await lifecycle.bind_prompt("portrait-cancel", "prompt-cancel", "http://comfy:8188")
    await lifecycle.record_running("prompt-cancel")

    first = await lifecycle.record_cancel_requested("portrait-cancel")
    second = await lifecycle.record_cancel_requested("portrait-cancel")

    assert first["cancel_requested"] is True
    assert second["event_count"] == first["event_count"]
    events = await lifecycle.get_submission("portrait-cancel")
    assert events is not None
    assert events["events"][-1]["type"] == "cancel_requested"


async def test_timeout_is_terminal_for_lifecycle_control():
    payload = {
        "workflowId": "portrait",
        "submissionId": "portrait-timeout",
        "inputs": {},
    }
    await lifecycle.reserve_submission(payload, "portrait")
    await lifecycle.bind_prompt(
        "portrait-timeout",
        "prompt-timeout",
        "http://comfy:8188",
    )
    terminal = await lifecycle.record_terminal(
        "prompt-timeout",
        "timeout",
        error="deadline_exceeded",
    )

    assert terminal is not None
    assert terminal["status"] == "timeout"
    with pytest.raises(lifecycle.SubmissionConflictError):
        await lifecycle.record_cancel_requested("portrait-timeout")


async def test_invalid_or_conflicting_submission_id_shapes_are_rejected():
    with pytest.raises(lifecycle.SubmissionLifecycleError) as invalid:
        await lifecycle.reserve_submission(
            {"workflowId": "x", "submissionId": "has spaces", "inputs": {}},
            "x",
        )
    assert invalid.value.detail == "invalid_submission_id"

    with pytest.raises(lifecycle.SubmissionLifecycleError) as conflicting:
        await lifecycle.reserve_submission(
            {
                "workflowId": "x",
                "submissionId": "one",
                "submission_id": "two",
                "inputs": {},
            },
            "x",
        )
    assert conflicting.value.detail == "conflicting_submission_id"


def test_output_manifest_reads_a_staged_input_from_the_folder_its_node_was_given():
    # Core's input previews (LoadVideo's) are typed "input" even when the node
    # read an annotated path from another folder ("name [output]"), so a reader
    # of that descriptor alone asks the input folder for a file it does not hold.
    prompt = {
        "7": {"class_type": "LoadVideo", "inputs": {"file": "clips/walk.mp4 [output]"}},
        "8": {"class_type": "LoadVideo", "inputs": {"file": "upload.mp4"}},
        "9": {"class_type": "SaveVideo", "inputs": {"video": ["7", 0]}},
    }
    result = {
        "body": {
            "payload": {
                "history": {
                    "prompt": [0, "prompt-1", prompt, {}, ["9"]],
                    "outputs": {
                        "7": {"images": [{"filename": "walk.mp4", "subfolder": "clips", "type": "input"}]},
                        "8": {"images": [{"filename": "upload.mp4", "subfolder": "", "type": "input"}]},
                        "9": {"images": [{"filename": "cut_00001.mp4", "subfolder": "", "type": "output"}]},
                    },
                }
            }
        }
    }

    manifest = lifecycle.build_output_manifest("submission-1", "prompt-1", result)

    by_node = {a["node_id"]: a for a in manifest["artifacts"]}
    assert manifest["artifacts"][0] is by_node["9"]
    assert "staged_input" not in by_node["9"]
    assert by_node["7"]["storage_type"] == "output"
    assert by_node["7"]["subfolder"] == "clips"
    assert by_node["7"]["staged_input"] is True
    assert by_node["8"]["storage_type"] == "input"
    assert by_node["8"]["staged_input"] is True
