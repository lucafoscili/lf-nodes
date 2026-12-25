"""What ComfyUI's start does not wait for: a walk of the preview cache, and the libraries few nodes want."""

from __future__ import annotations

import ast
import asyncio
import functools
import importlib
import os
import runpy
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import folder_paths
import pytest

from modules.tests.api.route_host import route_module  # noqa: F401 - a fixture
from modules.utils.constants import PREVIEW_CACHE_SUBDIR
from modules.utils.helpers.detection import rembg as rembg_module
from modules.utils.preview_cache import is_preview_link, preview_cache_base, preview_cache_folder

_ROOT = Path(__file__).resolve().parents[2]
_MODULES = _ROOT / "modules"

HEAVY = {"rembg", "pymatting", "numba", "librosa", "transformers", "diffusers", "pandas", "timm", "kornia"}
"""Packages that take from half a second to several to import: a module that wants one imports it where it uses it."""


# region Preview cache
LINK = f"{PREVIEW_CACHE_SUBDIR}/generated/v1/ab"


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """ComfyUI's input, output and temp folders, ``type``'s folder by name, and nothing in them."""
    host = SimpleNamespace(**{name: tmp_path / name for name in ("input", "output", "temp")})
    for name, path in vars(host).items():
        path.mkdir()
        monkeypatch.setattr(folder_paths, f"get_{name}_directory", lambda path=path: str(path))
    monkeypatch.setattr(folder_paths, "get_directory_by_type", lambda kind: str(getattr(host, kind)))
    return host


def _preview(base: Path) -> Path:
    path = base / LINK / "p.png"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"a preview")
    return path


def _start() -> None:
    assert runpy.run_path(str(_ROOT / "prestartup_script.py"))["PREVIEW_CACHE"] == PREVIEW_CACHE_SUBDIR


def test_an_older_cache_leaves_the_input_folder_before_comfyui_walks_it(folders) -> None:
    _preview(folders.input)
    (folders.input / "his").mkdir()

    _start()

    assert os.listdir(folders.input) == ["his"]
    assert (folders.output / LINK / "p.png").read_bytes() == b"a preview"
    assert preview_cache_folder() == str(folders.output / PREVIEW_CACHE_SUBDIR)
    _start()  # and the next start finds nothing to do
    assert (folders.output / LINK / "p.png").is_file()


def test_no_cache_yet_moves_nothing_and_begins_under_output(folders) -> None:
    _start()

    assert os.listdir(folders.input) == os.listdir(folders.output) == []
    assert preview_cache_base() == str(folders.output)


@pytest.mark.parametrize("why", ["another disk", "one there already"])
def test_a_cache_that_cannot_move_stays_in_use_where_it_is(folders, monkeypatch, caplog, why) -> None:
    kept = _preview(folders.input)
    if why == "another disk":
        def refuse(*_paths):
            raise OSError(17, "The system cannot move the file to a different disk drive")
        monkeypatch.setattr(os, "rename", refuse)
    else:
        (folders.output / PREVIEW_CACHE_SUBDIR).mkdir()

    _start()

    assert kept.is_file() and preview_cache_base() == str(folders.input)
    assert "slows ComfyUI's start" in caplog.text


@pytest.mark.parametrize(("storage_type", "subfolder", "leads"), [
    ("input", LINK, True), ("input", PREVIEW_CACHE_SUBDIR, True), ("input", LINK.replace("/", "\\"), True),
    ("input", f"his/{PREVIEW_CACHE_SUBDIR}", False), ("input", f"{PREVIEW_CACHE_SUBDIR}2", False),
    ("input", f"{PREVIEW_CACHE_SUBDIR}/../his", False), ("output", LINK, False), ("input", "", False),
    ("input", None, False), (None, LINK, False),
])
def test_only_an_input_link_into_the_cache_is_a_preview_link(storage_type, subfolder, leads) -> None:
    assert is_preview_link(storage_type, subfolder) is leads


@pytest.mark.parametrize("place", ["input", "output"])
def test_every_reader_opens_a_saved_link_wherever_the_cache_is(folders, place) -> None:
    from modules.utils.helpers.editing.sessions.session import EditingSession
    from modules.workflow_runner.services import history_cleanup, remix_inputs

    preview = _preview(getattr(folders, place))
    artifact = {"storage_type": "input", "subfolder": LINK, "filename": "p.png"}

    assert remix_inputs._artifact_path(artifact) == preview.resolve()
    assert history_cleanup._artifact_state(artifact, history_cleanup._artifact_roots()) == "exists"
    url = f"/view?filename=p.png&type=input&subfolder={LINK}"
    assert Path(EditingSession._resolve_image_path(None, url)) == preview.resolve()

    preview.unlink()
    assert remix_inputs._artifact_path(artifact) is None
    assert history_cleanup._artifact_state(artifact, history_cleanup._artifact_roots()) == "missing"


@pytest.mark.parametrize("place", ["input", "output"])
def test_comfyuis_view_serves_a_saved_link_with_all_it_does(folders, route_module, place) -> None:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    _preview(getattr(folders, place))
    asked = []

    async def view(request):  # as ComfyUI's: the type names a folder, the rest is its own business
        query = request.rel_url.query
        asked.append(dict(query))
        path = Path(folder_paths.get_directory_by_type(query["type"])) / query["subfolder"] / query["filename"]
        return web.FileResponse(path) if path.is_file() else web.Response(status=404)

    async def run():
        route_module("preview")
        app = web.Application(middlewares=sys.modules["server"].PromptServer.instance.app.middlewares)
        app.router.add_get("/view", view)
        app.router.add_get("/api/view", view)
        (folders.input / "his").mkdir()
        (folders.input / "his" / "p.png").write_bytes(b"his own")
        async with TestClient(TestServer(app)) as client:
            for path in ("/view", "/api/view"):
                link = {"filename": "p.png", "type": "input", "subfolder": LINK, "preview": "webp;90", "rand": "a b"}
                answer = await client.get(path, params=link)
                assert (answer.status, await answer.read()) == (200, b"a preview")
                assert asked[-1] == {**link, "type": place}
                answer = await client.get(path, params={"filename": "p.png", "type": "input", "subfolder": "his"})
                assert await answer.read() == b"his own"

    asyncio.run(run())
# endregion


# region Heavy imports
def _imported_at_load(tree: ast.Module) -> set[str]:
    """The packages importing a module imports: every import outside a function, a try's and a class's included."""
    found, pending = set(), list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
        pending += ast.iter_child_nodes(node)
    return found


def test_no_module_imports_a_heavy_package_at_the_start() -> None:
    waits = {}
    for path in sorted(_MODULES.rglob("*.py")):
        if "tests" not in path.relative_to(_MODULES).parts and not path.name.startswith("test_"):
            heavy = _imported_at_load(ast.parse(path.read_text(encoding="utf-8-sig"))) & HEAVY
            if heavy:
                waits[path.relative_to(_MODULES).as_posix()] = heavy

    assert waits == {}


def test_the_census_sees_an_import_wherever_the_start_meets_it() -> None:
    source = "try:\n import rembg\nexcept ImportError: pass\nclass A:\n from pandas import x\ndef f():\n import numba\n"
    assert _imported_at_load(ast.parse(source)) == {"rembg", "pandas"}
# endregion


# region Warm-up
def test_rembg_without_onnxruntime_is_an_error_a_node_can_show(monkeypatch) -> None:
    monkeypatch.delitem(sys.modules, "rembg", raising=False)
    real = importlib.__import__

    def leaves(name, *args, **kwargs):
        if name == "rembg":
            raise SystemExit(1)
        return real(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", leaves)
    with pytest.raises(ImportError, match="onnxruntime"):
        rembg_module.load_rembg()


def test_rembg_loads_in_a_thread_once_comfyui_is_up(monkeypatch) -> None:
    started = []
    monkeypatch.setattr(sys.modules["server"].PromptServer.instance, "app", SimpleNamespace(on_startup=started),
                        raising=False)
    monkeypatch.delitem(sys.modules, "modules.api.warm_up", raising=False)
    warm_up = importlib.import_module("modules.api.warm_up")
    loaded, by = threading.Event(), []
    monkeypatch.setattr(warm_up, "load_rembg", lambda: (by.append(threading.current_thread()), loaded.set()))
    monkeypatch.setattr(warm_up, "WARM_UP_DELAY", 0.05)
    assert len(started) == 1 and not by

    async def start():
        await started[0](None)
        assert not by, "the start waited for it"
        await asyncio.get_running_loop().run_in_executor(None, functools.partial(loaded.wait, 5))

    asyncio.run(start())
    assert by and by[0] is not threading.main_thread()
# endregion
