"""Dependency-free contracts shared by Workflow Runner job stores."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Optional


def validate_submission_identity(
    submission_id: Optional[str],
    request_fingerprint: Optional[str],
    comfy_url: Optional[str],
) -> None:
    """Reject partial or unbounded durable lifecycle authority."""

    values = (submission_id, request_fingerprint, comfy_url)
    if all(value is None for value in values):
        return
    if not all(isinstance(value, str) and value for value in values):
        raise ValueError("submission identity fields must be supplied together")
    assert submission_id is not None
    assert request_fingerprint is not None
    assert comfy_url is not None
    if len(submission_id) > 128:
        raise ValueError("submission_id exceeds 128 characters")
    if (
        len(request_fingerprint) != 64
        or any(character not in "0123456789abcdef" for character in request_fingerprint)
    ):
        raise ValueError("request_fingerprint must be a lowercase SHA-256 hex digest")
    if len(comfy_url) > 2048:
        raise ValueError("comfy_url exceeds 2048 characters")


def job_status_value(job: Any) -> str:
    """Return a normalized status string from enum- or string-backed jobs."""

    value = getattr(job, "status", "")
    return str(getattr(value, "value", value) or "").lower()


def failed_run_error(response_body: Any) -> str:
    """Why a failed run failed, for its job's ``error``: the failure's code and ComfyUI's bounded message.

    Every writer of a failed run's job records this, so a caller reading only ``error`` (an orchestra's stage, the
    Runner's run list) reads ComfyUI's message, not the bare code alone.
    """

    payload = response_body.get("payload") if isinstance(response_body, Mapping) else None
    if not isinstance(payload, Mapping):
        return "execution_failed"
    error = payload.get("error")
    code = error.get("message") if isinstance(error, Mapping) else None
    code = code if isinstance(code, str) and code else "execution_failed"
    detail = payload.get("detail")
    return f"{code}: {detail}" if isinstance(detail, str) and detail else code


def job_failure_reason(job: Any) -> Optional[str]:
    """A failed job's reason as its reader should see it: its ``error``, or its result's code and message when the
    ``error`` is missing or the bare code (a row written before every writer carried the message)."""

    error = getattr(job, "error", None)
    result = getattr(job, "result", None)
    body = result.get("body") if isinstance(result, Mapping) else None
    payload = body.get("payload") if isinstance(body, Mapping) else None
    if not isinstance(payload, Mapping) or not isinstance(payload.get("error"), Mapping):
        # A succeeded or cancelled run's result names no failure to read.
        return error
    derived = failed_run_error(body)
    if not error or derived.startswith(f"{error}: "):
        return derived
    return error


__all__ = [
    "failed_run_error",
    "job_failure_reason",
    "job_status_value",
    "validate_submission_identity",
]
