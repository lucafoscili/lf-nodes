"""Shared doubles for the API route tests, imported by each: a ComfyUI host in a temp folder and a form request."""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest


class _Routes:
    def get(self, *_args, **_kwargs):
        return lambda function: function

    def post(self, *_args, **_kwargs):
        return lambda function: function


class FormRequest:
    """An aiohttp request whose form is ``form``."""

    def __init__(self, form: dict[str, str]) -> None:
        self._form = form

    async def post(self) -> dict[str, str]:
        return self._form


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """ComfyUI's input, output, temp, user and models folders under ``tmp_path/comfy`` (its base folder, with no
    roots file), no model kinds, and ``tmp_path/elsewhere``, which no root holds."""
    import folder_paths
    # The package re-exports the function under the module's name, so the module is taken from sys.modules.
    get_comfy_dir = importlib.import_module("modules.utils.helpers.comfy.get_comfy_dir")

    dirs = {name: tmp_path / "comfy" / name for name in ("input", "output", "temp", "user")}
    for path in dirs.values():
        path.mkdir(parents=True)
    for name in dirs:
        # get_comfy_dir holds folder_paths' functions by name, so both are pointed at the host.
        for owner in (folder_paths, get_comfy_dir):
            monkeypatch.setattr(owner, f"get_{name}_directory", lambda path=dirs[name]: str(path))
    models = tmp_path / "comfy" / "models"
    models.mkdir()
    monkeypatch.setattr(folder_paths, "models_dir", str(models), raising=False)
    monkeypatch.setattr(folder_paths, "base_path", str(tmp_path / "comfy"), raising=False)  # no lf_nodes_roots.txt
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {}, raising=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return dict(dirs, elsewhere=elsewhere)


@pytest.fixture
def route_module(monkeypatch: pytest.MonkeyPatch):
    """Import ``modules.api.<name>`` afresh with an inert PromptServer, restoring any earlier import after."""
    server = types.ModuleType("server")
    server.PromptServer = SimpleNamespace(
        instance=SimpleNamespace(routes=_Routes(), add_on_prompt_handler=lambda _handler: None,
                                 app=SimpleNamespace(middlewares=[], on_startup=[]))
    )
    monkeypatch.setitem(sys.modules, "server", server)
    imported: dict[str, object] = {}

    def load(name: str):
        qualified = f"modules.api.{name}"
        imported.setdefault(qualified, sys.modules.pop(qualified, None))
        return importlib.import_module(qualified)

    yield load
    for qualified, previous in imported.items():
        sys.modules.pop(qualified, None)
        if previous is not None:
            sys.modules[qualified] = previous
