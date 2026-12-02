"""A workflow that cannot be built, or fails to prepare, keeps its failure its own and says its cause.

One module of an extra workflow root whose definition raises when it is read (a lazy ``WORKFLOW`` that needs a
missing file) used to fail the registry's first load, and with it the lookup of every other workflow. A prepare
that failed was logged through ``exc_info`` alone, which a log handler that writes only ``record.getMessage()``
drops: such a failure came out as its bare message, no file and no place.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from modules.workflow_runner import workflows
from modules.workflow_runner.services import executor, registry

SERVED = """
from pathlib import Path
from types import SimpleNamespace

WORKFLOW = SimpleNamespace(
    id="lf-refusal-served",
    value="lf-refusal-served",
    description="A fixture that builds.",
    workflow_path=Path(__file__),
    inputs=[],
    outputs=[],
    configure_prompt=lambda prompt, inputs: None,
    load_prompt=lambda: {},
    cells_as_dict=lambda: {},
)
"""

# Module names sort before the served one, so discovery meets each failure first.
REFUSING = """
def __getattr__(name):
    if name == "WORKFLOW":
        raise RuntimeError("the fixture's source file is missing")
    raise AttributeError(name)
"""
BROKEN_IMPORT = "raise RuntimeError('the fixture cannot be imported')\n"
INCOMPATIBLE = "WORKFLOW = object()\n"
MODULES = {
    "lf_refusal_a_refusing": REFUSING,
    "lf_refusal_b_broken_import": BROKEN_IMPORT,
    "lf_refusal_c_incompatible": INCOMPATIBLE,
    "lf_refusal_d_served": SERVED,
}


@pytest.fixture
def extra_root(monkeypatch, tmp_path):
    for name, source in MODULES.items():
        (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")
    monkeypatch.setattr(workflows, "_WORKFLOW_MODULES", ())
    monkeypatch.setattr(workflows, "_extra_workflow_roots_from_settings", lambda: (str(tmp_path),))
    monkeypatch.setattr(workflows, "_extra_workflow_groups_from_settings", lambda: ("Fixture",))
    monkeypatch.setattr(registry, "REGISTRY", registry.WorkflowRegistry())
    monkeypatch.setattr(registry, "_registered", False)
    yield tmp_path
    for name in MODULES:
        sys.modules.pop(f"{workflows.__name__}.custom.{name}", None)
    workflows._configure_custom_package_paths(())


def test_a_workflow_that_cannot_be_built_leaves_the_others_served(extra_root, caplog) -> None:
    with caplog.at_level(logging.ERROR):
        served = registry.get_workflow("lf-refusal-served")

    assert served is not None and served.id == "lf-refusal-served"
    refusals = registry.workflow_refusals()
    assert len(refusals) == 3
    assert "the fixture's source file is missing" in refusals["lf_refusal_a_refusing"]
    assert str(extra_root / "lf_refusal_a_refusing.py") in refusals["lf_refusal_a_refusing"]
    assert "the fixture cannot be imported" in refusals["lf_refusal_b_broken_import"]
    assert str(extra_root / "lf_refusal_b_broken_import.py") in refusals["lf_refusal_b_broken_import"]
    # A definition of no workflow's shape is refused by what it is: it has no id to be looked up by.
    assert any("not compatible" in refusal for refusal in refusals.values())
    # The log line alone says it: a handler writing only the message keeps the file and the traceback.
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "lf_refusal_a_refusing.py" in logged and "Traceback" in logged and "__getattr__" in logged


def test_the_lookup_of_a_workflow_that_cannot_be_built_names_its_file_and_error(extra_root) -> None:
    with pytest.raises(executor.WorkflowPreparationError) as refused:
        executor._prepare_workflow_execution({"workflowId": "lf_refusal_a_refusing", "inputs": {}})

    assert refused.value.status == 404
    payload = refused.value.response_body["payload"]
    assert payload["error"]["message"] == "unknown_workflow"
    assert str(extra_root / "lf_refusal_a_refusing.py") in payload["detail"]
    assert "the fixture's source file is missing" in payload["detail"]


def test_an_unknown_id_names_the_workflows_that_could_not_be_built(extra_root) -> None:
    with pytest.raises(executor.WorkflowPreparationError) as refused:
        executor._prepare_workflow_execution({"workflowId": "lf-refusal-elsewhere", "inputs": {}})

    detail = refused.value.response_body["payload"]["detail"]
    assert "No workflow found for id 'lf-refusal-elsewhere'" in detail
    assert "lf_refusal_a_refusing" in detail and "lf_refusal_b_broken_import" in detail


def _deny(prompt, inputs) -> None:
    # The bare form Windows' C runtime gives a read or write it denies: no file name of its own.
    raise PermissionError(13, "Permission denied")


def test_a_failed_prepare_names_its_place_and_logs_its_traceback(monkeypatch, caplog) -> None:
    definition = SimpleNamespace(
        id="lf-refusal-denied",
        workflow_path=Path(__file__),
        load_prompt=lambda: {},
        configure_prompt=_deny,
    )
    monkeypatch.setattr(executor, "get_workflow", lambda _id: definition)
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)

    with caplog.at_level(logging.ERROR), pytest.raises(executor.WorkflowPreparationError) as failed:
        executor._prepare_workflow_execution({"workflowId": "lf-refusal-denied", "inputs": {}})

    assert failed.value.status == 500
    detail = failed.value.response_body["payload"]["detail"]
    assert "Permission denied" in detail
    assert f"{Path(__file__).name}:" in detail and "_deny" in detail
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "lf-refusal-denied" in logged and str(Path(__file__)) in logged
    assert "Traceback" in logged and "_deny" in logged
