"""A workflow that cannot be built, or fails to prepare, keeps its failure its own and says its cause.

One module of an extra workflow root whose definition raises when it is read (a lazy ``WORKFLOW`` that needs a
missing file) used to fail the registry's first load, and with it the lookup of every other workflow. A prepare
that failed was logged through ``exc_info`` alone, which a log handler that writes only ``record.getMessage()``
drops: such a failure came out as its bare message, no file and no place.

The file and the place stay in the log: an API caller, a signed-in remote user too, is answered with the workflow
and the reason, never the server's absolute paths.
"""

from __future__ import annotations

import logging
import re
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
    assert "the fixture cannot be imported" in refusals["lf_refusal_b_broken_import"]
    for refusal in refusals.values():
        _assert_no_server_path(refusal, extra_root)
    # A definition of no workflow's shape is refused by what it is: it has no id to be looked up by.
    assert any("not compatible" in refusal for refusal in refusals.values())
    # The log line alone says it: a handler writing only the message keeps the file and the traceback.
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert str(extra_root / "lf_refusal_a_refusing.py") in logged and "Traceback" in logged and "__getattr__" in logged
    assert str(extra_root / "lf_refusal_b_broken_import.py") in logged


def test_the_lookup_of_a_workflow_that_cannot_be_built_names_it_and_its_error(extra_root) -> None:
    with pytest.raises(executor.WorkflowPreparationError) as refused:
        executor._prepare_workflow_execution({"workflowId": "lf_refusal_a_refusing", "inputs": {}})

    assert refused.value.status == 404
    payload = refused.value.response_body["payload"]
    assert payload["error"]["message"] == "unknown_workflow"
    assert "lf_refusal_a_refusing" in payload["detail"]
    assert "the fixture's source file is missing" in payload["detail"]
    _assert_no_server_path(payload["detail"], extra_root)


def test_an_unknown_id_names_the_workflows_that_could_not_be_built(extra_root) -> None:
    with pytest.raises(executor.WorkflowPreparationError) as refused:
        executor._prepare_workflow_execution({"workflowId": "lf-refusal-elsewhere", "inputs": {}})

    detail = refused.value.response_body["payload"]["detail"]
    assert "No workflow found for id 'lf-refusal-elsewhere'" in detail
    assert "lf_refusal_a_refusing" in detail and "lf_refusal_b_broken_import" in detail
    _assert_no_server_path(detail, extra_root)


def _assert_no_server_path(text: str, *folders: Path) -> None:
    """``text`` names no absolute path: neither the given folders in any spelling, nor any drive's root."""

    for folder in folders:
        for spelling in (str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\")):
            assert spelling not in text, text
    assert not re.search(r"(?<!\w)[A-Za-z]:[\\/]", text), text


def _missing_source(prompt, inputs) -> None:
    raise FileNotFoundError(2, "No such file or directory", str(Path(__file__).parent / "absent" / "graph.json"))


def test_a_missing_source_is_answered_by_its_name_and_logged_whole(monkeypatch, caplog) -> None:
    definition = SimpleNamespace(
        id="lf-refusal-missing",
        workflow_path=Path(__file__),
        load_prompt=lambda: {},
        configure_prompt=_missing_source,
    )
    monkeypatch.setattr(executor, "get_workflow", lambda _id: definition)
    monkeypatch.setattr(executor, "validate_workflow_requirements", lambda *_args: None)

    with caplog.at_level(logging.WARNING), pytest.raises(executor.WorkflowPreparationError) as failed:
        executor._prepare_workflow_execution({"workflowId": "lf-refusal-missing", "inputs": {}})

    assert failed.value.status == 400
    payload = failed.value.response_body["payload"]
    assert payload["error"]["message"] == "missing_source"
    assert "lf-refusal-missing" in payload["detail"]
    assert "graph.json" in payload["detail"] and "No such file or directory" in payload["detail"]
    _assert_no_server_path(payload["detail"], Path(__file__).parent)
    logged = "\n".join(record.getMessage() for record in caplog.records)
    # An OSError's message spells its file as a repr: backslashes doubled.
    assert repr(str(Path(__file__).parent / "absent" / "graph.json")) in logged


def test_public_reason_keeps_a_path_s_name_and_drops_its_place() -> None:
    from modules.workflow_runner.utils.errors import public_reason

    reasons = {
        FileNotFoundError(2, "No such file or directory", "F:\\srv\\ComfyUI\\graph.json"): "graph.json",
        RuntimeError("cannot read 'C:/Users/someone/models/x.safetensors' now"): "x.safetensors",
        OSError("/home/someone/comfy/user/default/w.json is locked"): "w.json",
        RuntimeError(r"share \\host\share\dir\v.json is gone"): "v.json",
        ValueError("see https://example.com/a/b for help"): "https://example.com/a/b",
    }
    for exc, kept in reasons.items():
        reason = public_reason(exc)
        assert reason.startswith(type(exc).__name__ + ": ") and kept in reason, reason
        for place in ("srv", "Users", "/home", "host"):
            assert place not in reason, reason


def _deny(prompt, inputs) -> None:
    # The bare form Windows' C runtime gives a read or write it denies: no file name of its own.
    raise PermissionError(13, "Permission denied")


def test_a_failed_prepare_answers_its_reason_and_logs_its_place(monkeypatch, caplog) -> None:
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
    assert "lf-refusal-denied" in detail and "PermissionError" in detail and "Permission denied" in detail
    _assert_no_server_path(detail, Path(__file__).parent)
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "lf-refusal-denied" in logged and f"{Path(__file__)}:" in logged and "in _deny" in logged
    assert "Traceback" in logged and "_deny" in logged
