"""Server-side admission for explicit local model prerequisites."""

import asyncio
from types import SimpleNamespace

import pytest

from modules.workflow_runner.services import executor
from modules.workflow_runner.workflows.orchestration import (
    character_turnaround_orchestra,
    identity_cleanup_restage,
)


def test_sequence_preparation_owns_no_comfy_graph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        executor,
        "get_workflow",
        lambda _workflow_id: identity_cleanup_restage,
    )

    definition, prompt = executor._prepare_workflow_execution(
        {"workflowId": identity_cleanup_restage.id, "inputs": {}}
    )

    assert definition is identity_cleanup_restage
    assert prompt == {}


def test_direct_executor_rejects_sequence_without_supervised_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        executor,
        "get_settings",
        lambda: SimpleNamespace(COMFY_BACKEND_URL="http://127.0.0.1:8188"),
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        asyncio.run(
            executor.prepare_workflow_submission(
                {"workflowId": identity_cleanup_restage.id, "inputs": {}},
                (identity_cleanup_restage, {}),
            )
        )

    assert error.value.status == 400
    assert error.value.response_body["payload"]["error"]["message"] == (
        "sequence_requires_supervised_runner"
    )


def test_setup_required_model_asset_fails_before_workflow_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    definition = SimpleNamespace(
        load_prompt=lambda: pytest.fail("blocked setup must not load the graph"),
        configure_prompt=lambda *_args: pytest.fail(
            "blocked setup must not configure or queue the graph"
        ),
    )
    monkeypatch.setattr(executor, "get_workflow", lambda _workflow_id: definition)
    monkeypatch.setattr(
        executor,
        "evaluate_declared_model_assets",
        lambda _definition: {
            "status": "setup_required",
            "issues": [
                {
                    "code": "model_asset_missing",
                    "message": "Required local model asset is incomplete: example.",
                }
            ],
        },
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor._prepare_workflow_execution(
            {"workflowId": "example", "inputs": {}}
        )

    assert error.value.status == 409
    assert error.value.response_body["payload"]["error"]["message"] == (
        "workflow_setup_required"
    )
    assert error.value.response_body["payload"]["detail"] == (
        "Required local model asset is incomplete: example."
    )


def test_unavailable_selected_option_fails_before_graph_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requirement = SimpleNamespace(input_id="execution_profile")
    definition = SimpleNamespace(
        load_prompt=lambda: pytest.fail("blocked option must not load the graph"),
        configure_prompt=lambda *_args: pytest.fail(
            "blocked option must not configure or queue the graph"
        ),
    )
    monkeypatch.setattr(executor, "get_workflow", lambda _workflow_id: definition)
    monkeypatch.setattr(
        executor,
        "evaluate_declared_model_assets",
        lambda _definition: {"status": "ready", "issues": []},
    )
    monkeypatch.setattr(
        executor,
        "selected_input_option_requirements",
        lambda _definition, _inputs: (requirement,),
    )
    monkeypatch.setattr(
        executor,
        "evaluate_input_option_requirement",
        lambda _requirement: {
            "status": "setup_required",
            "issues": [
                {
                    "code": "option_node_missing",
                    "message": "Required Turbo node is not installed.",
                }
            ],
        },
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor._prepare_workflow_execution(
            {
                "workflowId": "example",
                "inputs": {"execution_profile": "turbo"},
            }
        )

    assert error.value.status == 409
    assert error.value.response_body["payload"]["error"] == {
        "message": "workflow_setup_required",
        "input": "execution_profile",
    }
    assert error.value.response_body["payload"]["detail"] == (
        "Required Turbo node is not installed."
    )


def test_sequence_stage_preflight_rejects_late_invalid_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from modules.workflow_runner.services.sequence_runtime import (
        normalize_sequence_definition,
        sequence_stage_declared_inputs,
    )
    from modules.workflow_runner.services.registry import get_workflow

    plan = normalize_sequence_definition(
        character_turnaround_orchestra,
        {
            "source_image": "portable-input.png",
            "canvas_size": 1024,
            "content_height": 1000,
            "bottom_padding": 48,
        },
    )
    final_index = len(plan["stages"]) - 1
    block = get_workflow(plan["stages"][final_index]["workflow_id"])
    assert block is not None
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)
    monkeypatch.setattr(
        executor,
        "evaluate_workflow_readiness",
        lambda *_args, **_kwargs: pytest.fail(
            "invalid geometry must fail before the readiness scan"
        ),
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor.validate_sequence_stage_preflight(
            block,
            sequence_stage_declared_inputs(plan, final_index),
        )

    assert error.value.status == 400
    assert error.value.response_body["payload"]["error"]["message"] == "invalid_input"
    assert "content_height plus bottom_padding" in error.value.response_body[
        "payload"
    ]["detail"]


def test_sequence_stage_preflight_requires_a_portable_configurator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    definition = SimpleNamespace(id="legacy-stage", configure_download=None)
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)
    monkeypatch.setattr(
        executor,
        "evaluate_workflow_readiness",
        lambda *_args, **_kwargs: pytest.fail(
            "a stage without portable configuration must fail first"
        ),
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor.validate_sequence_stage_preflight(definition, {})

    assert error.value.status == 500
    assert error.value.response_body["payload"]["error"]["message"] == (
        "sequence_stage_preflight_unavailable"
    )


def test_sequence_preflight_exercises_required_text_using_only_portable_configuration(monkeypatch):
    from modules.workflow_runner.services.sequence_runtime import sequence_stage_preflight_inputs

    configured = []

    def configure_download(prompt, inputs):
        assert isinstance(inputs["prompt"], str) and inputs["prompt"].strip()
        prompt["encode"]["inputs"]["text"] = inputs["prompt"]
        configured.append(prompt)

    definition = SimpleNamespace(
        id="text-consumer",
        load_prompt=lambda: {"encode": {"class_type": "TextEncode", "inputs": {}}},
        configure_download=configure_download,
        configure_prompt=lambda *_args: pytest.fail("preflight must not configure real submission"),
    )
    state = {"inputs": {}, "stages": [{"defaults": {}, "bindings": [
        {"kind": "text", "target_input_id": "prompt"},
    ]}]}
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)
    monkeypatch.setattr(executor, "evaluate_workflow_readiness", lambda *_args, **_kwargs: {"status": "ready"})
    executor.validate_sequence_stage_preflight(definition, sequence_stage_preflight_inputs(state, 0))
    assert configured[0]["encode"]["inputs"]["text"].strip()
    assert state["stages"][0]["defaults"] == {}


@pytest.mark.parametrize("code", ["node_missing", "model_missing"])
def test_sequence_stage_preflight_rejects_unready_configured_graph(
    monkeypatch: pytest.MonkeyPatch,
    code: str,
) -> None:
    definition = SimpleNamespace(
        id="final-stage",
        load_prompt=lambda: {"node": {"class_type": "Example", "inputs": {}}},
        configure_download=lambda _prompt, _inputs: None,
    )
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)
    monkeypatch.setattr(
        executor,
        "evaluate_workflow_readiness",
        lambda *_args, **_kwargs: {
            "status": "setup_required",
            "issues": [{"code": code, "message": "Final stage dependency is missing."}],
        },
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor.validate_sequence_stage_preflight(definition, {})

    assert error.value.status == 409
    assert error.value.response_body["payload"]["error"]["message"] == (
        "workflow_setup_required"
    )
    assert error.value.response_body["payload"]["detail"] == (
        "Final stage dependency is missing."
    )


def test_sequence_stage_preflight_rejects_a_missing_graph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    definition = SimpleNamespace(
        id="final-stage",
        load_prompt=lambda: (_ for _ in ()).throw(FileNotFoundError("missing graph")),
        configure_download=lambda _prompt, _inputs: None,
    )
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor.validate_sequence_stage_preflight(definition, {})

    assert error.value.status == 400
    assert error.value.response_body["payload"]["error"]["message"] == "missing_source"


def _graph_needing_a_node_added_by_configuration():
    def configure(prompt, _inputs):
        prompt["2"] = {"class_type": "NodeAddedSinceStart", "inputs": {}}

    return SimpleNamespace(
        load_prompt=lambda: {"1": {"class_type": "LoadedNode", "inputs": {}}},
        configure_prompt=configure,
    )


def test_run_refuses_a_graph_naming_a_node_comfy_has_not_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A workflow's graph is read at each submit, its nodes at ComfyUI's start:
    # a graph wired to a node added since then must be refused before queueing,
    # naming the restart that loads it.
    from modules.workflow_runner.services import readiness

    definition = _graph_needing_a_node_added_by_configuration()
    monkeypatch.setattr(executor, "get_workflow", lambda _workflow_id: definition)
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)
    monkeypatch.setattr(
        readiness, "_load_node_class_mappings", lambda: {"LoadedNode": object}
    )

    with pytest.raises(executor.WorkflowPreparationError) as error:
        executor._prepare_workflow_execution({"workflowId": "example", "inputs": {}})

    assert error.value.status == 409
    payload = error.value.response_body["payload"]
    assert payload["error"]["message"] == "workflow_nodes_not_loaded"
    assert payload["detail"] == (
        "This ComfyUI has not loaded node type(s) the workflow needs: "
        "NodeAddedSinceStart. Restart ComfyUI to load nodes added since it "
        "started, or install them."
    )


def test_run_prepares_a_graph_whose_nodes_are_all_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from modules.workflow_runner.services import readiness

    definition = _graph_needing_a_node_added_by_configuration()
    monkeypatch.setattr(executor, "get_workflow", lambda _workflow_id: definition)
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)
    monkeypatch.setattr(
        readiness,
        "_load_node_class_mappings",
        lambda: {"LoadedNode": object, "NodeAddedSinceStart": object},
    )

    _definition, prompt = executor._prepare_workflow_execution(
        {"workflowId": "example", "inputs": {}}
    )

    assert sorted(prompt) == ["1", "2"]
