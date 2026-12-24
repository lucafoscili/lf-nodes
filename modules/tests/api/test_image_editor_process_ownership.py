from __future__ import annotations

import asyncio
import importlib
import json
import sys
import threading
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
from PIL import Image


class _Routes:
    def post(self, *_args, **_kwargs):
        return lambda function: function


class _Request:
    def __init__(self, form: dict[str, str]) -> None:
        self._form = form

    async def post(self) -> dict[str, str]:
        return self._form


class _PromptQueue:
    """ComfyUI's prompt queue as process-image reads it: the prompts running and those waiting, and the flags its
    ``/free`` route sets for the prompt worker (ComfyUI's execution.PromptQueue.set_flag and get_flags)."""

    def __init__(self) -> None:
        self.running: list = []
        self.pending: list = []
        self.flags: dict = {}

    def get_current_queue_volatile(self):
        return list(self.running), list(self.pending)

    def set_flag(self, name, data):
        self.flags[name] = data

    def get_flags(self, reset=True):
        if reset:
            taken, self.flags = self.flags, {}
            return taken
        return dict(self.flags)


@pytest.fixture
def image_api(monkeypatch: pytest.MonkeyPatch):
    server = types.ModuleType("server")
    on_prompt_handlers: list = []
    server.PromptServer = SimpleNamespace(
        instance=SimpleNamespace(
            routes=_Routes(),
            prompt_queue=_PromptQueue(),
            on_prompt_handlers=on_prompt_handlers,
            add_on_prompt_handler=on_prompt_handlers.append,
        )
    )
    monkeypatch.setitem(sys.modules, "server", server)

    # A prompt let through in an earlier test would count as on its way to the queue.
    context_module = importlib.import_module("modules.utils.helpers.editing.context")
    monkeypatch.setattr(context_module, "_LAST_SUBMISSION", None)
    previous = sys.modules.pop("modules.api.image", None)
    try:
        yield importlib.import_module("modules.api.image")
    finally:
        sys.modules.pop("modules.api.image", None)
        if previous is not None:
            sys.modules["modules.api.image"] = previous


def _process_form(
    context_id: str,
    *,
    caller_client_id: str | None,
) -> dict[str, str]:
    form = {
        "url": "/view?filename=source.png&type=temp",
        "type": "brightness",
        "context_id": context_id,
        "settings": json.dumps(
            {
                "context_id": context_id,
                "filename": "processed.png",
                "resource_type": "temp",
            }
        ),
    }
    if caller_client_id is not None:
        form["caller_client_id"] = caller_client_id
    return form


def _open_as_comfy_folder(image_api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every ComfyUI folder is ``tmp_path``, which LF Nodes may read and write (process-image refuses others)."""
    from modules.tests.path_roots import open_root

    monkeypatch.setattr(image_api, "get_comfy_dir", lambda _kind: str(tmp_path))
    open_root(monkeypatch, tmp_path)


def _configure_success_path(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    owner_client_id: str | None,
) -> tuple[str, list[tuple[str, tuple[int, ...]]]]:
    context_id = str(tmp_path / "463_context_edit_dataset.json")
    source = tmp_path / "source.png"
    Image.new("RGBA", (3, 2), (10, 20, 30, 64)).save(source)
    calls: list[tuple[str, tuple[int, ...]]] = []

    monkeypatch.setattr(
        image_api,
        "get_editing_context",
        lambda candidate: (
            {"owner_client_id": owner_client_id}
            if candidate == context_id
            else None
        ),
    )
    _open_as_comfy_folder(image_api, tmp_path, monkeypatch)
    monkeypatch.setattr(
        image_api,
        "resolve_url",
        lambda _url: ("source.png", "temp", ""),
    )

    def process_filter(filter_type, image, _settings):
        calls.append((filter_type, tuple(image.shape)))
        return image, {}

    monkeypatch.setattr(image_api, "process_filter", process_filter)
    return context_id, calls


def test_process_image_rejects_wrong_owner_before_filter_and_accepts_same_owner(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_success_path(
        image_api,
        tmp_path,
        monkeypatch,
        owner_client_id="client-a",
    )

    wrong = asyncio.run(
        image_api.process_image(
            _Request(_process_form(context_id, caller_client_id="client-b"))
        )
    )
    assert wrong.status == 403
    assert calls == []

    same = asyncio.run(
        image_api.process_image(
            _Request(_process_form(context_id, caller_client_id="client-a"))
        )
    )
    assert same.status == 200
    assert calls == [("brightness", (1, 2, 3, 4))]
    assert (tmp_path / "processed.png").is_file()


def test_process_image_ownerless_headless_context_requires_exact_registration(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_success_path(
        image_api,
        tmp_path,
        monkeypatch,
        owner_client_id=None,
    )

    response = asyncio.run(
        image_api.process_image(
            _Request(_process_form(context_id, caller_client_id=None))
        )
    )
    missing = asyncio.run(
        image_api.process_image(
            _Request(_process_form("missing-context", caller_client_id=None))
        )
    )

    assert response.status == 200
    assert missing.status == 404
    assert calls == [("brightness", (1, 2, 3, 4))]


def test_process_image_rejects_form_and_settings_context_mismatch(
    image_api,
) -> None:
    form = _process_form("settings-context", caller_client_id="client-a")
    form["context_id"] = "form-context"

    response = asyncio.run(image_api.process_image(_Request(form)))

    assert response.status == 400
    assert "mismatch" in response.text.lower()


def test_process_image_keeps_stateless_filters_context_free_but_not_inpaint(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.png"
    Image.new("RGB", (2, 2), (10, 20, 30)).save(source)
    calls: list[str] = []
    _open_as_comfy_folder(image_api, tmp_path, monkeypatch)
    monkeypatch.setattr(
        image_api,
        "resolve_url",
        lambda _url: ("source.png", "temp", ""),
    )
    monkeypatch.setattr(
        image_api,
        "process_filter",
        lambda filter_type, image, _settings: (calls.append(filter_type) or image, {}),
    )

    stateless = asyncio.run(
        image_api.process_image(
            _Request(
                {
                    "url": "/view?filename=source.png&type=temp",
                    "type": "brightness",
                    "settings": json.dumps(
                        {
                            "filename": "stateless.png",
                            "resource_type": "temp",
                        }
                    ),
                }
            )
        )
    )
    inpaint = asyncio.run(
        image_api.process_image(
            _Request(
                {
                    "url": "/view?filename=source.png&type=temp",
                    "type": "inpaint",
                    "settings": "{}",
                }
            )
        )
    )

    assert stateless.status == 200
    assert inpaint.status == 400
    assert calls == ["brightness"]


def test_image_loader_preserves_rgba_alpha(image_api, tmp_path: Path) -> None:
    source = tmp_path / "alpha.png"
    Image.new("RGBA", (2, 1), (0, 0, 0, 127)).save(source)

    tensor = image_api._load_image_tensor(str(source))

    assert tensor.shape == (1, 1, 2, 4)
    assert torch.allclose(
        tensor[..., 3],
        torch.full((1, 1, 2), 127 / 255.0),
    )


def _completed_session_dataset(context_id: str) -> dict:
    dataset = {
        "context_id": context_id,
        "nodes": [],
        "columns": [{"id": "status", "title": "completed"}],
    }
    Path(context_id).write_text(json.dumps(dataset), encoding="utf-8")
    return dataset


def test_breakpoint_resume_waits_for_the_editor_filter_still_running(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A paused graph resumes only once its editor's filter call has ended.

    ComfyUI's prompt worker resets shared model and GPU state after every node, so an
    inpaint left running on the endpoint's thread while the graph moves on has its
    buffers taken from under it (a GPU fault, then a hung server).
    """
    context_id, _calls = _configure_success_path(
        image_api,
        tmp_path,
        monkeypatch,
        owner_client_id=None,
    )
    filter_started = threading.Event()
    release_filter = threading.Event()

    def slow_filter(_filter_type, image, _settings):
        filter_started.set()
        assert release_filter.wait(10), "the test never released the filter"
        return image, {}

    monkeypatch.setattr(image_api, "process_filter", slow_filter)
    responses: list = []
    request = threading.Thread(
        target=lambda: responses.append(
            asyncio.run(
                image_api.process_image(
                    _Request(_process_form(context_id, caller_client_id=None))
                )
            )
        ),
        daemon=True,
    )
    request.start()
    assert filter_started.wait(10)

    session_module = importlib.import_module(
        "modules.utils.helpers.editing.sessions.session"
    )
    session = session_module.EditingSession(node_id="463")
    dataset = _completed_session_dataset(context_id)
    resumed = threading.Event()
    waiter = threading.Thread(
        target=lambda: (
            session.wait_for_completion(dataset, poll_interval=0.01),
            resumed.set(),
        ),
        daemon=True,
    )
    waiter.start()
    try:
        assert not resumed.wait(0.5), "the graph resumed while its filter still ran"
    finally:
        release_filter.set()
    assert resumed.wait(10)
    request.join(10)
    assert responses and responses[0].status == 200


def test_process_image_refuses_a_context_whose_graph_has_resumed(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_success_path(
        image_api,
        tmp_path,
        monkeypatch,
        owner_client_id=None,
    )
    session_module = importlib.import_module(
        "modules.utils.helpers.editing.sessions.session"
    )
    session = session_module.EditingSession(node_id="463")
    session.wait_for_completion(
        _completed_session_dataset(context_id), poll_interval=0.01
    )

    late = asyncio.run(
        image_api.process_image(
            _Request(_process_form(context_id, caller_client_id=None))
        )
    )

    assert late.status == 409
    assert "resumed" in late.text.lower()
    assert calls == []


# region a model filter beside a running prompt
def _configure_model_filter(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    holds_graph: bool,
) -> tuple[str, list[tuple[str, tuple[int, ...]]]]:
    """A context registered as the node registers it: ``holds_graph`` is the breakpoint's, not Load and edit's."""
    context_id, calls = _configure_success_path(
        image_api,
        tmp_path,
        monkeypatch,
        owner_client_id=None,
    )
    monkeypatch.setattr(
        image_api,
        "get_editing_context",
        lambda candidate: (
            {"owner_client_id": None, "holds_graph": holds_graph}
            if candidate == context_id
            else None
        ),
    )
    return context_id, calls


def _filter_form(context_id: str, filter_type: str) -> dict[str, str]:
    form = _process_form(context_id, caller_client_id=None)
    form["type"] = filter_type
    return form


def _queue(image_api) -> _PromptQueue:
    return image_api.PromptServer.instance.prompt_queue


@pytest.mark.parametrize("filter_type", ["inpaint", "outpaint"])
@pytest.mark.parametrize("running, pending", [(1, 0), (0, 2)])
def test_a_model_filter_on_load_and_edit_is_refused_by_name_while_a_prompt_runs(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    filter_type: str,
    running: int,
    pending: int,
) -> None:
    """Load and edit images returns at once: its editor's inpaint would sample beside a later prompt.

    ComfyUI 0.46 resets shared model and GPU state after every node, so a model call on another
    thread loses its buffers at the next node's end: a GPU fault, then a hung server (the 12:45 hang).
    """
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    _queue(image_api).running = ["prompt"] * running
    _queue(image_api).pending = ["prompt"] * pending

    refused = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, filter_type))))

    assert refused.status == 409
    assert filter_type in refused.text
    assert "Load and edit images" in refused.text
    assert f"{running} running and {pending} queued" in refused.text
    assert "Images editing breakpoint" in refused.text
    assert calls == []


def test_a_model_filter_on_load_and_edit_runs_once_the_queue_is_empty(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)

    response = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))

    assert response.status == 200
    assert calls == [("inpaint", (1, 2, 3, 4))]


def test_a_breakpoint_holding_its_graph_runs_its_model_filter_while_its_prompt_runs(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=True)
    _queue(image_api).running = ["its own prompt"]
    _queue(image_api).pending = ["the next"]

    response = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))

    assert response.status == 200
    assert calls == [("inpaint", (1, 2, 3, 4))]


def test_a_filter_without_a_model_on_load_and_edit_runs_while_a_prompt_runs(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    _queue(image_api).running = ["prompt"]

    response = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "brightness"))))

    assert response.status == 200
    assert calls == [("brightness", (1, 2, 3, 4))]


def test_a_model_filter_on_load_and_edit_is_refused_when_the_queue_cannot_be_read(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    monkeypatch.delattr(image_api.PromptServer.instance, "prompt_queue")

    refused = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))

    assert refused.status == 503
    assert "prompt queue" in refused.text
    assert calls == []


def test_a_prompt_submitted_beside_a_running_load_and_edit_model_filter_is_refused_and_said_by_name(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A prompt queued while the inpaint samples would hang it: ComfyUI's on-prompt handler takes its prompt away, so
    ComfyUI answers 400 and queues nothing, and the log names the filter and its session."""
    context_id, _calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    filter_started = threading.Event()
    release_filter = threading.Event()

    def slow_filter(_filter_type, image, _settings):
        filter_started.set()
        assert release_filter.wait(10), "the test never released the filter"
        return image, {}

    monkeypatch.setattr(image_api, "process_filter", slow_filter)
    responses: list = []
    request = threading.Thread(
        target=lambda: responses.append(
            asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))
        ),
        daemon=True,
    )
    request.start()
    assert filter_started.wait(10)
    handlers = image_api.PromptServer.instance.on_prompt_handlers
    assert handlers, "process-image registers no on-prompt handler"

    def submit() -> dict:
        submitted = {"prompt": {"1": {}}, "client_id": "a"}
        for handler in handlers:
            submitted = handler(submitted)
        return submitted

    with caplog.at_level("WARNING"):
        try:
            refused = submit()
        finally:
            release_filter.set()
    request.join(10)
    assert "prompt" not in refused
    warned = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert any("inpaint" in message and context_id in message and "refused" in message for message in warned), warned

    caplog.clear()
    with caplog.at_level("WARNING"):
        assert "prompt" in submit()
    assert not [record for record in caplog.records if record.levelname == "WARNING"]
    assert responses and responses[0].status == 200


def test_a_model_filter_on_load_and_edit_is_refused_while_a_submitted_prompt_is_on_its_way_to_the_queue(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ComfyUI validates a prompt between its on-prompt handlers and its queue: a prompt in that gap is in no queue
    yet, and still runs beside the filter."""
    # On a busy machine the request below can take longer than the window's ten seconds.
    monkeypatch.setattr(
        importlib.import_module("modules.utils.helpers.editing.context"), "SUBMISSION_WINDOW_SECONDS", 3600.0)
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    for handler in image_api.PromptServer.instance.on_prompt_handlers:
        handler({"prompt": {"1": {}}})

    refused = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))

    assert refused.status == 409
    assert "submitted" in refused.text
    assert calls == []


@pytest.mark.parametrize("model, status", [("RMBG-2.0", 409), ("u2net", 200)])
def test_a_background_remover_on_comfy_s_models_is_refused_without_a_session_while_a_prompt_runs(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    model: str,
    status: int,
) -> None:
    """RMBG-2.0 frees and loads through ComfyUI's model management; rembg's u2net runs on onnxruntime, outside it."""
    _context_id, calls = _configure_success_path(image_api, tmp_path, monkeypatch, owner_client_id=None)
    _queue(image_api).running = ["prompt"]
    form = {
        "url": "/view?filename=source.png&type=temp",
        "type": "background_remover",
        "settings": json.dumps({"model": model, "filename": "cut.png", "resource_type": "temp"}),
    }

    response = asyncio.run(image_api.process_image(_Request(form)))

    assert response.status == status
    if status == 409:
        assert "background_remover" in response.text and "RMBG-2.0" in response.text
        assert calls == []
    else:
        assert calls == [("background_remover", (1, 2, 3, 4))]


def _start_slow_model_filter(image_api, context_id: str, monkeypatch: pytest.MonkeyPatch):
    """A Load and edit inpaint left sampling until the test releases it: (started, release, responses, thread)."""
    started = threading.Event()
    release = threading.Event()
    seen_flags: list = []

    def slow_filter(_filter_type, image, _settings):
        started.set()
        assert release.wait(10), "the test never released the filter"
        # What ComfyUI's prompt worker would take the moment the filter still samples.
        seen_flags.append(_queue(image_api).get_flags(reset=False))
        return image, {}

    monkeypatch.setattr(image_api, "process_filter", slow_filter)
    responses: list = []
    thread = threading.Thread(
        target=lambda: responses.append(
            asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))
        ),
        daemon=True,
    )
    thread.start()
    assert started.wait(10)
    return release, responses, seen_flags, thread


@pytest.mark.parametrize("body", [{"unload_models": True}, {"free_memory": True}, {"unload_models": True, "free_memory": True}])
def test_unload_models_or_free_memory_beside_a_running_load_and_edit_model_filter_waits_for_it_and_says_so(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    body: dict,
) -> None:
    """ComfyUI's Unload models and Free memory (POST /free) set the prompt queue's flags and wake the prompt worker,
    which unloads every model and resets its state on its own thread: an inpaint sampling then loses its model.
    ComfyUI's /free has no handler to refuse it in, so the flags wait in LF Nodes until the filter ends."""
    context_id, _calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    release, responses, seen_flags, thread = _start_slow_model_filter(image_api, context_id, monkeypatch)
    queue = _queue(image_api)

    with caplog.at_level("WARNING"):
        try:
            # What ComfyUI's POST /free does with its body (server.py's post_free).
            for name, value in body.items():
                queue.set_flag(name, value)
            held = queue.get_flags(reset=False)
        finally:
            release.set()
    thread.join(10)

    assert held == {}, "the prompt worker would unload the inpaint's model under it"
    assert seen_flags == [{}]
    warned = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert any("inpaint" in message and context_id in message and "once" in message for message in warned), warned
    assert responses and responses[0].status == 200
    assert queue.get_flags() == body, "the held /free never reached the prompt worker"


def test_unload_models_with_no_model_filter_running_reaches_the_prompt_worker_at_once(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context_id, _calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))
    queue = _queue(image_api)

    queue.set_flag("unload_models", True)

    assert queue.get_flags() == {"unload_models": True}


def test_a_model_filter_on_load_and_edit_is_refused_while_a_free_waits_for_the_prompt_worker(
    image_api,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A /free the prompt worker has not taken yet unloads the models the inpaint is about to sample with."""
    context_id, calls = _configure_model_filter(image_api, tmp_path, monkeypatch, holds_graph=False)
    _queue(image_api).set_flag("free_memory", True)

    refused = asyncio.run(image_api.process_image(_Request(_filter_form(context_id, "inpaint"))))

    assert refused.status == 409
    assert "inpaint" in refused.text and "free" in refused.text.lower()
    assert calls == []
# endregion
