from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


# The retention tests need only Workflow Runner's configured API prefix, not
# ComfyUI's GPU-heavy constants bootstrap.
constants_module = types.ModuleType("modules.utils.constants")
constants_module.API_ROUTE_PREFIX = "/api/lf-nodes"
sys.modules.setdefault("modules.utils.constants", constants_module)

from modules.workflow_runner.services import background, job_store, job_store_sqlite
from modules.workflow_runner.services import sequence_runtime


def test_runner_api_routes_await_background_lifecycle_startup() -> None:
    routes_path = Path(background.__file__).parents[1] / "controllers" / "api_routes.py"
    source = routes_path.read_text(encoding="utf-8")

    assert "async def _get_api_controllers" in source
    assert "await background.start_background_tasks(PromptServer.instance.app)" in source
    assert "api_controllers = _get_api_controllers()" not in source


@pytest.mark.asyncio
async def test_background_lifecycle_resumes_and_stops_sequence_supervisors(
    monkeypatch,
) -> None:
    resume = AsyncMock(return_value=[])
    stop = AsyncMock()
    monkeypatch.setattr(sequence_runtime, "resume_sequence_executions", resume)
    monkeypatch.setattr(sequence_runtime, "stop_sequence_supervisors", stop)
    monkeypatch.setattr(background, "_JOB_TTL_SECONDS", 0)
    app = {}

    await background.start_background_tasks(app)
    await background.stop_background_tasks(app)

    resume.assert_awaited_once_with()
    stop.assert_awaited_once_with()
    assert "_workflow_runner_bg_started" not in app


@pytest.mark.asyncio
async def test_background_lifecycle_retries_failed_sequence_resume_without_restarting_loops(
    monkeypatch,
) -> None:
    resume = AsyncMock(side_effect=[RuntimeError("resume failed"), []])
    stop = AsyncMock()
    active_reconciler_started = asyncio.Event()
    queue_publisher_started = asyncio.Event()

    async def active_reconciler(_job_store) -> None:
        active_reconciler_started.set()
        await asyncio.Event().wait()

    async def queue_publisher(_job_store) -> None:
        queue_publisher_started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(sequence_runtime, "resume_sequence_executions", resume)
    monkeypatch.setattr(sequence_runtime, "stop_sequence_supervisors", stop)
    monkeypatch.setattr(background, "_active_job_reconciler_loop", active_reconciler)
    monkeypatch.setattr(background, "_queue_status_publisher_loop", queue_publisher)
    monkeypatch.setattr(background, "_JOB_TTL_SECONDS", 0)
    app = {}

    await background.start_background_tasks(app)
    await active_reconciler_started.wait()
    await queue_publisher_started.wait()
    first_reconciler = app["_active_job_reconciler_task"]
    first_publisher = app["_queue_status_publisher_task"]

    await background.start_background_tasks(app)
    await background.start_background_tasks(app)

    assert resume.await_count == 2
    assert app["_active_job_reconciler_task"] is first_reconciler
    assert app["_queue_status_publisher_task"] is first_publisher

    await background.stop_background_tasks(app)


@pytest.mark.asyncio
async def test_concurrent_background_starts_share_one_startup(
    monkeypatch,
) -> None:
    resume_entered = asyncio.Event()
    release_resume = asyncio.Event()
    resume_calls = 0
    loop_starts = {"active": 0, "queue": 0}

    async def resume() -> list[str]:
        nonlocal resume_calls
        resume_calls += 1
        resume_entered.set()
        await release_resume.wait()
        return []

    async def active_reconciler(_job_store) -> None:
        loop_starts["active"] += 1
        await asyncio.Event().wait()

    async def queue_publisher(_job_store) -> None:
        loop_starts["queue"] += 1
        await asyncio.Event().wait()

    monkeypatch.setattr(sequence_runtime, "resume_sequence_executions", resume)
    monkeypatch.setattr(sequence_runtime, "stop_sequence_supervisors", AsyncMock())
    monkeypatch.setattr(background, "_active_job_reconciler_loop", active_reconciler)
    monkeypatch.setattr(background, "_queue_status_publisher_loop", queue_publisher)
    monkeypatch.setattr(background, "_JOB_TTL_SECONDS", 0)
    app = {}

    first_start = asyncio.create_task(background.start_background_tasks(app))
    await resume_entered.wait()
    second_start = asyncio.create_task(background.start_background_tasks(app))
    await asyncio.sleep(0)

    assert resume_calls == 1
    release_resume.set()
    await asyncio.gather(first_start, second_start)
    await asyncio.sleep(0)

    assert resume_calls == 1
    assert loop_starts == {"active": 1, "queue": 1}

    await background.stop_background_tasks(app)


@pytest.mark.asyncio
async def test_runner_api_loader_starts_background_tasks_before_controller_import(
    monkeypatch,
) -> None:
    routes_path = Path(background.__file__).parents[1] / "controllers" / "api_routes.py"
    module_name = "modules.workflow_runner.controllers._api_routes_lifecycle_test"

    class FakeRoutes:
        @staticmethod
        def get(_path):
            return lambda handler: handler

        @staticmethod
        def post(_path):
            return lambda handler: handler

    app = {}
    server_stub = types.ModuleType("server")
    server_stub.PromptServer = SimpleNamespace(
        instance=SimpleNamespace(app=app, routes=FakeRoutes())
    )
    config_stub = types.ModuleType("modules.workflow_runner.config")
    config_stub.API_ROUTE_PREFIX = "/api/lf-nodes"
    config_stub.get_settings = lambda: SimpleNamespace(WORKFLOW_RUNNER_ENABLED=True)
    starter = AsyncMock()
    controller_sentinel = object()

    monkeypatch.setattr(background, "start_background_tasks", starter)
    with monkeypatch.context() as context:
        context.setitem(sys.modules, "server", server_stub)
        context.setitem(sys.modules, "modules.workflow_runner.config", config_stub)
        spec = importlib.util.spec_from_file_location(module_name, routes_path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        context.setitem(sys.modules, module_name, module)
        spec.loader.exec_module(module)
        import_controller = Mock(return_value=controller_sentinel)
        context.setattr(module.importlib, "import_module", import_controller)

        loaded = await module._get_api_controllers()

    assert loaded is controller_sentinel
    starter.assert_awaited_once_with(app)
    import_controller.assert_called_once_with(
        "lf_nodes.modules.workflow_runner.controllers.api_controllers"
    )


def _job(
    run_id: str,
    status: job_store.JobStatus,
    *,
    created_at: float,
    updated_at: float | None,
    comfy_url: str | None = "http://comfy:8188",
    submission_id: str | None = None,
) -> job_store.Job:
    return job_store.Job(
        id=run_id,
        workflow_id="generic",
        status=status,
        created_at=created_at,
        updated_at=updated_at,
        seq=2,
        owner_id="owner-a",
        comfy_url=comfy_url,
        submission_id=submission_id,
    )


def test_queue_snapshot_requires_both_well_formed_active_queues() -> None:
    assert background._active_prompt_ids_from_queue(
        {
            "queue_pending": [[1, "pending-prompt", {}, {}]],
            "queue_running": [[0, "running-prompt", {}, {}]],
        }
    ) == {"pending-prompt", "running-prompt"}

    assert background._active_prompt_ids_from_queue({}) is None
    assert background._active_prompt_ids_from_queue(
        {"queue_pending": [], "queue_running": [[0]]}
    ) is None


@pytest.mark.asyncio
async def test_zero_ttl_disables_automatic_terminal_history_deletion() -> None:
    manager = types.SimpleNamespace(list_jobs=AsyncMock())

    removed = await background._prune_jobs_once(manager, now=10_000.0, ttl_seconds=0)

    assert removed == []
    manager.list_jobs.assert_not_awaited()


@pytest.mark.asyncio
async def test_pending_job_older_than_ten_minutes_is_never_made_terminal(
    monkeypatch,
) -> None:
    now = 10_000.0
    job_store._jobs["long-pending"] = _job(
        "long-pending",
        job_store.JobStatus.PENDING,
        created_at=now - 3_600.0,
        updated_at=now - 3_600.0,
    )
    queue_fetch = AsyncMock(return_value=set())
    monkeypatch.setattr(background, "fetch_active_prompt_ids", queue_fetch)

    removed = await background._prune_jobs_once(
        job_store,
        now=now,
        ttl_seconds=300.0,
    )

    assert removed == []
    assert job_store._jobs["long-pending"].status is job_store.JobStatus.PENDING
    queue_fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconciler_fails_old_active_job_only_after_verified_absence(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "orphaned-running"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    events = job_store.subscribe_events()
    session = comfy_api_mock(
        history_sequence=[{}, {}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == [(prompt_id, "failed")]
    updated = job_store._jobs[prompt_id]
    assert updated.status is job_store.JobStatus.FAILED
    assert updated.owner_id == "owner-a"
    assert updated.seq == 3
    assert updated.error == "execution_state_lost"
    assert updated.result["body"]["payload"]["error"]["message"] == "execution_state_lost"
    assert session._history_i == 2
    assert session._queue_i == 1
    event = events.get_nowait()
    assert event["run_id"] == prompt_id
    assert event["status"] == "failed"
    assert event["owner_id"] == "owner-a"
    assert event["seq"] == 3


@pytest.mark.asyncio
async def test_what_polls_active_jobs_never_decodes_the_finished_history(
    tmp_path, monkeypatch: pytest.MonkeyPatch, comfy_api_mock
) -> None:
    # A history of 25,000 finished runs holds 500 MB of results: decoding them
    # every 30 seconds kept Core from answering anyone for 13 seconds each time.
    async def adapter():
        return job_store_sqlite

    await job_store_sqlite.close()
    monkeypatch.setattr(job_store_sqlite, "_DB_PATH", str(tmp_path / "history.db"))
    monkeypatch.setattr(job_store_sqlite, "_conn_lock", asyncio.Lock())
    monkeypatch.setattr(job_store, "_USE_PERSISTENCE", True)
    monkeypatch.setattr(job_store, "_get_adapter", adapter)
    decoded: list[str] = []
    read = job_store_sqlite._record_from_row
    try:
        for name in ("done-a", "done-b", "waiting", "going"):
            await job_store.create_job(name, "wf")
        for name in ("done-a", "done-b"):
            await job_store.set_job_status(name, job_store.JobStatus.SUCCEEDED, result={"big": "x"})
        await job_store.set_job_status("going", job_store.JobStatus.RUNNING)
        monkeypatch.setattr(
            job_store_sqlite, "_record_from_row", lambda row: decoded.append(row[0]) or read(row)
        )

        assert await background._reconcile_active_jobs_once(job_store, session=comfy_api_mock()) == []
        assert sorted(decoded) == ["going", "waiting"]
    finally:
        await job_store_sqlite.close()


@pytest.mark.asyncio
async def test_reconciler_leaves_a_run_the_gate_holds_alone(comfy_api_mock) -> None:
    # A held run is pending under its own prompt id, absent from Core's queue and history until the gate opens.
    from modules.workflow_runner.services import run_gate

    now = 10_000.0
    prompt_id = "held-by-the-gate"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.PENDING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    run_gate._HELD.append(
        run_gate.HeldRun(prompt_id, "example:held", None, None, "the card is taken", AsyncMock(), AsyncMock())
    )
    session = comfy_api_mock(
        history_sequence=[{}, {}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )
    try:
        reconciled = await background._reconcile_active_jobs_once(
            job_store,
            now=now,
            grace_seconds=120.0,
            session=session,
        )
    finally:
        run_gate._HELD.clear()

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.PENDING
    assert session._history_i == 0


@pytest.mark.asyncio
async def test_reconciler_preserves_active_prompt_in_verified_queue(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "still-running"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    session = comfy_api_mock(
        history_sequence=[{}],
        queue_sequence=[
            {"queue_pending": [], "queue_running": [[0, prompt_id, {}, {}]]}
        ],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.RUNNING
    assert session._history_i == 1


@pytest.mark.asyncio
async def test_reconciler_preserves_active_job_when_core_queue_is_unavailable(
    monkeypatch,
) -> None:
    now = 10_000.0
    prompt_id = "unverified-running"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    history_fetch = AsyncMock(return_value=(True, None))
    monkeypatch.setattr(
        background,
        "fetch_active_prompt_ids",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(background, "_fetch_prompt_history", history_fetch)

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=object(),
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.RUNNING
    assert history_fetch.await_count == 1


@pytest.mark.asyncio
async def test_reconciler_preserves_recent_active_job_even_with_empty_core(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "publication-grace"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.PENDING,
        created_at=now - 30.0,
        updated_at=now - 30.0,
    )
    session = comfy_api_mock(
        history_sequence=[{}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.PENDING
    assert session._queue_i == 0


@pytest.mark.asyncio
async def test_reconciler_preserves_legacy_active_job_without_backend_authority(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "legacy-unbound"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
        comfy_url=None,
    )
    session = comfy_api_mock(
        history_sequence=[{}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.RUNNING
    assert session._history_i == 0
    assert session._queue_i == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("history_status", "messages", "expected_status", "expected_error"),
    [
        ("success", [], job_store.JobStatus.SUCCEEDED, None),
        (
            "error",
            [["execution_error", {"exception_message": "model failed"}]],
            job_store.JobStatus.FAILED,
            "execution_failed: model failed",
        ),
        (
            "error",
            [["execution_interrupted", {"timestamp": 1}]],
            job_store.JobStatus.CANCELLED,
            None,
        ),
    ],
)
async def test_reconciler_publishes_actual_terminal_history_state(
    comfy_api_mock,
    history_status,
    messages,
    expected_status,
    expected_error,
) -> None:
    now = 10_000.0
    prompt_id = f"history-{expected_status.value}"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    history_entry = {
        "status": {
            "completed": True,
            "status_str": history_status,
            "messages": messages,
        },
        "outputs": {"save": {"images": [{"filename": "result.png"}]}},
    }
    session = comfy_api_mock(
        history_sequence=[{prompt_id: history_entry}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == [(prompt_id, expected_status.value)]
    updated = job_store._jobs[prompt_id]
    assert updated.status is expected_status
    assert updated.error == expected_error
    assert updated.result["body"]["payload"]["history"]["outputs"] == history_entry["outputs"]


@pytest.mark.asyncio
async def test_reconciler_rechecks_history_after_queue_before_declaring_state_lost(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "published-after-queue"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    history_entry = {
        "status": {"completed": True, "status_str": "success", "messages": []},
        "outputs": {"save": {"images": [{"filename": "late.png"}]}},
    }
    session = comfy_api_mock(
        history_sequence=[{}, {prompt_id: history_entry}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == [(prompt_id, "succeeded")]
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.SUCCEEDED
    assert job_store._jobs[prompt_id].error is None
    assert session._history_i == 2
    assert session._queue_i == 1


@pytest.mark.asyncio
async def test_reconciler_preserves_when_second_history_read_is_ambiguous(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "ambiguous-second-history"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    session = comfy_api_mock(
        history_sequence=[{}, {"different-prompt": {"outputs": {}}}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.RUNNING
    assert session._history_i == 2
    assert session._queue_i == 1


@pytest.mark.asyncio
async def test_reconciler_preserves_completed_history_with_unknown_status(
    comfy_api_mock,
) -> None:
    now = 10_000.0
    prompt_id = "future-history-status"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    session = comfy_api_mock(
        history_sequence=[
            {
                prompt_id: {
                    "status": {
                        "completed": True,
                        "status_str": "future-terminal",
                        "messages": [],
                    },
                    "outputs": {},
                }
            }
        ],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.RUNNING
    assert session._history_i == 1
    assert session._queue_i == 0


@pytest.mark.asyncio
async def test_reconciler_cas_does_not_overwrite_concurrent_cancellation(
    comfy_api_mock,
    monkeypatch,
) -> None:
    now = 10_000.0
    prompt_id = "cancel-race"
    job_store._jobs[prompt_id] = _job(
        prompt_id,
        job_store.JobStatus.RUNNING,
        created_at=now - 1_000.0,
        updated_at=now - 1_000.0,
    )
    original_cas = job_store.set_job_status_if_unchanged

    async def cancel_before_cas(*args, **kwargs):
        await job_store.set_job_status(prompt_id, job_store.JobStatus.CANCELLED)
        return await original_cas(*args, **kwargs)

    monkeypatch.setattr(
        job_store,
        "set_job_status_if_unchanged",
        cancel_before_cas,
    )
    session = comfy_api_mock(
        history_sequence=[{}],
        queue_sequence=[{"queue_pending": [], "queue_running": []}],
    )

    reconciled = await background._reconcile_active_jobs_once(
        job_store,
        now=now,
        grace_seconds=120.0,
        session=session,
    )

    assert reconciled == []
    assert job_store._jobs[prompt_id].status is job_store.JobStatus.CANCELLED


@pytest.mark.asyncio
async def test_retention_starts_at_terminal_updated_at(monkeypatch) -> None:
    now = 1_000.0
    job_store._jobs.update(
        {
            "recent-terminal": _job(
                "recent-terminal",
                job_store.JobStatus.SUCCEEDED,
                created_at=0.0,
                updated_at=900.0,
            ),
            "expired-terminal": _job(
                "expired-terminal",
                job_store.JobStatus.FAILED,
                created_at=0.0,
                updated_at=600.0,
            ),
            "unknown-terminal-time": _job(
                "unknown-terminal-time",
                job_store.JobStatus.CANCELLED,
                created_at=0.0,
                updated_at=None,
            ),
        }
    )
    monkeypatch.setattr(
        background,
        "fetch_active_prompt_ids",
        AsyncMock(return_value=set()),
    )

    removed = await background._prune_jobs_once(
        job_store,
        now=now,
        ttl_seconds=300.0,
    )

    assert removed == ["expired-terminal"]
    assert set(job_store._jobs) == {"recent-terminal", "unknown-terminal-time"}


@pytest.mark.asyncio
async def test_retention_never_prunes_sequence_owned_child_independently(
    monkeypatch,
) -> None:
    child_id = "expired-private-child"
    job_store._jobs[child_id] = _job(
        child_id,
        job_store.JobStatus.SUCCEEDED,
        created_at=0.0,
        updated_at=100.0,
        submission_id="lfseq:0123456789abcdef0123456789abcdef:00",
    )
    queue_snapshot = AsyncMock(return_value=set())
    monkeypatch.setattr(background, "fetch_active_prompt_ids", queue_snapshot)

    removed = await background._prune_jobs_once(
        job_store,
        now=1_000.0,
        ttl_seconds=300.0,
    )

    assert removed == []
    assert child_id in job_store._jobs
    queue_snapshot.assert_not_awaited()


@pytest.mark.asyncio
async def test_retention_preserves_comfy_pending_and_running_prompts(monkeypatch) -> None:
    job_store._jobs.update(
        {
            "comfy-pending": _job(
                "comfy-pending",
                job_store.JobStatus.FAILED,
                created_at=0.0,
                updated_at=100.0,
            ),
            "comfy-running": _job(
                "comfy-running",
                job_store.JobStatus.SUCCEEDED,
                created_at=0.0,
                updated_at=100.0,
            ),
            "inactive": _job(
                "inactive",
                job_store.JobStatus.CANCELLED,
                created_at=0.0,
                updated_at=100.0,
            ),
        }
    )
    monkeypatch.setattr(
        background,
        "fetch_active_prompt_ids",
        AsyncMock(return_value={"comfy-pending", "comfy-running"}),
    )

    removed = await background._prune_jobs_once(
        job_store,
        now=1_000.0,
        ttl_seconds=300.0,
    )

    assert removed == ["inactive"]
    assert set(job_store._jobs) == {"comfy-pending", "comfy-running"}


@pytest.mark.asyncio
async def test_retention_fails_safe_when_comfy_queue_is_unverified(monkeypatch) -> None:
    job_store._jobs["expired"] = _job(
        "expired",
        job_store.JobStatus.FAILED,
        created_at=0.0,
        updated_at=100.0,
    )
    monkeypatch.setattr(
        background,
        "fetch_active_prompt_ids",
        AsyncMock(return_value=None),
    )

    removed = await background._prune_jobs_once(
        job_store,
        now=1_000.0,
        ttl_seconds=300.0,
    )

    assert removed == []
    assert "expired" in job_store._jobs


@pytest.mark.asyncio
async def test_retention_hard_deletes_expired_sqlite_row(monkeypatch, tmp_path) -> None:
    await job_store_sqlite.close()
    job_store_sqlite.configure(str(tmp_path / "retention.db"))
    monkeypatch.setattr(job_store, "_USE_PERSISTENCE", True)
    monkeypatch.setattr(job_store, "_adapter", job_store_sqlite)
    monkeypatch.setattr(background, "fetch_active_prompt_ids", AsyncMock(return_value=set()))
    try:
        monkeypatch.setattr(job_store_sqlite.time, "time", lambda: 100.0)
        await job_store_sqlite.create_job("sqlite-expired", "generic", "owner-a")
        monkeypatch.setattr(job_store_sqlite.time, "time", lambda: 200.0)
        await job_store_sqlite.set_job_status("sqlite-expired", "succeeded")

        removed = await background._prune_jobs_once(
            job_store,
            now=501.0,
            ttl_seconds=300.0,
        )

        assert removed == ["sqlite-expired"]
        assert await job_store_sqlite.get_job("sqlite-expired") is None
    finally:
        await job_store_sqlite.close()
        job_store_sqlite.configure(None)


@pytest.mark.asyncio
async def test_reconciler_sqlite_cas_preserves_owner_and_publishes_event(
    comfy_api_mock,
    monkeypatch,
    tmp_path,
) -> None:
    await job_store_sqlite.close()
    job_store_sqlite.configure(str(tmp_path / "reconcile.db"))
    monkeypatch.setattr(job_store, "_USE_PERSISTENCE", True)
    monkeypatch.setattr(job_store, "_adapter", job_store_sqlite)
    events = job_store_sqlite.subscribe_events()
    try:
        monkeypatch.setattr(job_store_sqlite.time, "time", lambda: 100.0)
        await job_store.create_job(
            "sqlite-orphan",
            "generic",
            owner_id="owner-a",
            submission_id="sqlite-orphan-submission",
            request_fingerprint="a" * 64,
            comfy_url="http://comfy:8188",
        )
        events.get_nowait()
        session = comfy_api_mock(
            history_sequence=[{}],
            queue_sequence=[{"queue_pending": [], "queue_running": []}],
        )

        reconciled = await background._reconcile_active_jobs_once(
            job_store,
            now=1_000.0,
            grace_seconds=120.0,
            session=session,
        )

        assert reconciled == [("sqlite-orphan", "failed")]
        updated = await job_store_sqlite.get_job("sqlite-orphan")
        assert updated is not None
        assert updated.status == "failed"
        assert updated.owner_id == "owner-a"
        assert updated.seq == 1
        event = events.get_nowait()
        assert event["run_id"] == "sqlite-orphan"
        assert event["status"] == "failed"
        assert event["owner_id"] == "owner-a"
        assert event["seq"] == 1
    finally:
        job_store_sqlite.unsubscribe_events(events)
        await job_store_sqlite.close()
        job_store_sqlite.configure(None)
