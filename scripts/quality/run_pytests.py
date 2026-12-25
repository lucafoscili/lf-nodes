#!/usr/bin/env python3
"""Run LF's CPU contract tests without importing Comfy's optional GPU stack.

Pytest may import the repository package before a nested ``conftest.py`` can
install host doubles. On Windows that can eagerly load incompatible xformers or
flash-attn DLLs even when every selected test is CPU-only. This bootstrap owns
that pre-collection boundary and then forwards all arguments to pytest.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[2]


class _Routes:
    def get(self, _path):
        return lambda function: function

    def post(self, _path):
        return lambda function: function


def _install_host_stubs() -> None:
    root_init = types.ModuleType("__init__")
    root_init.__file__ = str(ROOT / "__init__.py")
    root_init.__lf_nodes_test_stub__ = True
    sys.modules["__init__"] = root_init

    server = types.ModuleType("server")
    server.__lf_nodes_test_stub__ = True
    server.PromptServer = SimpleNamespace(
        instance=SimpleNamespace(
            routes=_Routes(),
            app=SimpleNamespace(middlewares=[], on_startup=[]),
            send_sync=lambda *_args, **_kwargs: None,
            add_on_prompt_handler=lambda _handler: None,
        )
    )
    sys.modules["server"] = server

    nodes = types.ModuleType("nodes")
    nodes.__lf_nodes_test_stub__ = True
    sys.modules["nodes"] = nodes

    # Runner submission tests import this host boundary at collection time too.
    # Never import Core's GPU execution stack or silently pretend validation ran.
    execution = types.ModuleType("execution")
    execution.__lf_nodes_test_stub__ = True

    async def _unspecified_prompt_validation(*_args, **_kwargs):
        raise AssertionError("CPU tests must explicitly mock execution.validate_prompt")

    execution.validate_prompt = _unspecified_prompt_validation
    sys.modules["execution"] = execution

    comfy = types.ModuleType("comfy")
    comfy.__path__ = []
    comfy.__lf_nodes_test_stub__ = True
    sys.modules["comfy"] = comfy

    sample = types.ModuleType("comfy.sample")
    samplers = types.ModuleType("comfy.samplers")
    samplers.KSampler = type(
        "KSampler",
        (),
        {"SAMPLERS": [], "SCHEDULERS": []},
    )
    sd = types.ModuleType("comfy.sd")
    utils = types.ModuleType("comfy.utils")
    model_management = types.ModuleType("comfy.model_management")
    # A long node's run steps ComfyUI's progress bar and hears its interrupt (ProgressSteps): an inert bar and a run
    # never interrupted, which a test replaces to watch either.
    utils.ProgressBar = type("ProgressBar", (), {
        "__init__": lambda self, total, node_id=None: setattr(self, "total", total),
        "update": lambda self, value: None,
        "update_absolute": lambda self, value, total=None, preview=None: None,
    })
    model_management.InterruptProcessingException = type("InterruptProcessingException", (BaseException,), {})
    model_management.processing_interrupted = lambda: False
    model_management.throw_exception_if_processing_interrupted = lambda: None
    for name, module in {
        "sample": sample,
        "samplers": samplers,
        "sd": sd,
        "utils": utils,
        "model_management": model_management,
        "audio": types.ModuleType("comfy.audio"),
        "memory_management": types.ModuleType("comfy.memory_management"),
    }.items():
        setattr(comfy, name, module)
        sys.modules[f"comfy.{name}"] = module

    host_root = Path(tempfile.gettempdir()) / "lf_nodes_pytest_host"
    folder_paths = types.ModuleType("folder_paths")
    folder_paths.__lf_nodes_test_stub__ = True
    folder_paths.base_path = str(host_root)  # where lf_nodes_roots.txt would live; the suite's host has none
    folder_paths.models_dir = str(host_root / "models")
    folder_paths.get_input_directory = lambda: str(host_root / "input")
    folder_paths.get_output_directory = lambda: str(host_root / "output")
    folder_paths.get_temp_directory = lambda: str(host_root / "temp")
    folder_paths.get_user_directory = lambda: str(host_root / "user")
    folder_paths.get_directory_by_type = lambda _kind: None
    folder_paths.get_filename_list = lambda _kind: []
    folder_paths.folder_names_and_paths = {}
    folder_paths.get_folder_paths = lambda _kind: []
    folder_paths.get_full_path = lambda _kind, _name: None

    def _missing_model(kind, name):
        raise FileNotFoundError(f"No test {kind} resource named {name!r}.")

    folder_paths.get_full_path_or_raise = _missing_model
    folder_paths.get_save_image_path = lambda filename_prefix, *_args, **_kwargs: (
        str(host_root / "output"),
        filename_prefix,
        1,
        "",
        filename_prefix,
    )
    sys.modules["folder_paths"] = folder_paths


def _install_comfy_api() -> None:
    """ComfyUI's own node API, the real one: no node written for it can be defined without it.

    It comes from a ComfyUI source tree, ``COMFYUI_PATH`` or the one this pack is installed in. Its two folders are
    packages of their own here and three small modules are loaded by their files: the tree never enters ``sys.path``,
    so Core's GPU stack stays out as before.
    """

    comfyui = Path(os.environ.get("COMFYUI_PATH") or ROOT.parents[1])
    if not (comfyui / "comfy_api" / "latest").is_dir():
        raise SystemExit(f"{comfyui} is no ComfyUI source tree, and LF's nodes are written for its API: "
                         "name one in COMFYUI_PATH.")
    for name in ("comfy_api", "comfy_execution"):
        package = types.ModuleType(name)
        package.__path__ = [str(comfyui / name)]
        sys.modules[name] = package
    if "comfy_aimdo" in sys.modules or importlib.util.find_spec("comfy_aimdo") is None:  # the video type's, for a GPU
        aimdo = sys.modules["comfy_aimdo"] = types.ModuleType("comfy_aimdo")
        aimdo.__path__ = []
        for name in ("host_buffer", "torch"):
            part = sys.modules[f"comfy_aimdo.{name}"] = types.ModuleType(f"comfy_aimdo.{name}")
            setattr(aimdo, name, part)
        aimdo.host_buffer.HostBuffer = object  # it makes a class of its own from this one as it loads
    for name in ("protocol", "comfy.options", "comfy.cli_args"):  # its command line's defaults, as this release has them
        spec = importlib.util.spec_from_file_location(name, comfyui / f"{name.replace('.', '/')}.py")
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
        if name.startswith("comfy."):
            setattr(sys.modules["comfy"], name.removeprefix("comfy."), sys.modules[name])


def _keep_out_the_machines_configuration() -> None:
    """The suite runs on its own configuration: a checkout's ``.env`` names a workstation's run gate, extra workflow
    roots and secrets, which would hold every submission test's run and load another project's workflows."""

    from modules.utils import env

    env.maybe_load_dotenv = lambda _path: None


def main() -> int:
    sys.path.insert(0, str(ROOT))
    _install_host_stubs()
    _install_comfy_api()
    _keep_out_the_machines_configuration()

    import pytest

    forwarded = sys.argv[1:]
    if "-c" in forwarded or any(
        argument == "--rootdir" or argument.startswith("--rootdir=")
        for argument in forwarded
    ):
        raise SystemExit(
            "run_pytests.py owns pytest config/rootdir to keep Comfy host code "
            "outside the CPU test boundary"
        )

    return int(
        pytest.main(
            [
                "-c",
                str(ROOT / "pyproject.toml"),
                "--rootdir",
                str(ROOT),
                *forwarded,
            ]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
