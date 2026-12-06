from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional, Tuple

from ..comfy.prompt_queue import comfy_prompt_queue, prompt_queue_activity

_EDITING_CONTEXTS: Dict[str, Dict[str, Any]] = {}

# Editor work (a filter call) running on each context, and the contexts whose paused graph has
# resumed. ComfyUI's prompt worker resets shared model and GPU state after every node, so a model
# call left running on another thread while the graph moves on has its buffers taken from under
# it: the graph resumes only once its context's work has ended, and takes no new work after.
_WORK_CONDITION = threading.Condition()
_WORK_IN_FLIGHT: Dict[str, int] = {}
_RESUMED_CONTEXTS: set[str] = set()

# The key a context declares whether its node holds the graph paused while its editor runs (the breakpoint) or
# returned at once (Load and edit images), when its editor's model filters would run beside later prompts.
HOLDS_GRAPH_KEY = "holds_graph"

# Model filters running on contexts that hold no paused graph, by a token of each call: (context, filter).
_DETACHED_MODEL_WORK: Dict[object, Tuple[str, str]] = {}

# How long a prompt let through ComfyUI's on-prompt handlers counts as on its way to the queue: ComfyUI validates it
# between its handlers and its queue, where prompt_queue_activity cannot see it. When the last was let through.
SUBMISSION_WINDOW_SECONDS = 10.0
_LAST_SUBMISSION: Optional[float] = None


# The flags ComfyUI's Unload models and Free memory (POST /free) set on its prompt queue. They wake the prompt worker,
# which unloads every model and resets its state on its own thread, beside any model filter sampling then; ComfyUI's
# /free has no handler to refuse them in, so the queue's set_flag is wrapped once (_free_hold) and holds them while a
# detached model filter samples, handing them on when the last ends. A paused graph's filter needs no hold: the
# worker reads its flags only between prompts, and the graph resumes once its filters end (resume_editing_context).
FREE_FLAGS = frozenset({"unload_models", "free_memory"})


class _FreeHold:
    """ComfyUI's prompt queue's set_flag, holding /free's flags while a detached model filter samples."""

    def __init__(self, queue: Any) -> None:
        self.set_flag_through = queue.set_flag
        self.held: Dict[str, Any] = {}

    def set_flag(self, name: str, data: Any) -> None:
        with _WORK_CONDITION:
            running = list(_DETACHED_MODEL_WORK.values()) if name in FREE_FLAGS else []
            if not running:
                self.set_flag_through(name, data)
                return
            self.held[name] = data
        for identifier, filter_label in running:
            logging.warning(
                "[lf-nodes] ComfyUI's %s (Unload models or Free memory) waits until the editor's %s on %s ends: "
                "ComfyUI would unload the models it samples with. It runs once the %s ends.",
                name,
                filter_label,
                f"session {identifier}" if identifier else "a call with no editing session",
                filter_label,
            )

    def release(self) -> None:
        """Hands the held flags on to the prompt worker; the caller holds _WORK_CONDITION and no filter runs."""
        held, self.held = self.held, {}
        for name, data in held.items():
            self.set_flag_through(name, data)
        if held:
            logging.warning(
                "[lf-nodes] ComfyUI's %s (Unload models or Free memory) runs now: the editor's model filter ended.",
                " and ".join(sorted(held)),
            )


def _free_hold(queue: Any) -> _FreeHold:
    """The hold on ``queue``'s /free flags, wrapping its set_flag the first time (the caller holds _WORK_CONDITION)."""
    current = getattr(queue.set_flag, "__self__", None)
    if isinstance(current, _FreeHold):
        return current
    hold = _FreeHold(queue)
    queue.set_flag = hold.set_flag
    return hold


class EditingContextResumedError(RuntimeError):
    """Raised when editor work asks for a context whose paused graph has already resumed."""


class EditingContextBusyError(RuntimeError):
    """Raised when a model filter on a context that holds no paused graph would run beside a prompt."""

def register_editing_context(identifier: str, **context: Any) -> None:
    """
    Registers an editing context with the given identifier and any related values.

    Args:
        identifier (str): A unique string to identify the editing context.
        **context (Any): Arbitrary key/value pairs to associate with the context (e.g. model, sampler, prompts).

    Returns:
        None
    """
    if not identifier:
        return

    _EDITING_CONTEXTS[identifier] = context


def get_editing_context(identifier: str) -> Optional[Dict[str, Any]]:
    """
    Retrieves the editing context associated with a given identifier.

    Args:
        identifier (str): The unique identifier for the editing context.

    Returns:
        Optional[Dict[str, Any]]: The editing context dictionary if found, otherwise None.
    """
    if not identifier:
        return None

    return _EDITING_CONTEXTS.get(identifier)


def clear_editing_context(identifier: str) -> None:
    """
    Removes the editing context associated with the given identifier.

    Args:
        identifier (str): The unique identifier for the editing context to be cleared.

    Returns:
        None

    Notes:
        If the identifier is empty or None, the function does nothing.
        If the identifier does not exist in the editing contexts, no error is raised.
    """
    if not identifier:
        return

    _EDITING_CONTEXTS.pop(identifier, None)
    with _WORK_CONDITION:
        if not _WORK_IN_FLIGHT.get(identifier):
            _RESUMED_CONTEXTS.discard(identifier)


@contextmanager
def editing_context_work(
    identifier: str,
    *,
    detached_model_filter: Optional[str] = None,
    holder: str = "'Load and edit images'",
) -> Iterator[None]:
    """
    Marks editor work running on a context for as long as the block runs.

    Run it on the thread doing the work: a request handler cancelled by its client's disconnect
    does not stop a thread it started.

    Args:
        identifier (str): The editing context the work runs on ("" for a call with no session).
        detached_model_filter (Optional[str]): The filter, named as the refusal says it, when it samples with
            ComfyUI's models and no paused graph holds it (Load and edit images, or no session): it runs only while
            no prompt runs, waits or is on its way to the queue, and a prompt submitted while it runs is refused
            (refuse_prompt_beside_detached_model_work); ComfyUI's Unload models and Free memory wait until it ends
            (_FreeHold), and it is refused while one waits.
        holder (str): What holds no graph, as the refusal names it.

    Raises:
        EditingContextResumedError: If the context's paused graph has already resumed.
        EditingContextBusyError: If a detached model filter would run beside a prompt, or after an Unload models or
            Free memory the prompt worker has not run yet.
        PromptQueueUnreadableError: If a detached model filter cannot tell whether a prompt runs.
    """
    if identifier:
        with _WORK_CONDITION:
            if identifier in _RESUMED_CONTEXTS:
                raise EditingContextResumedError(
                    "The editing session already resumed its workflow; open the editor again on its next pause."
                )
            _WORK_IN_FLIGHT[identifier] = _WORK_IN_FLIGHT.get(identifier, 0) + 1
    token = object() if detached_model_filter else None
    hold: Optional[_FreeHold] = None
    try:
        if token is not None:
            queue = comfy_prompt_queue("set_flag", "get_flags")
            # Registered under the lock ComfyUI's on-prompt handler and the /free hold take: a prompt or a /free
            # from here on is refused or held there, and one before is seen here.
            with _WORK_CONDITION:
                hold = _free_hold(queue)
                freeing = sorted(FREE_FLAGS & (set(hold.held) | set(queue.get_flags(reset=False))))
                if freeing:
                    raise EditingContextBusyError(
                        f"{detached_model_filter} refused: ComfyUI's {' and '.join(freeing)} (Unload models or Free "
                        f"memory) has not run yet, and would unload the models {detached_model_filter} samples with. "
                        f"Run {detached_model_filter} again once it has."
                    )
                _DETACHED_MODEL_WORK[token] = (identifier, detached_model_filter)
                submitted = _LAST_SUBMISSION
            running, pending = prompt_queue_activity()
            age = None if submitted is None else time.monotonic() - submitted
            busy = None
            if running or pending:
                busy = f"ComfyUI has {running} running and {pending} queued"
            elif age is not None and age < SUBMISSION_WINDOW_SECONDS:
                busy = f"a prompt submitted {age:.0f} s ago may still be on its way to ComfyUI's queue"
            if busy:
                raise EditingContextBusyError(
                    f"{detached_model_filter} refused: {holder} holds no paused graph, so its "
                    f"{detached_model_filter} would sample beside ComfyUI's prompts, and {busy}. ComfyUI resets "
                    "shared model and GPU state after every node, which hangs a model call running beside it. Run "
                    f"{detached_model_filter} once the queue is empty, or edit in 'Images editing breakpoint', which "
                    "holds its graph while you edit."
                )
        yield
    finally:
        with _WORK_CONDITION:
            if token is not None:
                _DETACHED_MODEL_WORK.pop(token, None)
                if hold is not None and not _DETACHED_MODEL_WORK:
                    hold.release()
            if identifier:
                remaining = _WORK_IN_FLIGHT.get(identifier, 1) - 1
                if remaining > 0:
                    _WORK_IN_FLIGHT[identifier] = remaining
                else:
                    _WORK_IN_FLIGHT.pop(identifier, None)
                    if identifier not in _EDITING_CONTEXTS:
                        _RESUMED_CONTEXTS.discard(identifier)
            _WORK_CONDITION.notify_all()


def resume_editing_context(identifier: str, *, poll_interval: float = 0.5) -> None:
    """
    Refuses new editor work on a context, then waits for the work in flight to end.

    Call it before a paused graph moves on, so no editor model call runs beside the nodes after it.
    """
    if not identifier:
        return

    with _WORK_CONDITION:
        _RESUMED_CONTEXTS.add(identifier)
        if _WORK_IN_FLIGHT.get(identifier):
            logging.warning(
                "[lf-nodes] Editing session %s resumes once its %d running editor call(s) end.",
                identifier,
                _WORK_IN_FLIGHT[identifier],
            )
        while _WORK_IN_FLIGHT.get(identifier):
            _WORK_CONDITION.wait(poll_interval)


def refuse_prompt_beside_detached_model_work(json_data: Any) -> Any:
    """
    ComfyUI's on-prompt handler: refuses a prompt submitted while a detached model filter samples, saying why.

    ComfyUI logs and swallows a handler's error, so the refusal takes the prompt out of the submission, which
    ComfyUI answers with 400 "No prompt provided" and queues nothing; the log names the filter and its session.
    A prompt let through is remembered, as ComfyUI validates it before it reaches the queue.
    """
    global _LAST_SUBMISSION
    if not isinstance(json_data, dict) or "prompt" not in json_data:
        return json_data
    with _WORK_CONDITION:
        running = list(_DETACHED_MODEL_WORK.values())
        if not running:
            _LAST_SUBMISSION = time.monotonic()
            return json_data
    for identifier, filter_label in running:
        logging.warning(
            "[lf-nodes] A prompt was refused (ComfyUI answers it 'No prompt provided'): the editor's %s still "
            "samples with ComfyUI's models on %s, and ComfyUI resets shared model and GPU state after every node, "
            "which would hang it. Queue the prompt again once the %s ends.",
            filter_label,
            f"session {identifier}" if identifier else "a call with no editing session",
            filter_label,
        )
    return {key: value for key, value in json_data.items() if key != "prompt"}
