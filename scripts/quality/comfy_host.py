#!/usr/bin/env python3
"""ComfyUI itself, on the processor, with this pack loaded the way ComfyUI loads it.

``Host`` imports the real ``nodes``, ``execution`` and ``comfy_api`` of a ComfyUI source tree, so a node written for
either API goes through the door every saved workflow goes through. Its base folder is an empty one of its own, and it
finds no network: no model, picture, setting or local service of the machine is reached. The server is a stand-in that
keeps what the nodes send to the page.

One process holds one ComfyUI and one copy of the pack. To read another tree, start another process.
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import importlib.util
import json
import logging
import os
import random
import shutil
import socket
import sys
import types
from collections.abc import Sequence
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
PACK = "lf_nodes_pack"
KEPT_SLOTS = 40

# The nodes ComfyUI brings beside its core that a graph here may hold; the rest of them want a model. In ComfyUI's own
# order: nodes_latent and nodes_post_processing import each other, and only the first can start.
EXTRAS = ("nodes_latent", "nodes_post_processing", "nodes_mask", "nodes_compositing", "nodes_images", "nodes_audio")


def comfyui_root() -> Path:
    """The ComfyUI source tree to run: ``COMFYUI_PATH``, else the one this pack is installed in."""

    found = Path(os.environ.get("COMFYUI_PATH") or ROOT.parents[1])
    if not (found / "comfy_execution").is_dir():
        raise SystemExit(f"{found} is no ComfyUI source tree: name one in COMFYUI_PATH.")
    return found


def _unplugged(host, *_args, **_kwargs):
    raise socket.gaierror(f"This ComfyUI has no network, and was asked for {host}.")


class _Routes:
    def __getattr__(self, _verb):
        return lambda *_args, **_kwargs: (lambda function: function)


def _same_chance() -> None:
    import numpy
    import torch

    random.seed(0)
    numpy.random.seed(0)
    torch.manual_seed(0)


class _PromptServer:
    """The page's side of a run: it keeps each event the nodes send.

    ComfyUI runs the ends of a graph in no fixed order, and tells the page of each node before it runs it: there every node
    is given the same chance, whatever ran before it.
    """

    def __init__(self):
        self.routes, self.events, self.sockets_metadata = _Routes(), [], {}
        self.client_id = self.last_node_id = self.last_prompt_id = None
        self.app = types.SimpleNamespace(middlewares=[], on_startup=[])

    def send_sync(self, event, data, sid=None):
        self.events.append((event, data))
        if event == "executing":
            _same_chance()

    def add_on_prompt_handler(self, _handler):
        """No prompt comes in over HTTP here."""

    def queue_updated(self):
        """Nobody watches the queue here."""


class _Any(str):
    """The wildcard type, as old packs spell it: it differs from no other."""

    def __ne__(self, _other):
        return False


def _giver(kind: str, values: dict[str, list], handed: list[tuple[str, list, list]]) -> type:
    """A node that hands a graph one of its known inputs over an ordinary link of type ``kind``.

    It hands out a copy, and ``handed`` keeps it beside the original: a node that writes into what it is given changes the
    result its giver has in ComfyUI's cache, for every other node that reads it.
    """

    def give(_self, named):
        given = copy.deepcopy(values[named])
        handed.append((f"{kind} {named}", values[named], given))
        return (given,)

    return type(f"Given_{kind}", (), {
        "INPUT_TYPES": classmethod(lambda cls: {"required": {"named": ("STRING", {})}}),
        "RETURN_TYPES": (_Any(kind),),
        "OUTPUT_IS_LIST": (True,),
        "FUNCTION": "give",
        "CATEGORY": "tests",
        "give": give,
    })


class _Listed:
    """A node that hands on one value in a list, as a node does whose output does not say that it is one."""

    INPUT_TYPES = classmethod(lambda cls: {"required": {"held": ("STRING", {})}})
    RETURN_TYPES = (_Any("*"),)
    FUNCTION, CATEGORY = "give", "tests"

    def give(self, held):
        return ([json.loads(held)],)


def alike(one: Any, other: Any) -> bool:
    """Whether two values are the same all the way down, arrays and all."""

    import torch

    if type(one) is not type(other):
        return False
    if isinstance(one, torch.Tensor):
        return one.shape == other.shape and torch.equal(one, other)
    if isinstance(one, dict):
        return list(one) == list(other) and all(alike(one[key], other[key]) for key in one)
    if isinstance(one, (list, tuple)):
        return len(one) == len(other) and all(map(alike, one, other))
    return one == other


class _Kept:
    """The end of a graph: it keeps every output of one node, each as the list ComfyUI carries it in."""

    values: dict[str, list[list]] = {}
    INPUT_IS_LIST = True
    OUTPUT_NODE = True
    RETURN_TYPES = ()
    FUNCTION = "keep"
    CATEGORY = "tests"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"node": ("STRING", {})},
                "optional": {f"slot_{index}": (_Any("*"), {}) for index in range(KEPT_SLOTS)}}

    def keep(self, node, **slots):
        _Kept.values[node[0]] = [slots[f"slot_{index}"] for index in range(len(slots))]
        return ()


class Host:
    """One ComfyUI with one tree of this pack in it.

    ``given`` names the inputs a graph can ask for by type and name: ``{"IMAGE": {"one picture": [tensor]}}``.
    """

    def __init__(self, base: Path, given: dict[str, dict[str, list]] | None = None, pack: Path = ROOT,
                 comfyui: Path | None = None):
        self.base, self.pack = Path(base).resolve(), Path(pack).resolve()
        self._empty()
        socket.getaddrinfo = _unplugged
        os.environ["HF_HUB_OFFLINE"] = "1"
        for variable in ("HF_HOME", "HF_HUB_CACHE", "TORCH_HOME", "U2NET_HOME"):  # where models of the machine wait
            os.environ[variable] = str(self.base / "models" / variable)
        self._import_comfyui(comfyui or comfyui_root())
        self.classes = self._import_pack()
        self.nodes.NODE_CLASS_MAPPINGS.update(self.classes)
        self.nodes.NODE_CLASS_MAPPINGS.update({"Kept": _Kept, "Listed": _Listed})
        self.handed: list[tuple[str, list, list]] = []
        for kind, values in (given or {}).items():
            self.nodes.NODE_CLASS_MAPPINGS[f"Given {kind}"] = _giver(kind, values, self.handed)

    def _empty(self) -> None:
        for name in ("models", "input", "output", "temp", "user", "custom_nodes"):
            shutil.rmtree(self.base / name, ignore_errors=True)
            (self.base / name).mkdir(parents=True)

    def _import_comfyui(self, comfyui: Path) -> None:
        sys.argv = ["main.py", "--cpu", "--base-directory", str(self.base), "--disable-all-custom-nodes",
                    "--disable-api-nodes"]
        sys.path.insert(0, str(comfyui))
        options = importlib.import_module("comfy.options")
        options.enable_args_parsing()
        server = types.ModuleType("server")
        server.PromptServer = type("PromptServer", (_PromptServer,), {})
        server.PromptServer.instance = self.page = server.PromptServer()
        sys.modules["server"] = server
        importlib.import_module("torch").set_num_threads(1)  # the same order of sums on every machine
        self.nodes = importlib.import_module("nodes")
        self.execution = importlib.import_module("execution")
        for name in EXTRAS:
            asyncio.run(self.nodes.load_custom_node(str(comfyui / "comfy_extras" / f"{name}.py"), module_parent="comfy_extras"))

    def _import_pack(self) -> dict[str, type]:
        """The pack's classes, its checkout's ``.env`` left unread: that is a machine's own configuration."""

        spec = importlib.util.spec_from_file_location(PACK, self.pack / "__init__.py",
                                                      submodule_search_locations=[str(self.pack)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[PACK] = module
        failed: list[str] = []
        listener = logging.Handler(logging.ERROR)
        listener.emit = lambda record: failed.append(record.getMessage())
        logging.getLogger(PACK).addHandler(listener)
        try:
            importlib.import_module(f"{PACK}.modules.utils.env").maybe_load_dotenv = lambda _path: None
        except ImportError:
            pass  # an older tree, from before the pack read one
        spec.loader.exec_module(module)
        self.failed_imports = failed
        self.names = dict(module.NODE_DISPLAY_NAME_MAPPINGS)
        return dict(module.NODE_CLASS_MAPPINGS)

    def is_new(self, node_id: str) -> bool:
        """Whether a node is written for ComfyUI's new API."""

        return issubclass(self.classes[node_id], self.execution._ComfyNodeInternal)

    def overrides(self, cls: type, name: str) -> bool:
        """Whether a node of the new API brings its own ``name`` rather than the one every node inherits."""

        return self.execution.first_real_override(cls, name) is not None

    def known_choices(self, choices: Sequence) -> list | str:
        """A combo's choices, or whose they are where ComfyUI owns the list and adds to it with each release."""

        sampler = importlib.import_module("comfy.samplers").KSampler
        for name, own in (("samplers", sampler.SAMPLERS), ("schedulers", sampler.SCHEDULERS)):
            if list(choices) == list(own):
                return f"ComfyUI's {name}"
        return list(choices)

    def described(self, node_id: str) -> dict[str, Any]:
        """What ComfyUI tells its page of a node (``/object_info``): the server's own words for either API."""

        cls = self.classes[node_id]
        if self.is_new(node_id):
            return cls.GET_NODE_INFO_V1()
        return {
            "input": cls.INPUT_TYPES(),
            "is_input_list": getattr(cls, "INPUT_IS_LIST", False),
            "output": cls.RETURN_TYPES,
            "output_is_list": getattr(cls, "OUTPUT_IS_LIST", [False] * len(cls.RETURN_TYPES)),
            "output_name": getattr(cls, "RETURN_NAMES", cls.RETURN_TYPES),
            "output_tooltips": getattr(cls, "OUTPUT_TOOLTIPS", None),
            "display_name": self.names.get(node_id, node_id),
            "description": getattr(cls, "DESCRIPTION", ""),
            "category": getattr(cls, "CATEGORY", "sd"),
            "output_node": getattr(cls, "OUTPUT_NODE", False) is True,
            "deprecated": bool(getattr(cls, "DEPRECATED", False)),
            "experimental": bool(getattr(cls, "EXPERIMENTAL", False)),
        }

    def run(self, graph: dict[str, dict], watched: Sequence[str], files: dict[str, Path | bytes] | None = None) -> dict[str, Any]:
        """What the ``watched`` nodes of a graph give, from a base folder holding ``files`` alone and a cold cache.

        Each gives its ``values``, one list an output, ``ui``, what the page keeps of it, and ``events``, what it sent
        while it ran, and ``writes into`` names the known inputs the graph changed. A graph that ComfyUI refuses, or a
        node that fails in it, gives its ``error`` alone.
        """

        self._empty()
        for name, source in (files or {}).items():
            target = self.base / "input" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(source, bytes):
                target.write_bytes(source)
            else:
                shutil.copytree(source, target)
        self.page.events.clear()
        self.handed.clear()
        _Kept.values = {}
        prompt = dict(graph)
        for node in watched:
            count = len(getattr(self.nodes.NODE_CLASS_MAPPINGS[graph[node]["class_type"]], "RETURN_TYPES", None) or ())
            if count > KEPT_SLOTS:
                raise ValueError(f"{graph[node]['class_type']} has {count} outputs, and only {KEPT_SLOTS} are kept.")
            prompt[f"kept {node}"] = {"class_type": "Kept", "inputs": {
                "node": node, **{f"slot_{index}": [node, index] for index in range(count)}}}
        valid, error, outputs, problems = asyncio.run(self.execution.validate_prompt("a run", prompt, None))
        if not valid or problems:
            said = [reason for node in problems.values() for reason in node["errors"]] or [error]
            return {"error": "; ".join(sorted(f"{one['message']}: {one['details']}" for one in said))}
        executor = self.execution.PromptExecutor(self.page, cache_type=self.execution.CacheType.CLASSIC,
                                                 cache_args={"lru": 0, "ram": 0, "ram_inactive": 0})
        run = executor.execute(prompt, "a run", {"client_id": "a page", "extra_pnginfo": {"workflow": {"nodes": []}}},
                               outputs)
        for event, data in self.page.events:
            if event == "execution_error":
                return {"error": f"{data['exception_type']}: {data['exception_message']}".strip()}
        changed = [name for name, original, given in self.handed if not alike(original, given)]
        return {node: {
            "values": _Kept.values.get(node),
            "ui": run.history_result["outputs"].get(node),
            "events": [[event, {key: value for key, value in data.items() if key != "node"}]
                       for event, data in self.page.events if event.startswith("lf-") and data.get("node") == node],
            **({"writes into": changed} if changed else {}),
        } for node in watched}
