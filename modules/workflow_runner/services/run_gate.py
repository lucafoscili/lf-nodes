"""Hold new submissions back from ComfyUI while an outside scheduler says its card is taken.

A machine whose GPU is shared with other work can name a gate: ``WORKFLOW_RUNNER_GATE_COMMAND``, one command line that
prints one JSON object, ``{"hold": true, "reason": "..."}`` or ``{"hold": false}``. The Runner reads it before a
submission reaches ComfyUI's queue. While it holds, the run is registered at once under a prompt id of its own, shown
pending with the gate's reason, and kept here; held runs go to ComfyUI in submission order once the gate opens, and a run
submitted while others are held waits behind them. A caller that runs inside the scheduler's own allocation sends
``gatePass`` with its request: the command reads it from ``WORKFLOW_RUNNER_GATE_PASS`` and may let that run through.

A gate that cannot be read (no answer in time, a failed exit, unreadable output) holds, and its reason says why: it
never passes or blocks in silence. With no command named there is no gate.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
import subprocess

from dataclasses import dataclass, replace
from typing import Any, Awaitable, Callable, Optional

from ..config import get_settings

LOG = logging.getLogger(__name__)

GATE_PASS_ENV = "WORKFLOW_RUNNER_GATE_PASS"
GATE_TIMEOUT_SECONDS = 20.0
POLL_SECONDS = 5.0


@dataclass(frozen=True)
class GateVerdict:
    hold: bool
    reason: str = ""
    failed: bool = False  # the gate could not be read; it holds, saying why


@dataclass
class HeldRun:
    """One submission kept back from ComfyUI: its prepared envelope already carries ``prompt_id``."""

    prompt_id: str
    submission_id: str
    submission: Any
    gate_pass: Optional[str]
    reason: str
    release: Callable[["HeldRun"], Awaitable[None]]
    note: Callable[["HeldRun", str], Awaitable[None]]


_HELD: list[HeldRun] = []
# The run drain is posting to Core: still held (the reconciler leaves it alone until Core has it), and past
# cancelling here, since Core may already have it; Stop then reaches it through Core.
_RELEASING: Optional[HeldRun] = None
_DRAIN: Optional[asyncio.Task] = None
_LAST_FAILURE = ""


def gate_command() -> str:
    return str(getattr(get_settings(), "WORKFLOW_RUNNER_GATE_COMMAND", "") or "").strip()


def _read_gate_now(command: str, gate_pass: Optional[str]) -> GateVerdict:
    environment = {name: value for name, value in os.environ.items() if name != GATE_PASS_ENV}
    if gate_pass:
        environment[GATE_PASS_ENV] = gate_pass
    # One command line, run by the platform's own rules for it: Windows parses the string itself.
    args = command if os.name == "nt" else shlex.split(command)
    try:
        done = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GATE_TIMEOUT_SECONDS,
            env=environment,
        )
    except subprocess.TimeoutExpired:
        return GateVerdict(True, f"the run gate did not answer within {GATE_TIMEOUT_SECONDS:g} s", True)
    except (OSError, ValueError) as exc:
        return GateVerdict(True, f"the run gate could not start ({exc})", True)
    if done.returncode:
        said = (done.stderr or done.stdout or "").strip().splitlines()[-1:]
        return GateVerdict(
            True,
            f"the run gate failed with exit {done.returncode}" + (f": {said[0]}" if said else ""),
            True,
        )
    try:
        answer = json.loads(done.stdout)
        hold, reason = answer["hold"], answer.get("reason") or ""
        if not isinstance(hold, bool) or not isinstance(reason, str):
            raise TypeError("hold must be a boolean and reason a string")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return GateVerdict(True, f"the run gate answered unreadably ({type(exc).__name__}: {exc})", True)
    return GateVerdict(hold, reason or ("the run gate holds new runs" if hold else ""))


async def read_gate(gate_pass: Optional[str] = None) -> Optional[GateVerdict]:
    """The gate's verdict for one run, or None when no gate is named."""

    global _LAST_FAILURE
    command = gate_command()
    if not command:
        return None
    verdict = await asyncio.to_thread(_read_gate_now, command, gate_pass)
    if verdict.failed and verdict.reason != _LAST_FAILURE:
        LOG.warning("Workflow Runner gate: %s; runs are held until it answers", verdict.reason)
    _LAST_FAILURE = verdict.reason if verdict.failed else ""
    return verdict


async def gate_submission(gate_pass: Optional[str] = None) -> Optional[GateVerdict]:
    """The verdict for a new submission: the gate's, and held behind runs already held unless it carries a pass the
    gate accepts."""

    verdict = await read_gate(gate_pass)
    if verdict is not None and not verdict.hold and _HELD and not gate_pass:
        return GateVerdict(True, _HELD[-1].reason)
    return verdict


def with_prompt_id(submission: Any, prompt_id: str) -> Any:
    """The prepared envelope queued under ``prompt_id``, which ComfyUI keeps as the prompt's own id."""

    body = {**submission.queue_body, "prompt_id": prompt_id}
    return replace(submission, queue_body=body, queue_body_json=json.dumps(body))


def held_runs() -> list[HeldRun]:
    return list(_HELD)


def hold(run: HeldRun) -> None:
    """Keep RUN back until the gate opens; held runs go in the order they came."""

    global _DRAIN
    _HELD.append(run)
    LOG.info("Workflow Runner gate: run %s held (%s)", run.prompt_id, run.reason)
    if _DRAIN is None or _DRAIN.done():
        _DRAIN = asyncio.get_running_loop().create_task(drain())


def cancel_held(prompt_id: str) -> bool:
    """Drop a held run before it reaches ComfyUI; False when it is not held."""

    for index, run in enumerate(_HELD):
        if run.prompt_id == prompt_id and run is not _RELEASING:
            del _HELD[index]
            return True
    return False


async def drain(sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep) -> None:
    """Release held runs in order while the gate lets the first through; otherwise keep each one's reason current.
    A released run stays held until its post returns, so the reconciler never finds it in neither place."""

    global _RELEASING
    while _HELD:
        head = _HELD[0]
        verdict = await read_gate(head.gate_pass)
        if not _HELD or _HELD[0] is not head:
            continue  # cancelled meanwhile
        if verdict is None or not verdict.hold:
            _RELEASING = head
            try:
                await head.release(head)
            except Exception:
                LOG.exception("Workflow Runner gate: held run %s could not be released", head.prompt_id)
            finally:
                _RELEASING = None
                _HELD[:] = [run for run in _HELD if run is not head]
            continue
        for run in list(_HELD):
            if run.reason != verdict.reason:
                run.reason = verdict.reason
                try:
                    await run.note(run, verdict.reason)
                except Exception:
                    LOG.exception("Workflow Runner gate: held run %s could not show its reason", run.prompt_id)
        await sleep(POLL_SECONDS)


def reset_for_tests() -> None:
    global _DRAIN, _LAST_FAILURE, _RELEASING
    _HELD.clear()
    _RELEASING = None
    if _DRAIN is not None and not _DRAIN.done():
        _DRAIN.cancel()
    _DRAIN, _LAST_FAILURE = None, ""


__all__ = [
    "GATE_PASS_ENV",
    "GateVerdict",
    "HeldRun",
    "cancel_held",
    "drain",
    "gate_command",
    "gate_submission",
    "held_runs",
    "hold",
    "read_gate",
    "with_prompt_id",
]
