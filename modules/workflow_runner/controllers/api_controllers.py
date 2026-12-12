import aiohttp
import asyncio
import json
import logging
import math
import time

from aiohttp import web

from ..services.auth_service import (
    create_server_session,
    _require_auth,
    _verify_token_and_email,
    _ENABLE_GOOGLE_OAUTH,
    _WF_DEBUG,
)
from ..services.executor import (
    WorkflowPreparationError,
    execute_workflow,
    _extract_execution_error_message,
    _history_was_interrupted,
    _make_run_payload,
    _sanitize_history,
)
from ..services.job_service import get_job_status
from ..services import job_store
from ..services.job_contracts import failed_run_error
from ..services.run_service import run_workflow
from ..services.sequence_runtime import is_sequence_child_job
from ..services.workflow_service import (
    WorkflowHasNoDownloadableGraphError,
    get_workflow_content,
    list_workflows as svc_list_workflows,
)
from ..config import get_settings
from ._helpers import (
    build_output_preview,
    parse_json_body,
    get_owner_from_request,
    serialize_job,
    serialize_run_summary,
    write_sse_event,
    create_and_set_session_cookie,
    extract_base64_data_from_result,
)

LOG = logging.getLogger(__name__)

SSE_HEARTBEAT_INTERVAL_SECONDS = 15.0
_SSE_CLIENT_DISCONNECTED = object()

# region Helpers
async def _update_job_status_from_history(run_id: str, entry: dict):
    """Update stored job status from ComfyUI history entry."""
    # ``GET /history/{prompt_id}`` normally returns ``{prompt_id: entry}``,
    # while a few Comfy-compatible backends return the entry directly.
    history_entry = entry.get(run_id) if isinstance(entry, dict) else None
    if not isinstance(history_entry, dict):
        history_entry = entry
    status = history_entry.get("status") or {}
    history = _sanitize_history(history_entry)
    if _history_was_interrupted(history_entry) is True:
        result = {
            "http_status": 200,
            "body": _make_run_payload(
                detail="cancelled",
                history={"outputs": history.get("outputs", {})},
            ),
        }
        await job_store.set_job_status(
            run_id,
            job_store.JobStatus.CANCELLED,
            result=result,
        )
    elif status.get("status_str") == "error":
        detail = _extract_execution_error_message(history_entry) or "error"
        result = {
            "http_status": 500,
            "body": _make_run_payload(
                detail=detail,
                history={"outputs": history.get("outputs", {})},
                error_message="execution_failed",
            ),
        }
        await job_store.set_job_status(
            run_id,
            job_store.JobStatus.FAILED,
            result=result,
            error=failed_run_error(result["body"]),
        )
    elif status.get("completed") is True:
        result = {"http_status": 200, "body": _make_run_payload(history=history)}
        await job_store.set_job_status(run_id, job_store.JobStatus.SUCCEEDED, result=result)
    elif history_entry.get("outputs"):
        result = {"http_status": 200, "body": _make_run_payload(history=history)}
        await job_store.set_job_status(run_id, job_store.JobStatus.SUCCEEDED, result=result)

def _summary_requested(request: web.Request) -> bool:
    """Return whether a caller explicitly opted into bounded run cards."""

    return str(request.query.get("summary", "")).lower() in {
        "1",
        "true",
        "yes",
    }


def _history_timestamp_seconds(value, fallback: float = 0.0) -> float:
    """Canonicalize legacy seconds/milliseconds timestamps for history APIs."""

    try:
        timestamp = float(value)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(timestamp) or timestamp < 0:
        return fallback
    # Current stores use Unix seconds. Older/custom stores may have persisted
    # JavaScript milliseconds, which must not outrank newer second values.
    return timestamp / 1000.0 if timestamp >= 1e12 else timestamp


def _normalize_run_history_record(run: dict) -> dict:
    """Return one JSON-safe history record with canonical second timestamps."""

    normalized = dict(run)
    created_at = _history_timestamp_seconds(normalized.get("created_at"))
    normalized["created_at"] = created_at
    normalized["updated_at"] = _history_timestamp_seconds(
        normalized.get("updated_at"),
        created_at,
    )
    return normalized


def _run_history_sort_key(run: dict) -> tuple[float, str]:
    """Sort history cards newest-first by creation time and stable run id."""

    created_at = _history_timestamp_seconds(run.get("created_at"))
    return (-created_at, str(run.get("run_id") or ""))


async def _enrich_submission_handles(runs: list[dict]) -> None:
    """Attach stable lifecycle control fields without expanding result data."""

    from ..services.lifecycle import get_submissions_by_prompts

    by_prompt = await get_submissions_by_prompts(
        [str(run.get("run_id") or "") for run in runs]
    )
    for run in runs:
        lifecycle = by_prompt.get(str(run.get("run_id") or ""))
        if lifecycle is None:
            continue
        run["submission_id"] = lifecycle.get("submission_id")
        run["cancel_requested"] = lifecycle.get("cancel_requested", False)


async def _send_initial_snapshot(
    resp: web.Response,
    subscriber_owner: str | None = None,
    last_event: tuple[str, int] | None = None,
    *,
    summary_only: bool = False,
) -> None:
        """
        Send an initial snapshot of active (pending or running) jobs to the SSE client.

        This function retrieves all jobs from the job store, filters for those with
        statuses PENDING or RUNNING, and sends each as an event to the client via
        Server-Sent Events (SSE). It ensures clients receive the current state before
        live events. If the client disconnects during sending, it stops gracefully.
        Handles exceptions for connection issues and general failures.

        Returns:
            None

        Raises:
            Logs exceptions for failures in building or sending the snapshot.
        """
        try:
            jobs = await job_store.list_jobs(owner_id=subscriber_owner if subscriber_owner else None)

            LOG.debug(f"[_send_initial_snapshot] Total jobs for owner: {len(jobs)}")

            events = []
            for job in jobs.values():
                if is_sequence_child_job(job):
                    continue
                owner = getattr(job, "owner_id", None)
                if subscriber_owner and owner and owner != subscriber_owner:
                    continue
                if last_event is not None:
                    try:
                        last_run_id, last_seq = last_event
                        jid = getattr(job, "id", getattr(job, "run_id", None))
                        if jid == last_run_id and (getattr(job, "seq", 0) or 0) <= last_seq:
                            continue
                    except Exception:
                        pass

                # Preserve the legacy full-result event by default. The
                # bounded card shape is an explicit SSE opt-in.
                try:
                    events.append(
                        serialize_run_summary(job)
                        if summary_only
                        else serialize_job(job, include_result_for_terminal=True)
                    )
                except Exception:
                    LOG.exception("Failed to serialize snapshot event")

            try:
                await _enrich_submission_handles(events)
            except Exception:
                LOG.exception("Failed to enrich SSE snapshot control handles")

            for event in events:
                try:
                    LOG.debug(f"[_send_initial_snapshot] Sending event for run {event.get('run_id')}, status={event.get('status')}")
                    ok = await write_sse_event(resp, event)
                    if not ok:
                        # client disconnected while sending snapshot
                        break
                except Exception:
                    LOG.exception("Failed to send snapshot event to SSE client")
        except Exception:
            LOG.exception("Failed to build/send run snapshot for SSE client")
# endregion

# region Start
async def start_workflow_controller(request: web.Request) -> web.Response:
    """
    Asynchronous controller for starting a workflow via API request.
    This function handles incoming requests to initiate a workflow execution. It first checks for
    authentication if Google OAuth is enabled. It then parses and validates the JSON payload from
    the request, ensuring it is a dictionary. The workflow is executed asynchronously, and the
    result is returned as a JSON response with a 202 status code.
    If the payload is invalid JSON or not a dictionary, appropriate error responses are returned.
    WorkflowPreparationError exceptions are handled by bubbling up the prepared response body
    and status. Other exceptions result in a generic service error response.

    Args:
        request (web.Request): The incoming web request containing the workflow payload.

    Returns:
        web.Response: A JSON response with the workflow result or an error message.
    """
    owner_id = None
    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp
        # centralized extraction/derivation helper
        owner_id = await get_owner_from_request(request)

    # centralized JSON parsing/validation
    payload, err = await parse_json_body(request, expected_type=dict)
    if err:
        return err

    try:
        # Browser and headless callers share the same supervised lifecycle.
        result = await run_workflow(payload, owner_id=owner_id)
        return web.json_response(result, status=202)
    except WorkflowPreparationError as exc:
        return web.json_response(exc.response_body, status=exc.status)
    except Exception as exc:
        detail = getattr(exc, "detail", None)
        if isinstance(detail, str):
            status = 409 if detail.endswith("_conflict") else 400
            return web.json_response({"detail": detail, "error": str(exc)}, status=status)
        return web.json_response({"detail": "service_error", "error": str(exc)}, status=500)
# endregion

# region Status
async def get_workflow_status_controller(request: web.Request) -> web.Response:
    """
    Asynchronous controller to retrieve the status of a workflow run.

    This function handles GET requests to fetch the status of a specific workflow run
    identified by its run_id. It validates the presence of the run_id, queries the job
    status, and returns it as a JSON response. If the run_id is missing or unknown,
    appropriate HTTP errors are raised.

    When the job is successful and contains image outputs, a "data" field with
    base64 encoded image data is included in the response.

    Args:
        request (web.Request): The incoming web request containing the run_id in the URL match info.

    Returns:
        web.Response: A JSON response containing the workflow status.

    Raises:
        web.HTTPBadRequest: If the run_id is not provided in the request.
        web.HTTPNotFound: If the run_id does not correspond to any known job.
    """
    run_id = request.match_info.get("run_id")
    if not run_id:
        raise web.HTTPBadRequest(text="Missing run_id")
    status = await get_job_status(run_id)
    if status is None:
        raise web.HTTPNotFound(text="Unknown run id")

    # Add base64 data field if the job succeeded and has results
    if status.get("status") in ("succeeded", "ready") and status.get("result"):
        base64_data = extract_base64_data_from_result(status["result"])
        if base64_data:
            status["data"] = base64_data

    return web.json_response(status)
# endregion

# region Events (SSE)
async def _wait_for_sse_event(queue, resp: web.StreamResponse):
    """Wait for a queue event while keeping idle SSE connections alive."""
    while True:
        try:
            return await asyncio.wait_for(
                queue.get(),
                timeout=SSE_HEARTBEAT_INTERVAL_SECONDS,
            )
        except asyncio.TimeoutError:
            try:
                # SSE comments are ignored by EventSource but count as bytes on
                # the wire for reverse proxies and other idle-connection guards.
                await resp.write(b": heartbeat\n\n")
            except (ConnectionResetError, asyncio.CancelledError):
                return _SSE_CLIENT_DISCONNECTED
            except Exception:
                LOG.exception("Failed to write SSE heartbeat")
                return _SSE_CLIENT_DISCONNECTED


async def stream_runs_controller(request: web.Request) -> web.Response:
    """
    Server-Sent Events endpoint streaming job status updates.

    Each connected client receives events of shape matching the job status
    payloads produced by `job_store`. The client should open an EventSource to this endpoint.
    """
    subscriber_owner = None
    summary_only = _summary_requested(request)
    # Optional auth for SSE — re-use existing auth flow if enabled.
    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp
        subscriber_owner = await get_owner_from_request(request)
        if not isinstance(subscriber_owner, str) or not subscriber_owner:
            return web.json_response({"detail": "owner_not_found"}, status=403)

    resp = web.StreamResponse(status=200, reason='OK')
    resp.content_type = 'text/event-stream'
    resp.headers['Cache-Control'] = 'no-cache'
    resp.headers['Connection'] = 'keep-alive'

    # examine Last-Event-ID header for resume semantics. Expect format '<run_id>:<seq>'
    last_event_header = request.headers.get("Last-Event-ID")
    # centralized parsing helper handles validation and malformed inputs
    try:
        from ._helpers import parse_last_event_id

        last_event = parse_last_event_id(last_event_header)
    except Exception:
        last_event = None

    await resp.prepare(request)

    q = job_store.subscribe_events()

    try:
        await resp.write(b": connected\n\n")

        # Send an initial queue status snapshot so freshly connected clients
        # see the server queue state immediately (avoids UI showing a 'down'
        # indicator when nothing else is occurring). Use the background
        # helper to keep HTTP queue-fetching logic in one place (SoC).
        try:
            from ..services import background as _bg

            qinfo = await _bg.fetch_queue_status()
            if qinfo is not None:
                qevent = {"type": "queue_status", "pending": qinfo.get("pending", 0), "running": qinfo.get("running", 0)}
                try:
                    # use write_sse_event helper for consistent formatting
                    await write_sse_event(resp, qevent)
                except Exception:
                    LOG.exception("Failed to write initial queue_status to SSE client")
        except Exception:
            # keep SSE path robust; if background helper is unavailable just continue
            LOG.debug("Could not fetch/send initial queue status snapshot")

        await _send_initial_snapshot(
            resp,
            subscriber_owner,
            last_event,
            summary_only=summary_only,
        )

        while True:
            try:
                event = await _wait_for_sse_event(q, resp)
            except asyncio.CancelledError:
                break

            if event is None or event is _SSE_CLIENT_DISCONNECTED:
                # sentinel to close
                break

            if is_sequence_child_job(event):
                continue

            if subscriber_owner is not None and event.get("owner_id") != subscriber_owner:
                continue

            # If the client supplied Last-Event-ID, avoid resending events that
            # are for the same run and have seq <= last_seq. This is a best-effort
            # per-run resume: we don't maintain a global event ordering across runs.
            if last_event is not None:
                try:
                    last_run_id, last_seq = last_event
                    ev_run = event.get("run_id")
                    ev_seq = int(event.get("seq")) if event.get("seq") is not None else None
                    if ev_run is not None and ev_seq is not None:
                        if ev_run == last_run_id and ev_seq <= last_seq:
                            # skip duplicated/older event
                            continue
                except Exception:
                    # fall through and send the event if parsing fails
                    pass

            try:
                if summary_only and event.get("run_id") is not None:
                    event = serialize_run_summary(event)
                else:
                    # Subscriber queues share event dictionaries; lifecycle
                    # enrichment is connection-specific and must not mutate the
                    # shared object.
                    event = dict(event)
                if event.get("run_id") is not None:
                    try:
                        await _enrich_submission_handles([event])
                    except Exception:
                        LOG.exception("Failed to enrich live SSE control handle")
                ok = await write_sse_event(resp, event)
                if not ok:
                    break
            except (ConnectionResetError, asyncio.CancelledError):
                break
    finally:
        job_store.unsubscribe_events(q)

    return resp
# endregion

# region List
async def list_workflows_controller(request: web.Request) -> web.Response:
    """
    Asynchronous controller for listing workflows.

    Checks for Google OAuth authentication if enabled, and returns an authentication response if required.
    Otherwise, retrieves and returns a JSON response containing the list of workflows.

    Args:
        request (web.Request): The incoming web request object.

    Returns:
        web.Response: A JSON response with the workflows data or an authentication error response.
    """
    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp
    return web.json_response({"workflows": svc_list_workflows()})

async def list_runs_controller(request: web.Request) -> web.Response:
    """GET /workflow-runner/runs?status=pending,running&owner=me&limit=100

    Returns a JSON payload:
      { runs: [ { run_id, workflow_id, status, seq, owner_id?,
                  created_at, updated_at, result?, error? }, ... ] }

    The historical response remains the default.  Callers may pass
    ``summary=1`` for the bounded history-card contract.
    """
    
    LOG.debug(f"[list_runs_controller] Called with query: {dict(request.query)}")

    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)

        if isinstance(auth_resp, web.Response):
            LOG.debug(f"[list_runs_controller] Auth failed, returning {auth_resp.status}")
            return auth_resp
        
        LOG.debug(f"[list_runs_controller] Auth succeeded")

    # parse query params
    status_q = request.query.get("status")
    owner_q = request.query.get("owner")
    limit_q = request.query.get("limit")
    try:
        limit = int(limit_q) if limit_q else 100
    except Exception:
        limit = 100
    limit = max(1, min(limit, 200))

    statuses = None
    if status_q:
        # allow comma-separated list, server supports single status filter per adapter call;
        # if multiple statuses provided we will fetch all and filter.
        statuses = [s.strip() for s in status_q.split(",") if s.strip()]

    owner_id = None
    if _ENABLE_GOOGLE_OAUTH:
        owner_id = await get_owner_from_request(request)
        if not isinstance(owner_id, str) or not owner_id:
            return web.json_response({"detail": "owner_not_found"}, status=403)
    elif owner_q and owner_q != "me":
        owner_id = owner_q

    summary_only = _summary_requested(request)
    runs_out = []

    def append_run(job) -> None:
        if is_sequence_child_job(job):
            return
        if summary_only:
            runs_out.append(_normalize_run_history_record(serialize_run_summary(job)))
            return
        serialized = serialize_job(job, include_result_for_terminal=True)
        runs_out.append(
            _normalize_run_history_record(
                {
                    "run_id": serialized.get("run_id"),
                    "workflow_id": serialized.get("workflow_id"),
                    "status": serialized.get("status"),
                    "seq": serialized.get("seq"),
                    "owner_id": serialized.get("owner_id"),
                    "submission_id": serialized.get("submission_id"),
                    "created_at": serialized.get("created_at"),
                    "updated_at": serialized.get("updated_at"),
                    "result": serialized.get("result"),
                    "error": serialized.get("error"),
                }
            )
        )
    # If multiple statuses requested, call list_jobs once per status and merge (bounded)
    if statuses:
        seen = set()
        for s in statuses:
            recs = await job_store.list_jobs(owner_id=owner_id, status=s)
            for k, job in recs.items():
                if k in seen:
                    continue
                seen.add(k)
                append_run(job)
        runs_out.sort(key=_run_history_sort_key)
        runs_out = runs_out[:limit]
    else:
        recs = await job_store.list_jobs(owner_id=owner_id, status=None)
        for k, job in recs.items():
            append_run(job)
        runs_out.sort(key=_run_history_sort_key)
        runs_out = runs_out[:limit]

    await _enrich_submission_handles(runs_out)

    return web.json_response({"runs": runs_out})
# endregion


async def prune_missing_artifacts_controller(request: web.Request) -> web.Response:
    """Remove failed runs and successful history whose recorded files are gone."""

    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp

    payload, err = await parse_json_body(request, expected_type=dict)
    if err is not None:
        return err
    dry_run = payload.get("dry_run")
    if type(dry_run) is not bool:
        return web.json_response({"detail": "invalid_payload"}, status=400)

    candidate_run_ids = payload.get("candidate_run_ids")
    if dry_run:
        if set(payload) != {"dry_run"}:
            return web.json_response({"detail": "invalid_payload"}, status=400)
        candidate_run_ids = None
    elif (
        set(payload) != {"dry_run", "candidate_run_ids"}
        or type(candidate_run_ids) is not list
        or any(type(run_id) is not str or not run_id for run_id in candidate_run_ids)
        or len(candidate_run_ids) != len(set(candidate_run_ids))
    ):
        return web.json_response({"detail": "invalid_payload"}, status=400)

    owner_id = None
    if _ENABLE_GOOGLE_OAUTH:
        owner_id = await get_owner_from_request(request)
        if not isinstance(owner_id, str) or not owner_id:
            return web.json_response({"detail": "owner_not_found"}, status=403)

    # Keep cleanup-specific filesystem/storage imports off the general Runner
    # controller import path (and out of lightweight controller tests).
    from ..services.history_cleanup import prune_missing_artifacts

    result = await prune_missing_artifacts(
        owner_id=owner_id,
        dry_run=dry_run,
        candidate_run_ids=candidate_run_ids,
    )
    return web.json_response(result)

# region Get Workflow Status
async def get_workflow_status_controller(request: web.Request) -> web.Response:
    """
    Get the status of a specific workflow run.

    Returns workflow status with optional base64 encoded data field for completed runs.
    Sets appropriate Content-Type header based on the data type (image/png, image/jpeg, image/svg+xml).
    """
    run_id = request.match_info.get('run_id')
    if not run_id:
        return web.json_response({"detail": "missing_run_id"}, status=400)
    include_detail = str(request.query.get("detail", "1")).lower() not in {
        "0",
        "false",
        "no",
        "summary",
    }

    request_owner_id = None
    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp
        request_owner_id = await get_owner_from_request(request)
        if not isinstance(request_owner_id, str) or not request_owner_id:
            return web.json_response({"detail": "owner_not_found"}, status=403)

    job_status = await get_job_status(run_id)
    if not job_status:
        # ComfyUI history carries no LF owner identity.  Under authentication,
        # an unregistered prompt cannot be exposed safely.
        if request_owner_id is not None:
            return web.json_response({"detail": "run_not_found"}, status=404)
        # Not found in DB, try fetching from ComfyUI history (for headless runs)
        settings = get_settings()
        comfy_url = settings.COMFY_BACKEND_URL
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{comfy_url}/history/{run_id}") as resp:
                    if resp.status == 200:
                        entry : dict [str, dict | list] = await resp.json()
                        outputs = entry.get(run_id).get("outputs") if entry.get(run_id) else entry.get("outputs")
                        if outputs:
                            mock_result = {
                                "http_status": 200,
                                "body": {
                                    "payload": {
                                        "history": {
                                            "outputs": outputs
                                        }
                                    }
                                }
                            }
                            if not include_detail:
                                return web.json_response({
                                    "run_id": run_id,
                                    "status": "succeeded",
                                    "seq": 0,
                                    "outputs": build_output_preview(mock_result),
                                })

                            # Detail requests retain the historical base64
                            # compatibility field for output inspection.
                            data_tuple = extract_base64_data_from_result(mock_result)
                            if data_tuple:
                                mime_type, base64_data = data_tuple
                                return web.json_response({"data": base64_data}, content_type=mime_type)

                            # Binary media histories have no bounded legacy
                            # ``data`` representation. Return the same descriptor
                            # preview as summary requests so callers can render or
                            # download video, audio, and 3D artifacts without
                            # echoing their bytes in JSON.
                            output_preview = build_output_preview(mock_result)
                            if output_preview:
                                return web.json_response({
                                    "run_id": run_id,
                                    "status": "succeeded",
                                    "seq": 0,
                                    "outputs": output_preview,
                                })
                        
                        return web.json_response({"status": "completed"})
                    else:
                        return web.json_response({"detail": "run_not_found"}, status=404)
        except Exception as e:
            LOG.warning("Failed to fetch history for %s: %s", run_id, e)
            return web.json_response({"detail": "Headless run not found"}, status=404)
    else:
        if request_owner_id is not None and job_status.get("owner_id") != request_owner_id:
            return web.json_response({"detail": "run_not_found"}, status=404)
        # For stored jobs, check if pending and update from history
        if job_status.get("status") == "pending":
            settings = get_settings()
            comfy_url = settings.COMFY_BACKEND_URL
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(f"{comfy_url}/history/{run_id}") as resp:
                        if resp.status == 200:
                            entry = await resp.json()
                            await _update_job_status_from_history(run_id, entry)
                            job_status = await get_job_status(run_id)
            except Exception as e:
                LOG.warning("Failed to check history for stored job %s: %s", run_id, e)
        
        # job_service already returns the public JSON shape.  Copy it rather
        # than passing the mapping through the dataclass serializer.
        response_data = dict(job_status)

        if not include_detail:
            summary = serialize_run_summary(response_data)
            await _enrich_submission_handles([summary])
            return web.json_response(summary)

        try:
            from ..services.lifecycle import get_submission_by_prompt

            lifecycle = await get_submission_by_prompt(run_id, include_events=False)
            if lifecycle is not None:
                response_data.update({
                    "submission_id": lifecycle.get("submission_id"),
                    "cancel_requested": lifecycle.get("cancel_requested", False),
                    "lifecycle_status": lifecycle.get("status"),
                    "event_count": lifecycle.get("event_count"),
                    "latest_event": lifecycle.get("latest_event"),
                    "output_manifest": lifecycle.get("output_manifest"),
                    "links": lifecycle.get("links"),
                })
        except Exception:
            LOG.debug("Could not enrich run %s with submission lifecycle", run_id, exc_info=True)

        if response_data.get("status") == "succeeded" and response_data.get("result"):
            try:
                from ..services.remix_inputs import project_public_output_artifacts

                response_data["artifacts"] = project_public_output_artifacts(
                    run_id,
                    response_data["result"],
                )
            except Exception:
                # Artifact handoff is additive. A malformed historical result
                # must not make the ordinary run-detail page unavailable.
                LOG.debug(
                    "Could not project output artifacts for run %s",
                    run_id,
                    exc_info=True,
                )
                response_data["artifacts"] = []

        if response_data.get("status") == "succeeded" and response_data.get("result"):
            data_tuple = extract_base64_data_from_result(response_data["result"])
            if data_tuple:
                mime_type, base64_data = data_tuple
                response_data["data"] = base64_data
                return web.json_response(response_data, content_type=mime_type)

        return web.json_response(response_data)
# endregion


# region Stable submission lifecycle
async def _require_submission_owner(
    request: web.Request,
    snapshot: dict,
) -> web.Response | None:
    """Hide submissions belonging to a different authenticated owner."""

    if not _ENABLE_GOOGLE_OAUTH:
        return None
    owner_id = await get_owner_from_request(request)
    if not isinstance(owner_id, str) or snapshot.get("owner_id") != owner_id:
        return web.json_response({"detail": "submission_not_found"}, status=404)
    return None


async def get_submission_controller(request: web.Request) -> web.Response:
    submission_id = request.match_info.get("submission_id")
    if not submission_id:
        return web.json_response({"detail": "missing_submission_id"}, status=400)

    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp

    from ..services.lifecycle import get_submission

    snapshot = await get_submission(submission_id, include_events=False)
    if snapshot is None:
        return web.json_response({"detail": "submission_not_found"}, status=404)
    owner_error = await _require_submission_owner(request, snapshot)
    if owner_error is not None:
        return owner_error
    return web.json_response(snapshot)


async def get_submission_events_controller(request: web.Request) -> web.Response:
    submission_id = request.match_info.get("submission_id")
    if not submission_id:
        return web.json_response({"detail": "missing_submission_id"}, status=400)

    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp

    from ..services.lifecycle import get_submission

    snapshot = await get_submission(submission_id, include_events=True)
    if snapshot is None:
        return web.json_response({"detail": "submission_not_found"}, status=404)
    owner_error = await _require_submission_owner(request, snapshot)
    if owner_error is not None:
        return owner_error
    return web.json_response({
        "schema": "lf.workflow-events.v1",
        "submission_id": submission_id,
        "events": snapshot.get("events", []),
    })


async def cancel_submission_controller(request: web.Request) -> web.Response:
    submission_id = request.match_info.get("submission_id")
    if not submission_id:
        return web.json_response({"detail": "missing_submission_id"}, status=400)

    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp

    from ..services.lifecycle import get_submission

    snapshot = await get_submission(submission_id, include_events=False)
    if snapshot is None:
        return web.json_response({"detail": "submission_not_found"}, status=404)
    owner_error = await _require_submission_owner(request, snapshot)
    if owner_error is not None:
        return owner_error

    from ..services.run_service import (
        WorkflowCancellationError,
        cancel_workflow_submission,
    )

    try:
        snapshot = await cancel_workflow_submission(submission_id)
    except WorkflowCancellationError as exc:
        return web.json_response(
            {"detail": exc.detail, "error": str(exc)},
            status=exc.status,
        )
    return web.json_response(snapshot, status=202)
# endregion

# region Admin debug UI (debug-only)
async def admin_runs_page(request: web.Request) -> web.Response:
        """Serve a tiny debug HTML page that fetches the admin runs JSON endpoint.

        This page is only available when workflow-runner debug mode (`_WF_DEBUG`) is enabled.
        """
        if not _WF_DEBUG:
            return web.json_response({"detail": "not_enabled"}, status=404)

        html = """
        <!doctype html>
        <html>
        <head>
            <meta charset="utf-8" />
            <title>Workflow Runner - Admin Runs</title>
            <style>
                body { font-family: Arial, Helvetica, sans-serif; margin: 20px; }
                table { border-collapse: collapse; width: 100%; }
                th, td { border: 1px solid #ddd; padding: 8px; }
                th { background: #f4f4f4; }
                tr:nth-child(even){background-color: #f9f9f9;}
            </style>
        </head>
        <body>
            <h2>Workflow Runner — Runs (debug)</h2>
            <p>
                <button id="refresh">Refresh</button>
                <span id="status" style="margin-left:12px; color: #666"></span>
            </p>
            <div id="content">Loading…</div>

        <script>
                    async function loadRuns(){
                        document.getElementById('status').textContent = 'Fetching...';
                        try{
                                                        // Build runs URL relative to the current pathname so we hit
                                                        // /.../admin/runs (not the sibling /.../runs)
                                                            const pathname = window.location.pathname;
                                                            const base = pathname.endsWith('/') ? pathname.slice(0, -1) : pathname;
                                                            const runsUrl = base + '/runs';
                                                        const resp = await fetch(runsUrl);
                    if(!resp.ok){
                        document.getElementById('content').textContent = 'Error: ' + resp.status;
                        document.getElementById('status').textContent = '';
                        return;
                    }
                    const j = await resp.json();
                    const runs = j.runs || [];
                    if(runs.length===0){
                        document.getElementById('content').textContent = 'No runs found';
                        document.getElementById('status').textContent = runs.length + ' runs';
                        return;
                    }
                    let html = '<table><thead><tr>'+
                                         '<th>run_id</th><th>workflow_id</th><th>status</th><th>seq</th><th>owner_id</th><th>created_at</th><th>updated_at</th><th>error</th><th>result</th>'+
                                         '</tr></thead><tbody>';
                    for(const r of runs){
                        html += '<tr>'+
                                        `<td>${r.run_id}</td>`+
                                        `<td>${r.workflow_id ?? ''}</td>`+
                                        `<td>${r.status}</td>`+
                                        `<td>${r.seq ?? ''}</td>`+
                                        `<td>${r.owner_id ?? ''}</td>`+
                                        `<td>${new Date((r.created_at||0)*1000).toLocaleString()}</td>`+
                                        `<td>${r.updated_at? new Date(r.updated_at*1000).toLocaleString() : ''}</td>`+
                                        `<td>${r.error ?? ''}</td>`+
                                        `<td><pre style='white-space:pre-wrap'>${JSON.stringify(r.result || '')}</pre></td>`+
                                        '</tr>';
                    }
                    html += '</tbody></table>';
                    document.getElementById('content').innerHTML = html;
                    document.getElementById('status').textContent = runs.length + ' runs';
                }catch(e){
                    document.getElementById('content').textContent = 'Error: ' + e;
                    document.getElementById('status').textContent = '';
                }
            }
            document.getElementById('refresh').addEventListener('click', loadRuns);
            loadRuns();
        </script>
        </body>
        </html>
        """

        return web.Response(text=html, content_type='text/html')

async def admin_runs_api(request: web.Request) -> web.Response:
    """Return JSON list of all runs (debug-only).

    This returns the same shape as the client cold-load endpoint but is explicitly
    intended for debugging and browsing via the admin page.
    """
    if not _WF_DEBUG:
        return web.json_response({"detail": "not_enabled"}, status=404)

    recs = await job_store.list_jobs(owner_id=None, status=None)
    out = []
    for k, job in recs.items():
        s = serialize_job(job, include_result_for_terminal=True)
        out.append(
            _normalize_run_history_record(
                {
                    "run_id": s.get("run_id"),
                    "workflow_id": s.get("workflow_id"),
                    "status": s.get("status"),
                    "seq": s.get("seq"),
                    "owner_id": s.get("owner_id"),
                    "submission_id": s.get("submission_id"),
                    "created_at": s.get("created_at"),
                    "updated_at": s.get("updated_at"),
                    "result": s.get("result"),
                    "error": s.get("error"),
                }
            )
        )
    out.sort(key=_run_history_sort_key)
    return web.json_response({"runs": out})
# endregion

# region Models
async def list_models_controller(request: web.Request, is_image_models: bool = False) -> web.Response:
    """
    Asynchronous handler for retrieving available models from all engines.

    Args:
        request (web.Request): The incoming web request object.
        is_image_models (bool): Flag indicating whether to retrieve image models.

    Returns:
        web.Response: A JSON response containing engines and their models.

    Returns a JSON response with engines and their models.
    """
    from ..services.model_service import get_all_models

    try:
        models_data = await get_all_models(is_image_models=is_image_models)
        return web.json_response(models_data)
    except Exception as exc:
        LOG.exception("Error retrieving models")
        return web.json_response({"detail": "service_error", "error": str(exc)}, status=500)
# endregion

# region Get Workflow
async def get_workflow_controller(request: web.Request) -> web.Response:
    """
    Asynchronous handler for retrieving workflow content via API.
    This function processes a GET request to fetch the content of a specific workflow
    identified by its ID. It performs authentication if Google OAuth is enabled,
    validates the workflow ID, and returns the workflow content as a JSON response.

    Args:
        request (web.Request): The incoming web request object containing match info
            for the workflow ID.

    Returns:
        web.Response: A JSON response containing the workflow content if found,
            or an error response (400 for missing ID, 401/403 for auth failure,
            404 if the workflow is unknown, or 409 if the registered workflow is
            a graph-free orchestra).

    Raises:
        None explicitly, but may propagate exceptions from underlying functions
        like _require_auth or get_workflow_content.
    """
    workflow_id = request.match_info.get('workflow_id')
    if not workflow_id:
        return web.Response(status=400, text='Missing workflow_id')
    if _ENABLE_GOOGLE_OAUTH:
        auth_resp = await _require_auth(request)
        if isinstance(auth_resp, web.Response):
            return auth_resp

    try:
        content = get_workflow_content(workflow_id)
    except WorkflowHasNoDownloadableGraphError as exc:
        return web.json_response({"detail": exc.code}, status=409)
    if content is None:
        return web.Response(status=404, text='Workflow not found')
    return web.json_response(content)
# endregion

# region Verify
async def verify_controller(request: web.Request) -> web.Response:
    """
    Asynchronous handler for POST /workflow-runner/verify endpoint.
    Validates a Google id_token using existing authentication helpers. On successful validation,
    creates a server session and sets a secure session cookie ("LF_SESSION") in the response.
    If Google OAuth is not enabled, returns a 400 error with "oauth_not_enabled".
    If the request body is invalid JSON, returns a 400 error with "invalid_json".
    If the id_token is missing, returns a 400 error with "missing_id_token".
    If token verification fails or is forbidden, returns a 401 error with "invalid_token_or_forbidden".
    If session creation fails, returns a 500 error with "server_error".
    On success, returns a 200 JSON response with {"detail": "ok"} and sets the session cookie.

    Args:
        request (web.Request): The incoming web request containing the id_token in the JSON body.

    Returns:
        web.Response: A JSON response indicating success or error, with appropriate status code and cookies set.
    """
    if not _ENABLE_GOOGLE_OAUTH:
        return web.json_response({"detail": "oauth_not_enabled"}, status=400)

    try:
        raw = await request.read()
        try:
            body = json.loads(raw.decode('utf-8')) if raw else {}
        except Exception:
            body = None
    except Exception:
        return web.json_response({"detail": "invalid_json"}, status=400)

    id_token = body.get("id_token") if isinstance(body, dict) else None
    if not id_token:
        return web.json_response({"detail": "missing_id_token"}, status=400)

    ok, email = await _verify_token_and_email(id_token)
    if not ok:
        return web.json_response({"detail": "invalid_token_or_forbidden"}, status=401)

    # Use centralized helper to create session and set cookies
    resp = web.json_response({"detail": "ok"})
    try:
        sid, expires_at = create_and_set_session_cookie(resp, request, email, create_session_fn=create_server_session)
        if sid is None:
            return web.json_response({"detail": "server_error"}, status=500)
    except Exception:
        LOG.exception("Failed to create/set session cookie")
        return web.json_response({"detail": "server_error"}, status=500)

    return resp
# endregion

# region Debug Login
async def debug_login_controller(request: web.Request) -> web.Response:
    """
    Asynchronous handler for the POST /workflow-runner/debug-login endpoint.
    This endpoint is only available when the `WORKFLOW_RUNNER_DEBUG` flag is
    enabled (represented in-code as `_WF_DEBUG`). It allows creating a test
    session for debugging purposes. The handler parses the request body for an
    optional 'email' field, defaulting to 'test@example.com' if not provided.
    It then creates a server session using the provided or default email and
    sets an LF_SESSION cookie in the response.

    Parameters:
        request (web.Request): The incoming web request object containing
            the JSON payload with optional 'email' field.

    Returns:
        web.Response: A JSON response indicating success or error.
            - On success: {"detail": "ok", "email": "<email>"}
            - On debug not enabled: {"detail": "not_enabled"} (404)
            - On invalid JSON: {"detail": "invalid_json"} (400)
            - On session creation failure: {"detail": "server_error"} (500)

    Notes:
        - The LF_SESSION cookie is set with httponly=True, samesite="Lax",
          secure=True, and max_age=_SESSION_TTL.
        - Do NOT enable this flag in production environments.
    """
    if not _WF_DEBUG:
        return web.json_response({"detail": "not_enabled"}, status=404)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"detail": "invalid_json"}, status=400)
    email = (body.get("email") or "test@example.com").lower()
    resp = web.json_response({"detail": "ok", "email": email})
    try:
        sid, expires_at = create_and_set_session_cookie(resp, request, email, create_session_fn=create_server_session)
        if sid is None:
            return web.json_response({"detail": "server_error"}, status=500)
    except Exception:
        LOG.exception("Failed to set debug session cookie")
        return web.json_response({"detail": "server_error"}, status=500)
    return resp
# endregion
