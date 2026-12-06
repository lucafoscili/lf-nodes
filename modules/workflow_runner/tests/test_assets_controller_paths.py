"""The runner's static routes serve only files inside their asset root."""

from __future__ import annotations

import sys
import types
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pytest


class _Routes:
    def __getattr__(self, _method):
        return lambda *_args, **_kwargs: (lambda function: function)


def _assets_controller():
    """The controller, imported under an inert PromptServer when no earlier test imported it: the controllers
    package registers its routes on import, and a suite run with modules/tests leaves ``instance`` None."""
    name = "modules.workflow_runner.controllers.assets_controller"
    if name in sys.modules:
        return sys.modules[name]
    server = sys.modules.get("server")
    inert = types.ModuleType("server")
    inert.PromptServer = SimpleNamespace(instance=SimpleNamespace(routes=_Routes()))
    sys.modules["server"] = inert
    try:
        return import_module(name)
    finally:
        if server is not None:
            sys.modules["server"] = server
        else:
            sys.modules.pop("server", None)


assets_controller = _assets_controller()


def _serve(root: Path, raw_path: str):
    request = SimpleNamespace(match_info={"path": raw_path}, path=f"/static/{raw_path}")
    return assets_controller._serve_static(request, roots=(root,), log_errors=False)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "deploy"
    (root / "js").mkdir(parents=True)
    (root / "js" / "app.js").write_text("ok", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    return root


def test_a_file_inside_the_root_is_served(root: Path) -> None:
    response = _serve(root, "js/app.js")

    assert response.status == 200
    assert Path(response._path) == root / "js" / "app.js"


@pytest.mark.parametrize("raw_path", ["C:/Windows/win.ini", "js/C:secret.txt", "C:secret.txt", "js/../../secret.txt"])
def test_a_drive_or_climbing_segment_is_refused(root: Path, raw_path: str) -> None:
    assert assets_controller._sanitize_rel_path(raw_path) is None
    assert _serve(root, raw_path).status == 400


def test_a_link_inside_the_root_leading_out_is_not_served(root: Path) -> None:
    from modules.tests.path_roots import link_folder

    private = root.parent / "private"
    private.mkdir()
    (private / "secret.txt").write_text("secret", encoding="utf-8")
    link_folder(root / "js" / "leak", private)

    assert _serve(root, "js/leak/secret.txt").status == 404
