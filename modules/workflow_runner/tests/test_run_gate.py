"""The run gate: submissions held back from ComfyUI while an outside scheduler says its card is taken."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import types
import uuid

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio


# Orchestration only: the same narrow runtime stand-ins as the queue lifecycle suite.
if "execution" not in sys.modules:
    execution_module = types.ModuleType("execution")

    async def _validate_prompt(*args, **kwargs):
        return True, "", (), ()

    execution_module.validate_prompt = _validate_prompt  # type: ignore[attr-defined]
    sys.modules["execution"] = execution_module

if "server" not in sys.modules:
    server_module = types.ModuleType("server")
    server_module.PromptServer = SimpleNamespace(instance=SimpleNamespace(loop=None))  # type: ignore[attr-defined]
    sys.modules["server"] = server_module

if "modules.utils.helpers" not in sys.modules:
    helpers_module = types.ModuleType("modules.utils.helpers")
    helpers_module.__path__ = []  # type: ignore[attr-defined]
    sys.modules["modules.utils.helpers"] = helpers_module

if "modules.utils.helpers.conversion" not in sys.modules:
    conversion_module = types.ModuleType("modules.utils.helpers.conversion")
    conversion_module.json_safe = lambda value: value  # type: ignore[attr-defined]
    sys.modules["modules.utils.helpers.conversion"] = conversion_module

if "modules.utils.helpers.comfy" not in sys.modules:
    comfy_helpers_module = types.ModuleType("modules.utils.helpers.comfy")
    comfy_helpers_module.safe_send_sync = lambda *args, **kwargs: None  # type: ignore[attr-defined]
    sys.modules["modules.utils.helpers.comfy"] = comfy_helpers_module


pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(autouse=True)
async def clean_gate():
    from modules.workflow_runner.services import lifecycle, run_gate

    run_gate.reset_for_tests()
    await lifecycle.reset_for_tests()
    yield
    run_gate.reset_for_tests()
    await lifecycle.reset_for_tests()


def gate_settings(monkeypatch, command):
    from modules.workflow_runner.services import run_gate

    monkeypatch.setattr(run_gate, "get_settings", lambda: SimpleNamespace(WORKFLOW_RUNNER_GATE_COMMAND=command))


def python_command(code):
    return subprocess.list2cmdline([sys.executable, "-c", code])


def make_submission(name="wf-1"):
    from modules.workflow_runner.services.executor import WorkflowSubmissionRequest

    prompt = {"save": {"class_type": "SaveImage", "inputs": {}}}
    body = {"prompt": prompt, "client_id": f"client-{name}", "extra_data": {"lf_nodes": {"workflow_id": name}}}
    return WorkflowSubmissionRequest(
        workflow_id=name,
        owner_id=None,
        client_id=f"client-{name}",
        comfy_url="http://127.0.0.1:8188",
        prompt=prompt,
        validation=(True, "", ("save",), ()),
        queue_body=body,
        queue_body_json=json.dumps(body),
    )


class Runner:
    """run_workflow with ComfyUI's queue, the job store and supervision recorded, and the gate scripted."""

    def __init__(self, monkeypatch, verdicts):
        from modules.workflow_runner.services import run_gate, run_service
        from modules.workflow_runner.services.executor import WorkflowPromptContext

        self.run_service, self.run_gate = run_service, run_gate
        self.verdicts = list(verdicts)
        self.posted, self.statuses, self.supervised, self.passes = [], [], [], []
        self.submissions = {}

        async def read_gate(gate_pass=None):
            self.passes.append(gate_pass)
            return self.verdicts.pop(0) if len(self.verdicts) > 1 else self.verdicts[0]

        async def post(submission):
            body = json.loads(submission.queue_body_json)
            self.posted.append(body)
            return WorkflowPromptContext(
                body.get("prompt_id") or f"comfy-minted-{len(self.posted)}",
                submission.client_id,
                submission.comfy_url,
                submission.prompt,
                submission.validation,
                submission.workflow_id,
            )

        async def set_job_status(job_id, status, *, result=None, error=None):
            self.statuses.append((job_id, status.value, error))

        def finalize(**kwargs):
            self.supervised.append(kwargs["prompt_id"])
            return asyncio.sleep(0)

        def schedule(worker, prompt_id):
            worker.close()  # supervision is recorded, never run
            return True

        async def prepare(payload, prepared=None, *, owner_id=None):
            return self.submissions[payload["workflowId"]]

        monkeypatch.setattr(run_gate, "read_gate", read_gate)
        monkeypatch.setattr(run_service, "_prepare_workflow_execution", lambda payload: (SimpleNamespace(), {}))
        monkeypatch.setattr(run_service, "prepare_workflow_submission", prepare)
        monkeypatch.setattr(run_service, "post_workflow_submission", post)
        monkeypatch.setattr(run_service, "create_job", AsyncMock())
        monkeypatch.setattr(run_service, "set_job_status", set_job_status)
        monkeypatch.setattr(run_service, "_finalize_queued_workflow", finalize)
        monkeypatch.setattr(run_service, "_schedule_worker", schedule)
        monkeypatch.setattr(run_service, "_emit_run_progress", lambda *args, **kwargs: None)

    async def submit(self, name, **extra):
        self.submissions[name] = make_submission(name)
        return await self.run_service.run_workflow(
            {"workflowId": name, "submissionId": f"example:{name}", "inputs": {}, **extra}
        )

    async def drain(self):
        await self.run_gate.drain(sleep=lambda _seconds: asyncio.sleep(0))
        await asyncio.sleep(0)


async def test_no_gate_named_means_no_gate(monkeypatch):
    from modules.workflow_runner.services import run_gate

    gate_settings(monkeypatch, "")
    assert await run_gate.read_gate() is None


async def test_the_gate_command_is_read_with_the_callers_pass(monkeypatch):
    from modules.workflow_runner.services import run_gate

    gate_settings(
        monkeypatch,
        python_command(
            "import json, os; p = os.environ.get('WORKFLOW_RUNNER_GATE_PASS');"
            " print(json.dumps({'hold': not p, 'reason': '' if p else 'the card is taken until 05:42'}))"
        ),
    )
    assert await run_gate.read_gate() == run_gate.GateVerdict(True, "the card is taken until 05:42")
    assert await run_gate.read_gate("4242") == run_gate.GateVerdict(False, "")


@pytest.mark.parametrize(
    "code, said",
    [
        ("import sys; print('scheduler offline', file=sys.stderr); sys.exit(3)", "failed with exit 3: scheduler offline"),
        ("print('not json')", "answered unreadably"),
        ("print('{\"hold\": \"yes\"}')", "answered unreadably"),
    ],
)
async def test_a_gate_that_cannot_be_read_holds_and_says_why(monkeypatch, code, said):
    from modules.workflow_runner.services import run_gate

    gate_settings(monkeypatch, python_command(code))
    verdict = await run_gate.read_gate()
    assert verdict.hold is True and verdict.failed is True
    assert said in verdict.reason


async def test_a_held_run_gets_its_card_at_once_and_reaches_comfyui_only_when_the_gate_opens(monkeypatch):
    from modules.workflow_runner.services import lifecycle, run_gate

    held = run_gate.GateVerdict(True, "the card is taken until 05:42")
    runner = Runner(monkeypatch, [held, held, run_gate.GateVerdict(False)])

    response = await runner.submit("still")

    run_id = response["run_id"]
    assert response["status"] == "pending"
    assert runner.posted == []
    assert runner.statuses == [(run_id, "pending", "the card is taken until 05:42")]
    assert [run.prompt_id for run in run_gate.held_runs()] == [run_id]
    snapshot = await lifecycle.get_submission("example:still", include_events=False)
    assert snapshot["run_id"] == run_id and snapshot["status"] == "pending"

    await runner.drain()

    assert [body["prompt_id"] for body in runner.posted] == [run_id]  # ComfyUI keeps the card's id
    # Core normalizes a client's prompt id to the canonical UUID form; a hex id came back changed (live, 28 November).
    assert str(uuid.UUID(run_id)) == run_id
    assert runner.statuses[-1] == (run_id, "pending", "")  # the wait no longer shown
    assert runner.supervised == [run_id]
    assert run_gate.held_runs() == []


async def test_a_released_run_stays_held_until_comfyui_has_it(monkeypatch):
    """The 5.3.0 review (5 December 2026): drain let go of a run before posting it, so a reconciler pass during the
    post saw a pending run neither held nor in Core's queue or history, and could mark it lost while Core ran it."""
    from modules.workflow_runner.services import run_gate, run_service

    runner = Runner(monkeypatch, [run_gate.GateVerdict(True, "the card is taken until 05:42"), run_gate.GateVerdict(False)])
    post, held_while_posting = run_service.post_workflow_submission, []

    async def posting(submission):
        held_while_posting.append([run.prompt_id for run in run_gate.held_runs()])
        return await post(submission)

    monkeypatch.setattr(run_service, "post_workflow_submission", posting)
    run_id = (await runner.submit("still"))["run_id"]
    await runner.drain()

    assert held_while_posting == [[run_id]]
    assert run_gate.held_runs() == []


async def test_held_runs_go_in_order_and_a_new_run_waits_behind_them(monkeypatch):
    from modules.workflow_runner.services import run_gate

    held = run_gate.GateVerdict(True, "the card is taken until 05:42")
    runner = Runner(monkeypatch, [held, run_gate.GateVerdict(False)])

    first = (await runner.submit("first"))["run_id"]
    second = (await runner.submit("second"))["run_id"]  # the gate opened, but the first still waits

    assert runner.posted == []
    assert [run.prompt_id for run in run_gate.held_runs()] == [first, second]
    await runner.drain()
    assert [body["prompt_id"] for body in runner.posted] == [first, second]
    assert runner.supervised == [first, second]


async def test_a_run_inside_the_schedulers_allocation_passes_held_runs(monkeypatch):
    from modules.workflow_runner.services import run_gate

    runner = Runner(
        monkeypatch,
        [run_gate.GateVerdict(True, "the card is taken until 05:42"), run_gate.GateVerdict(False)],
    )
    page = (await runner.submit("page"))["run_id"]
    allocated = await runner.submit("allocated", gatePass="4242")

    assert runner.passes == [None, "4242"]
    assert runner.posted == [json.loads(make_submission("allocated").queue_body_json)]
    assert allocated["run_id"] == "comfy-minted-1"
    assert [run.prompt_id for run in run_gate.held_runs()] == [page]


async def test_the_reason_shown_follows_the_gate(monkeypatch):
    from modules.workflow_runner.services import run_gate

    first = run_gate.GateVerdict(True, "the card is taken until 05:42")
    later = run_gate.GateVerdict(True, "another job waits for the card")
    runner = Runner(monkeypatch, [first, first, later, run_gate.GateVerdict(False)])
    run_id = (await runner.submit("still"))["run_id"]

    await runner.drain()

    assert [error for _id, status, error in runner.statuses] == [first.reason, later.reason, ""]


async def test_a_held_run_cancelled_never_reaches_comfyui(monkeypatch):
    from modules.workflow_runner.services import run_gate, run_service
    from modules.workflow_runner.services.job_store import JobStatus

    runner = Runner(monkeypatch, [run_gate.GateVerdict(True, "the card is taken until 05:42")])
    run_id = (await runner.submit("still"))["run_id"]

    async def get_job(job_id):
        return SimpleNamespace(id=job_id, status=JobStatus.PENDING, result=None)

    monkeypatch.setattr(run_service, "get_job", get_job)
    snapshot = await run_service.cancel_workflow_submission("example:still")

    assert snapshot["status"] == "cancelled"
    assert run_gate.held_runs() == []
    assert runner.statuses[-1] == (run_id, "cancelled", "")
    runner.verdicts = [run_gate.GateVerdict(False)]
    await runner.drain()
    assert runner.posted == []


async def test_a_retry_from_another_allocation_replays_the_same_submission():
    from modules.workflow_runner.services import lifecycle

    payload = {"workflowId": "still", "submissionId": "example:still:retry", "inputs": {}, "gatePass": "4242"}
    first, created = await lifecycle.reserve_submission(payload, "still")
    replay, replay_created = await lifecycle.reserve_submission({**payload, "gatePass": "5151"}, "still")

    assert (created, replay_created) == (True, False)
    assert replay["submission_id"] == first["submission_id"]
