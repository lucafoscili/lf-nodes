#!/usr/bin/env python3
"""What every node promises the workflows people saved with it, and whether it still holds.

A saved workflow knows a node by its id, its inputs by name, its widgets by their order and its outputs by their place.
It counts on the defaults for whatever it does not say, and on the same result for the same inputs. So a change that
looks harmless here can break it on somebody else's machine, unseen. ``fixtures/promises`` holds one file a node:

``promise``    its inputs, widgets, outputs and the way ComfyUI runs it, as ComfyUI's own server reads them.
``runs``       known inputs and what they gave, on the processor, through ComfyUI's own executor.
``canonical``  what it gave in the checked-in workflow (``fixtures/E2E.json``), node by node.
``unheld``     why no run holds it, where none does: it needs a model, the network or a person.

    saved_workflows.py check [NODE ...]            read and run every node again; exits 1 when one moved
    saved_workflows.py check --against OLD [NODE ...]
                                                   the same runs on the code of a commit and on the files as they stand, here
                                                   and to the last digit: another machine's PyTorch rounds its own way
    saved_workflows.py record [NODE ...]           write down what the nodes promise and give now
    saved_workflows.py compare OLD [NEW]           each word the page is told that differs between two commits of
                                                   this repository, or one and the files as they stand

``record`` keeps the known inputs a node has already and only gives a new node its first ones. It needs a ComfyUI source
tree (``COMFYUI_PATH``, else the one this pack is installed in), its Python and no graphics card.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import math
import re
import subprocess
import sys
import tempfile
import time
import zlib
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import comfy_host  # noqa: E402


ROOT = comfy_host.ROOT
FIXTURES = ROOT / "scripts" / "quality" / "fixtures"
PROMISES = FIXTURES / "promises"
WORKFLOW = FIXTURES / "E2E.json"

# Where the checked-in workflow looks for its files, under ComfyUI's input folder, and what stands there. The pack's own
# files change with its releases, so one of each kind that never does stands in for them.
WORKFLOW_FILES = {
    "custom_nodes/lf-nodes/package.json": b'{"name": "a-pack", "version": "1.0.0", "scripts": {"test": "true"}, "files": ["one", "two"]}',
    "custom_nodes/lf-nodes/modules/nodes/seeds/sequential_seeds_generator.py":
        b"# region One\ndef one():\n    return 1\n# endregion\n\n# region Other\ndef other():\n    return 2\n# endregion\n",
    **{f"custom_nodes/lf-nodes/scripts/quality/fixtures/{folder.name}": folder for folder in FIXTURES.glob("titanic-*")},
    **{f"scripts/quality/fixtures/{folder.name}": folder for folder in FIXTURES.glob("titanic-*")},
    **{folder.name: folder for folder in FIXTURES.glob("titanic-*")},
}

LINKED = ("with settings in a list", "with a link to an input that is gone")  # the runs of Lock.linked
UNHELD = {
    "LF_ImagesEditingBreakpoint": "it waits for a person",
}

CELLS = 8  # an axis longer than this is kept as the means of this many stretches of it
LONG = 1200  # characters of a text or a document kept whole
NEAR = 5e-4  # an eighth of a grey level: how far a number may move and still be the same result
LISTED = "in a list"  # an input told as [LISTED, value] comes over a link that brings the value in a list


# What a node says --------------------------------------------------------------------------------------------------

def promise(host: comfy_host.Host, node_id: str, whole: bool = False) -> dict[str, Any]:
    """A node's word, in one shape for both APIs. ``whole`` adds what no saved workflow leans on, its tooltips."""

    told, cls = host.described(node_id), host.classes[node_id]
    new = host.is_new(node_id)
    hidden = told["input"].get("hidden", {})
    asks = {"fingerprint": ("IS_CHANGED", "fingerprint_inputs"), "validate": ("VALIDATE_INPUTS", "validate_inputs"),
            "lazy": ("check_lazy_status", "check_lazy_status")}
    said = {
        "name": told["display_name"],
        "category": told["category"],
        "inputs": [_input(host, name, spec, place, whole) for place in ("required", "optional")
                   for name, spec in told["input"].get(place, {}).items()],
        "outputs": [{"name": str(name), **_kind(host, kind), "list": bool(many)} for name, kind, many in zip(
            told["output_name"], told["output"], told["output_is_list"], strict=True)],
        "takes lists": bool(told["is_input_list"]),
        "ends a graph": bool(told["output_node"]),
        "runs once for each place": bool(getattr(cls, "NOT_IDEMPOTENT", False)) or "UNIQUE_ID" in hidden.values(),
        "asks": [name for name, (old, now) in asks.items()
                 if (host.overrides(cls, now) if new else hasattr(cls, old))],
    }
    if whole:
        said["output tooltips"] = [text or None for text in told["output_tooltips"] or [None] * len(said["outputs"])]
        said["description"] = told["description"] or ""
        said["marks"] = [mark for mark in ("deprecated", "experimental") if told[mark]]
    return said


def _kind(host: comfy_host.Host, kind: Any) -> dict[str, Any]:
    """A type as a word, and a list of choices where the type is one."""

    if isinstance(kind, (list, tuple)):
        return {"type": "COMBO", "choices": host.known_choices(kind)}
    return {"type": str(kind)}


def _input(host: comfy_host.Host, name: str, spec: Sequence, place: str, whole: bool) -> dict[str, Any]:
    options = {key: value for key, value in (dict(spec[1]) if len(spec) > 1 else {}).items() if value is not None}
    said = {"name": name, **_kind(host, spec[0]), "place": place}
    tooltip = options.pop("tooltip", None)
    if "options" in options:
        said["choices"] = host.known_choices(options.pop("options"))
    for unsaid in ("multiline", "multiselect"):  # the new API says no where the older one said nothing
        if options.get(unsaid) is False:
            del options[unsaid]
    return {**said, **options, **({"tooltip": tooltip} if whole and tooltip else {})}


def widgets(promised: dict[str, Any]) -> list[str]:
    """The inputs that a saved workflow holds as a widget's value, in their order: what a page can draw itself."""

    drawn = ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")
    return [one["name"] for one in promised["inputs"] if not one.get("forceInput")
            and (one["type"] in drawn or one["type"].startswith("LF_") and one["type"] not in ("LF_VN_GRAPH", "LF_VN_STATE"))]


# What a node gives -------------------------------------------------------------------------------------------------

TOKENS = (
    (re.compile(r"nonce=\w+"), "nonce=~"),
    (re.compile(r"\d{2}/\d{2}/\d{4}, \d{2}:\d{2}:\d{2}"), "~date~"),
    (re.compile(r"\d{4}-\d{2}-\d{2}(?:[T _]\d{2}[:-]\d{2}[:-]\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?"), "~date~"),
    (re.compile(r"(?<![0-9a-f])[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}(?![0-9a-f])"), "~id~"),
    (re.compile(r"0x[0-9A-Fa-f]{6,}"), "~address~"),
    (re.compile(r"(generated/v\d+/)[0-9a-f]{2}\b"), r"\1~"),  # a preview's folder is the start of its name
)
SUM = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")  # and its name the sum of its pixels
NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
PICTURE = re.compile(r"(data:image/(?:png|jpeg|webp|gif);[\w=;-]*base64,)([A-Za-z0-9+/]+={0,2})")


def kept(value: Any, base: Path) -> Any:
    """A result as JSON, small and without what differs from one run to the next: paths, dates, addresses."""

    import numpy
    import torch
    from PIL import Image

    if isinstance(value, Image.Image):
        value = numpy.asarray(value)
    if isinstance(value, numpy.ndarray) and value.dtype != object:
        value = torch.from_numpy(numpy.ascontiguousarray(value))
    if isinstance(value, torch.Tensor):
        shape = "x".join(map(str, value.shape))
        return {"~tensor": f"{str(value.dtype).removeprefix('torch.')} {shape}", **_cells(value.detach().cpu())}
    if isinstance(value, numpy.generic):
        value = value.item()
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, str):
        return _text(value, base)
    if isinstance(value, (dict, list, tuple)):
        said = ({str(_text(str(key), base)): kept(one, base) for key, one in value.items()} if isinstance(value, dict)
                else [kept(one, base) for one in value])
        whole = json.dumps(said, ensure_ascii=False)
        return said if len(whole) <= LONG or '"~tensor"' in whole else _text(whole, base)
    if isinstance(value, io.BytesIO):
        value = value.getvalue()
    if isinstance(value, bytes):
        return {"~bytes": len(value)}
    return {"~object": type(value).__name__}


def _shown(found: re.Match[str]) -> str:
    """A picture written out in a text, as its size and each channel's mean and spread: the next version of Pillow
    writes the same one in other bytes."""

    import numpy
    from PIL import Image

    with Image.open(io.BytesIO(base64.b64decode(found[2]))) as picture:
        pixels = numpy.atleast_3d(numpy.asarray(picture)) / 255
    said = " ".join(f"{one:.4f}" for one in (*pixels.mean((0, 1)), *pixels.std((0, 1))))
    return f"{found[1]}~{pixels.shape[1]}x{pixels.shape[0]} {said}~"


def _text(value: str, base: Path) -> Any:
    """A text whole, or a long one as its start, its length, a sum of its words and its numbers apart."""

    value = PICTURE.sub(_shown, value)
    for path, name in ((base, "~base~"), (ROOT, "~pack~")):
        for spelt in {str(path), path.as_posix(), str(path).replace("\\", "\\\\")}:
            value = value.replace(spelt, name)
    for pattern, name in TOKENS:
        value = pattern.sub(name, value)
    value = re.sub(r"(~(?:base|pack)~)([^\s\"']*)",
                   lambda found: found[1] + found[2].replace("\\\\", "/").replace("\\", "/"), value)
    if len(value) <= LONG:
        return value
    value = SUM.sub("~sum~", value)
    import torch

    numbers = [float(found) for found in NUMBER.findall(value)]
    return {"~text": value[:80], "~length": len(NUMBER.sub("#", value)),
            "~words": zlib.crc32(NUMBER.sub("#", value).encode()), "~numbers": len(numbers), **_cells(torch.tensor(numbers or [0.0], dtype=torch.float64))}


def _cells(value) -> dict[str, Any]:
    """An array as itself when it is small, else as the means of its cells, and of their squares, so that a change of
    one value in a cell shows whichever way it goes."""

    import torch

    cells = value.to(torch.float64)
    if all(size <= CELLS for size in cells.shape):
        return {"~cells": _packed(cells)}
    parts = [cells, cells.square()]
    for axis, size in enumerate(value.shape):
        if size > CELLS:
            stretch = (torch.arange(size) * CELLS) // size
            sizes = torch.bincount(stretch).view([-1 if at == axis else 1 for at in range(cells.dim())])
            parts = [torch.zeros(*part.shape[:axis], CELLS, *part.shape[axis + 1:], dtype=torch.float64)
                     .index_add_(axis, stretch, part) / sizes for part in parts]
    return {"~cells": _packed(parts[0]), "~power": _packed(parts[1])}


def _packed(cells) -> list:
    """An array as its lowest value, its highest and each one between them, sixteen bits each."""

    import numpy

    values = numpy.nan_to_num(cells.numpy(), nan=-1e9, posinf=1e9, neginf=-1e9)
    if not values.size:
        return [0, 0, ""]
    low, high = float(values.min()), float(values.max())
    steps = numpy.rint((values - low) / ((high - low) or 1) * 65535).astype("<u2")
    return [round(low, 6), round(high, 6), base64.b64encode(zlib.compress(steps.tobytes(), 9)).decode()]


def _unpacked(packed: Sequence):
    import numpy

    low, high, data = packed
    steps = numpy.frombuffer(zlib.decompress(base64.b64decode(data)) if data else b"", "<u2")
    return low + steps / 65535 * (high - low)


def numbered(result: Any) -> Any:
    """A result with each picture it names by its pixels told by its place among them: another machine rounds one pixel
    the other way and names it anew, yet two that are the same picture stay the same."""

    seen: dict[str, int] = {}
    return json.loads(SUM.sub(lambda found: f"~picture {seen.setdefault(found[0], len(seen) + 1)}~",
                              json.dumps(result, ensure_ascii=False)))


def folded(value: Any, at: str = "", seen: dict[str, str] | None = None) -> Any:
    """A result with each part that stands in it twice written once, and told by its place after that."""

    seen = {} if seen is None else seen
    if not isinstance(value, (dict, list)):
        return value
    spelt = json.dumps(value, sort_keys=True)
    if len(spelt) > 60:
        if spelt in seen:
            return {"~as": seen[spelt]}
        seen[spelt] = at
    if isinstance(value, dict):
        return {key: folded(one, f"{at}/{key}", seen) for key, one in value.items()}
    return [folded(one, f"{at}/{index}", seen) for index, one in enumerate(value)]


def unfolded(value: Any, whole: Any = None) -> Any:
    """``folded`` undone."""

    whole = value if whole is None else whole
    if isinstance(value, dict) and list(value) == ["~as"]:
        found = whole
        for step in value["~as"].split("/")[1:]:
            found = found[int(step) if isinstance(found, list) else step]
        return unfolded(found, whole)
    if isinstance(value, dict):
        return {key: unfolded(one, whole) for key, one in value.items()}
    if isinstance(value, list):
        return [unfolded(one, whole) for one in value]
    return value


def moved(was: Any, now: Any, at: str = "") -> Iterator[str]:
    """Where one result is not the other, near numbers counted as the same."""

    if isinstance(was, dict) and isinstance(now, dict):
        if "~cells" in was and "~cells" in now:
            yield from _array_moved(was, now, at)
            return
        for key in [*was, *(key for key in now if key not in was)]:
            if key not in now:
                yield f"{at}.{key} is gone"
            elif key not in was:
                yield f"{at}.{key} is new: {_short(now[key])}"
            else:
                yield from moved(was[key], now[key], f"{at}.{key}" if at else str(key))
    elif isinstance(was, list) and isinstance(now, list):
        if len(was) != len(now):
            yield f"{at} holds {len(now)}, not {len(was)}"
        for index, (one, other) in enumerate(zip(was, now)):
            yield from moved(one, other, f"{at}[{index}]")
    elif not _same(was, now):
        yield f"{at} was {_short(was)} and is {_short(now)}"


def _array_moved(was: dict, now: dict, at: str) -> Iterator[str]:
    import numpy

    for key in ("~tensor", "~text", "~length", "~words", "~numbers"):
        if was.get(key) != now.get(key):
            yield f"{at} was {was.get(key)} and is {now.get(key)}"
            return
    for key in ("~cells", "~power"):
        if key in was:
            before, after = _unpacked(was[key]), _unpacked(now[key])
            gap = numpy.abs(before - after)
            near = NEAR * max(1.0, *(abs(one) for one in was[key][:2]))
            if (gap > near).any():
                yield f"{at}: {(gap > near).mean():.0%} of its cells moved, by up to {gap.max():.4g}"
                return


def _same(was: Any, now: Any) -> bool:
    if isinstance(was, bool) or isinstance(now, bool):
        return was is now
    if isinstance(was, (int, float)) and isinstance(now, (int, float)):
        return math.isclose(was, now, rel_tol=NEAR, abs_tol=NEAR)
    if isinstance(was, str) and isinstance(now, str) and was != now and NUMBER.sub("#", was) == NUMBER.sub("#", now):
        return all(math.isclose(float(one), float(other), rel_tol=NEAR, abs_tol=NEAR)
                   for one, other in zip(NUMBER.findall(was), NUMBER.findall(now)))
    return was == now


def _short(value: Any) -> str:
    said = json.dumps(value, ensure_ascii=False)
    return said if len(said) <= 90 else f"{said[:87]}..."


# Known inputs ------------------------------------------------------------------------------------------------------

def known_inputs() -> dict[str, dict[str, list]]:
    """The pictures, masks, sounds and data a run can ask for, by type and by name."""

    import torch

    def picture(height, width, turn=0.0):
        down, across = torch.linspace(0, 1, height).view(-1, 1), torch.linspace(0, 1, width).view(1, -1)
        return torch.stack([across.expand(height, width), down.expand(height, width),
                            (across * 6 + down * 4 + turn) % 1.0], dim=-1).unsqueeze(0)

    def mask(height, width):
        held = torch.zeros(1, height, width)
        held[:, height // 4: 3 * height // 4, width // 4: 3 * width // 4] = 1.0
        return held

    def disc(frame):
        down, across = torch.meshgrid(torch.arange(24.0), torch.arange(32.0), indexing="ij")
        inside = (6.5 - ((down - 12) ** 2 + (across - 14 - 2 * frame) ** 2).sqrt()).clamp(0, 1).view(1, 24, 32, 1)
        return torch.cat([picture(24, 32) * inside + 0.5 * (1 - inside), inside], dim=-1)

    thirds = torch.stack([(torch.arange(32) * 3 // 32 == third).float().expand(24, 32) for third in range(3)])
    lut = [{"id": str(level), "cells": {name: {"value": value} for name, value in (
        ("intensity", level), ("red", min(255, level + 20)), ("green", level), ("blue", level * 7 // 8))}}
           for level in range(256)]
    hum = torch.sin(torch.arange(8000) / 16000 * 2 * math.pi * 220).view(1, 1, -1) * 0.5
    first, second = {"first": "one", "second": {"deep": 2}, "third": [1, 2, 3]}, {"first": "another"}
    return {
        "IMAGE": {"one": [picture(24, 32)], "a batch": [torch.cat([picture(24, 32), picture(24, 32, 0.5)])],
                  "two sizes": [picture(24, 32), picture(20, 16, 0.3)], "graded": [picture(24, 32) ** 0.8 * 0.9],
                  "a cut-out loop": [torch.cat([disc(frame) for frame in (0, 1, 2, 1)])]},
        "MASK": {"one": [mask(24, 32)], "a batch": [torch.cat([mask(24, 32), 1 - mask(24, 32)])],
                 "two sizes": [mask(24, 32), mask(20, 16)], "thirds": [thirds]},
        "AUDIO": {"one": [{"waveform": hum, "sample_rate": 16000}]},
        "JSON": {"one": [first], "two sizes": [first, second], "a lut": [{"Image #1": {"nodes": lut}}],
                 "three regions": [[{"id": name, "prompt": f"the {name}", "priority": priority}
                                    for name, priority in (("left", 1), ("middle", 2), ("right", 1))]]},
        "*": {"one": ["some words"]},
    }


def first_runs(promised: dict[str, Any], given: dict[str, dict[str, list]]) -> dict[str, dict[str, Any]]:
    """The known inputs a node starts with, from its own word: ``{name of the run: {input: value or [type, name]}}``."""

    def plain(one):
        if "default" in one:
            return one["default"]
        return {"INT": 0, "FLOAT": 0.0, "STRING": "", "BOOLEAN": False}.get(one["type"], (one.get("choices") or [None])[0])

    def turned(one):
        value = plain(one)
        if one["type"] == "BOOLEAN":
            return not value
        if one["type"] == "STRING":
            return value or "some words"
        if one["type"] == "COMBO":
            return (one.get("choices") or [value])[-1]
        if one["type"] in ("INT", "FLOAT"):
            step = 3 * (one.get("step") or (1 if one["type"] == "INT" else 0.1))
            up = value + step
            return round(up if up <= one.get("max", up) else max(value - step, one.get("min", value - step)), 6)
        return value

    held = [one["name"] for one in promised["inputs"] if one["name"] in widgets(promised)]

    def run(value_of, sockets, optional_too, wire="one"):
        said = {}
        for one in promised["inputs"]:
            required = one["place"] == "required"
            if one["name"] in held:
                if required or optional_too:
                    said[one["name"]] = value_of(one)
            elif one["type"] in given and (required or sockets):
                said[one["name"]] = [one["type"], wire if wire in given[one["type"]] else "one"]
        return said

    runs = {
        "as the page saves it": run(plain, sockets=False, optional_too=True),
        "with no more than it must have": run(plain, sockets=False, optional_too=False),
        "with every widget turned": run(turned, sockets=True, optional_too=True),
    }
    if any(one["type"] in ("IMAGE", "MASK", "JSON") and one["place"] == "required" for one in promised["inputs"]):
        runs["with a batch"] = run(plain, sockets=False, optional_too=True, wire="a batch")
        runs["with two sizes"] = run(plain, sockets=False, optional_too=True, wire="two sizes")
    told: dict[str, dict[str, Any]] = {}
    for name, inputs in runs.items():
        if inputs not in told.values():
            told[name] = inputs
    return told


def graph_of(node_id: str, inputs: dict[str, Any], given: dict[str, dict[str, list]]) -> dict[str, dict]:
    """The API graph of one run: the node as ``1``, and a node before it for each input that comes over a link."""

    graph: dict[str, dict] = {"1": {"class_type": node_id, "inputs": {}}}
    for name, value in inputs.items():
        if isinstance(value, list) and len(value) == 2 and value[0] == LISTED:
            graph[f"for {name}"] = {"class_type": "Listed", "inputs": {"held": json.dumps(value[1])}}
            value = [f"for {name}", 0]
        if isinstance(value, list) and len(value) == 2 and value[0] in given:
            graph[f"for {name}"] = {"class_type": f"Given {value[0]}", "inputs": {"named": value[1]}}
            value = [f"for {name}", 0]
        graph["1"]["inputs"][name] = value
    return graph


# The checked-in workflow -------------------------------------------------------------------------------------------

def upstream(workflow: dict[str, Any]) -> tuple[dict[str, dict], dict[str, set[str]]]:
    """(the API graph of a workflow as the page saved it, each node's ancestors), its reroutes and muted nodes left out."""

    nodes = {node["id"]: node for node in workflow["nodes"]}
    links = {link[0]: (link[1], link[2]) for link in workflow["links"]}

    def source(link):
        node, slot = links[link]
        while nodes[node]["type"].endswith("Reroute"):
            before = nodes[node]["inputs"][0].get("link")
            if before is None:
                return None
            node, slot = links[before]
        return [str(node), slot] if nodes[node].get("mode", 0) == 0 else None

    graph = {}
    for node_id, node in nodes.items():
        if node["type"].endswith("Reroute") or node.get("mode", 0) != 0:
            continue
        inputs = {name: re.sub("%date:[^%]*%", "2026-01-01", value) if isinstance(value, str) else value
                  for name, value in (node.get("widgets_values_named") or {}).items()}  # as the page sends them
        for one in node.get("inputs", ()):
            if one.get("link") is not None and (link := source(one["link"])):
                inputs[one["name"]] = link
        graph[str(node_id)] = {"class_type": node["type"], "inputs": inputs}
    before: dict[str, set[str]] = {}

    def ancestors(node_id):
        if node_id not in before:
            before[node_id] = set()
            for value in graph[node_id]["inputs"].values():
                if isinstance(value, list) and len(value) == 2 and value[0] in graph:
                    before[node_id] |= {value[0]} | ancestors(value[0])
        return before[node_id]
    for node_id in graph:
        ancestors(node_id)
    return graph, before


# The commands ------------------------------------------------------------------------------------------------------

class Lock:
    """The nodes of this tree beside their records."""

    def __init__(self, base: Path, pack: Path = ROOT):
        self.given = known_inputs()
        self.host = comfy_host.Host(base, self.given, pack=pack)
        self.workflow, self.ancestors = upstream(json.loads(WORKFLOW.read_text(encoding="utf-8")))

    def runs(self, node_id: str, runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """What a node gives for each of its known inputs."""

        gives = {}
        for name, inputs in runs.items():
            result = self.host.run(graph_of(node_id, inputs, self.given), ["1"])
            gives[name] = numbered(kept(result.get("1", result), self.host.base))
        return gives

    def canonical(self, node_ids: Sequence[str]) -> dict[str, Any]:
        """What the named nodes of the checked-in workflow give in it."""

        gives, asked = {}, list(node_ids)
        while asked:  # the last in the graph first: a run of it runs all before it too
            last = max(asked, key=lambda one: len(self.ancestors[one]))
            watched = [one for one in asked if one == last or one in self.ancestors[last]]
            result = self._part(last, watched)
            if "error" in result and len(watched) > 1:
                watched, result = [last], self._part(last, [last])
            for one in watched:
                gives[one] = numbered(kept(result.get(one, result), self.host.base))
                asked.remove(one)
        return gives

    def _part(self, last: str, watched: Sequence[str]) -> dict[str, Any]:
        graph = {one: self.workflow[one] for one in (*self.ancestors[last], last)}
        kinds = {one["class_type"] for one in graph.values()}
        if missing := kinds - set(self.host.nodes.NODE_CLASS_MAPPINGS):
            return {"error": f"this ComfyUI has no {', '.join(sorted(missing))}"}
        if never := kinds & set(UNHELD):
            return {"error": "; ".join(f"{kind} runs before it, and {UNHELD[kind]}" for kind in sorted(never))}
        return self.host.run(graph, watched, WORKFLOW_FILES)


    def linked(self, node_id: str, promised: dict[str, Any], known: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """What the links of older graphs bring beside the known inputs: a setting in a list, where the node takes it for
        that setting, and an input the node has no more."""

        if not known:
            return {}
        turned = "with every widget turned"
        base = known.get(turned) or next(iter(known.values()))
        plain = [one["name"] for one in promised["inputs"] if one["type"] in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")
                 and one["name"] in base and not isinstance(base[one["name"]], (list, dict))]
        runs = {name: {**base, name: [LISTED, base[name]]} for name in plain}
        gives = self.runs(node_id, {"": base, **runs})
        taken = [name for name in plain if "error" not in gives[name] and not any(moved(gives[""], gives[name]))]
        return {**({"with settings in a list": {**base, **{name: runs[name][name] for name in taken}}} if taken else {}),
                "with a link to an input that is gone": {**base, "an older input": ["*", "one"]}}


def recorded(node_id: str) -> dict[str, Any] | None:
    path = PROMISES / f"{node_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def record(lock: Lock, node_ids: Sequence[str]) -> None:
    """Write each node's file. A run that fails, or that gives something else the second time, is no promise."""

    places: dict[str, list[str]] = {}
    for place, node in lock.workflow.items():
        if node["class_type"] in node_ids and node["class_type"] not in UNHELD:
            places.setdefault(node["class_type"], []).append(place)
    asked = [place for some in places.values() for place in some]
    canonical = [lock.canonical(asked), lock.canonical(asked)]
    PROMISES.mkdir(parents=True, exist_ok=True)
    for node_id in node_ids:
        said, was = promise(lock.host, node_id), recorded(node_id) or {}
        known = {name: run["inputs"] for name, run in was.get("runs", {}).items()} or first_runs(said, lock.given)
        left = {}
        if node_id in UNHELD:
            runs, seen = {}, {}
        else:
            known = {**lock.linked(node_id, said, known), **known}
            known = dict(sorted(known.items(), key=lambda run: run[0] in LINKED))
            first, second = lock.runs(node_id, known), lock.runs(node_id, known)
            runs, seen = {}, {}
            for name, inputs in known.items():
                if why := _unsteady(first[name], second[name]):
                    left[name] = why
                else:
                    runs[name] = {"inputs": inputs, "gives": first[name]}
            for place in places.get(node_id, ()):
                if why := _unsteady(canonical[0][place], canonical[1][place]):
                    left[f"canonical {place}"] = why
                else:
                    seen[place] = canonical[0][place]
        held = {"promise": said, **({"runs": _once(runs)} if runs else {}),
                **({"canonical": {place: folded(one) for place, one in seen.items()}} if seen else {})}
        if not runs and not seen:
            held["unheld"] = UNHELD.get(node_id) or next(iter(left.values()), "nothing here can feed it")
        (PROMISES / f"{node_id}.json").write_text(_written(held), encoding="utf-8", newline="\n")
        print(f"{node_id}: {len(runs)} runs, {len(seen)} in the workflow"
              + "".join(f"\n    left out, {name}: {why}" for name, why in left.items()), flush=True)


def _once(runs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The runs, each that gives what an earlier one gave told by that one's name."""

    names: dict[str, str] = {}
    for name, run in runs.items():
        spelt = json.dumps(run["gives"], sort_keys=True)
        gives = names.setdefault(spelt, name)
        run["gives"] = folded(run["gives"]) if gives == name else gives
    return runs


def recorded_gives(runs: dict[str, dict[str, Any]], name: str) -> Any:
    """What a run gave when it was recorded."""

    gives = runs[name]["gives"]
    return recorded_gives(runs, gives) if isinstance(gives, str) else unfolded(gives)


def _unsteady(first: dict, second: dict) -> str | None:
    """Why a run is no promise, or None when it is one."""

    if "error" in first:
        return first["error"] if isinstance(first["error"], str) else first["error"]["~text"]
    return next((f"it differs from one run to the next: {where}" for where in moved(first, second)), None)


def _written(held: dict[str, Any]) -> str:
    """JSON with one input, one output and one run a line, so that a change reads as the line that changed."""

    def line(value):
        return json.dumps(value, ensure_ascii=False)
    said = dict(held["promise"])
    parts = ['{\n  "promise": {']
    rows = []
    for key, value in said.items():
        if key in ("inputs", "outputs") and value:
            rows.append(f"    {line(key)}: [\n" + ",\n".join(f"      {line(one)}" for one in value) + "\n    ]")
        else:
            rows.append(f"    {line(key)}: {line(value)}")
    parts.append(",\n".join(rows) + "\n  }")
    for key in ("runs", "canonical"):
        if key in held:
            parts.append(f",\n  {line(key)}: {{\n" + ",\n".join(
                f"    {line(name)}: {line(one)}" for name, one in held[key].items()) + "\n  }")
    if "unheld" in held:
        parts.append(f',\n  "unheld": {line(held["unheld"])}')
    return "\n".join(parts[:2]) + "".join(parts[2:]) + "\n}\n"


def promise_moved(was: dict[str, Any], now: dict[str, Any]) -> Iterator[str]:
    """What a saved workflow would find changed in a node, said as it would meet it."""

    def offers(one):
        choices = one.get("choices", ())
        return [choices] if isinstance(choices, str) else choices

    before, after = ({one["name"]: one for one in said["inputs"]} for said in (was, now))
    for name, one in before.items():
        if name not in after:
            yield f"input {name} is gone"
            continue
        other = after[name]
        if gone := [choice for choice in offers(one) if choice not in offers(other)]:
            yield f"input {name} no longer offers {', '.join(map(str, gone))}"
        elif one.get("choices") != other.get("choices"):
            yield f"input {name}: its choices are new or in another order"
        for key in [*one, *(key for key in other if key not in one)]:
            if key not in ("name", "choices") and one.get(key) != other.get(key):
                yield f"input {name}: its {key} was {_short(one.get(key))} and is {_short(other.get(key))}"
    for name, one in after.items():
        if name not in before:
            yield f"input {name} is new, {one['place']}"
    old, new = widgets(was), widgets(now)
    if [name for name in new if name in old] != [name for name in old if name in new] or new[:len(old)] != old:
        yield f"its widgets were saved as {', '.join(old)} and are read as {', '.join(new)}"
    for index, one in enumerate(was["outputs"]):
        if index >= len(now["outputs"]):
            yield f"output {index}, {one['name']}, is gone"
        elif one != (other := now["outputs"][index]):
            yield f"output {index} was {_short(one)} and is {_short(other)}"
    for one in now["outputs"][len(was["outputs"]):]:
        yield f"output {one['name']} is new"
    for key in [*was, *(key for key in now if key not in was)]:
        if key not in ("inputs", "outputs") and was.get(key) != now.get(key):
            yield f"{key} was {_short(was.get(key))} and is {_short(now.get(key))}"


def check(lock: Lock, node_ids: Sequence[str], everything: bool) -> int:
    """Print each word and each result that moved, and return how many nodes they belong to."""

    found: dict[str, list[str]] = {}
    held = {node_id: recorded(node_id) for node_id in node_ids}
    if everything:
        for path in sorted(PROMISES.glob("*.json")):
            if path.stem not in lock.host.classes:
                found[path.stem] = ["the node is gone: a workflow saved with it opens with a hole"]
    canonical = lock.canonical([place for was in held.values() if was for place in was.get("canonical", ())
                                if place in lock.workflow])
    for node_id, was in held.items():
        if was is None:
            found[node_id] = ["it has no record yet: run saved_workflows.py record " + node_id]
            continue
        said = list(promise_moved(was["promise"], promise(lock.host, node_id)))
        known = was.get("runs", {})
        gives = lock.runs(node_id, {name: run["inputs"] for name, run in known.items()})
        for name in known:
            said += [f"{name}: {where}" for where in moved(recorded_gives(known, name), gives[name])][:4]
        for place, one in was.get("canonical", {}).items():
            said += ([f"node {place} of the checked-in workflow is gone from it"] if place not in canonical else
                     [f"in the checked-in workflow, node {place}: {where}" for where in moved(unfolded(one), canonical[place])][:4])
        if said:
            found[node_id] = said
    for node_id, said in sorted(found.items()):
        print(f"{node_id}\n" + "\n".join(f"    {one}" for one in said))
    ran = sum(bool(was and (was.get("runs") or was.get("canonical"))) for was in held.values())
    print(f"{len(node_ids)} nodes read, {ran} of them run: "
          + (f"{len(found)} moved" if found else "each keeps its word"))
    return len(found)


def compare(old: str, new: str | None) -> int:
    """Print each word the page is told of a node that differs between two commits, and return how many nodes differ."""

    with tempfile.TemporaryDirectory(prefix="lf-nodes-compare-", ignore_cleanup_errors=True) as scratch:
        said = [_told(commit, Path(scratch) / side) for side, commit in (("old", old), ("new", new))]
    was, now = said
    for node_id in sorted(set(was) | set(now)):
        if node_id not in now:
            print(f"{node_id}\n    the node is gone")
        elif node_id not in was:
            print(f"{node_id}\n    the node is new")
        elif where := list(promise_moved(was[node_id], now[node_id])):
            print(f"{node_id}\n" + "\n".join(f"    {one}" for one in where))
    count = sum(was.get(node_id) != now.get(node_id) for node_id in set(was) | set(now))
    print(f"{len(was)} nodes at {old}, {len(now)} {f'at {new}' if new else 'here'}: {count} differ")
    return count


def against(old: str, node_ids: Sequence[str]) -> int:
    """Print each recorded run that gives something else on the files as they stand than on the code of a commit, both on
    this machine, and return how many nodes they belong to."""

    with tempfile.TemporaryDirectory(prefix="lf-nodes-against-", ignore_cleanup_errors=True) as scratch:
        was, now = (_told(commit, Path(scratch) / side, "_run", node_ids) for side, commit in (("old", old), ("new", None)))
    found = 0
    for node_id in sorted(set(was) & set(now)):
        if differs := [name for name in was[node_id] if was[node_id][name] != now[node_id].get(name)]:
            found += 1
            print(node_id)
            for name in differs:
                where = list(moved(was[node_id][name], now[node_id].get(name)))[:4]
                print("\n".join(f"    {name}: {one}" for one in where or ["by less than a record can tell"]))
    print(f"{sum(map(len, now.values()))} runs of {len(set(was) & set(now))} nodes, at {old} and here: {found} nodes differ")
    return found


def _told(commit: str | None, folder: Path, how: str = "_read", node_ids: Sequence[str] = ()) -> dict[str, Any]:
    """Every node's whole word at a commit, or in the files as they stand, read by a process of its own. ``_run`` gives
    what the nodes named give for their recorded inputs instead."""

    folder.mkdir()
    pack = ROOT
    if commit:
        pack = folder / "pack"
        pack.mkdir()
        packed = folder / "pack.zip"
        subprocess.run(["git", "archive", "--format=zip", f"--output={packed}", commit, "--", "__init__.py", "modules"],
                       cwd=ROOT, check=True)
        import zipfile

        with zipfile.ZipFile(packed) as held:
            held.extractall(pack)
    out = folder / "said.json"
    subprocess.run([sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), how, str(pack), str(out), *node_ids],
                   check=True)
    return json.loads(out.read_text(encoding="utf-8"))


def _run(pack: Path, out: Path, node_ids: Sequence[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="lf-nodes-run-", ignore_cleanup_errors=True) as base:
        lock = Lock(Path(base), pack)
        logging.disable(logging.CRITICAL)
        held = {node_id: recorded(node_id) or {} for node_id in node_ids or sorted(lock.host.classes) if node_id in lock.host.classes}
        gives = {node_id: lock.runs(node_id, {name: run["inputs"] for name, run in was.get("runs", {}).items()})
                 for node_id, was in held.items()}
        places = {place: node_id for node_id, was in held.items() for place in was.get("canonical", ()) if place in lock.workflow}
        for place, one in lock.canonical(list(places)).items():
            gives[places[place]][f"in the checked-in workflow, node {place}"] = one
        out.write_text(json.dumps({node_id: some for node_id, some in gives.items() if some}), encoding="utf-8")


def _read(pack: Path, out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="lf-nodes-read-", ignore_cleanup_errors=True) as base:
        host = comfy_host.Host(Path(base), pack=pack)
        for why in host.failed_imports:
            print(f"{pack}: {why}", file=sys.stderr)
        out.write_text(json.dumps({node_id: promise(host, node_id, whole=True) for node_id in sorted(host.classes)}),
                       encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "record"):
        commands.add_parser(name).add_argument("nodes", nargs="*", metavar="NODE")
    commands.choices["check"].add_argument("--against", metavar="OLD")
    versus = commands.add_parser("compare")
    versus.add_argument("old")
    versus.add_argument("new", nargs="?")
    for name in ("_read", "_run"):
        inner = commands.add_parser(name)
        inner.add_argument("pack", type=Path)
        inner.add_argument("out", type=Path)
        inner.add_argument("nodes", nargs="*")
    asked = parser.parse_args(argv)
    logging.basicConfig(level=logging.ERROR)
    if asked.command == "_read":
        _read(asked.pack, asked.out)
        return 0
    if asked.command == "_run":
        _run(asked.pack, asked.out, asked.nodes)
        return 0
    if asked.command == "check" and asked.against:
        return int(against(asked.against, asked.nodes) > 0)
    if asked.command == "compare":
        return int(compare(asked.old, asked.new) > 0)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="lf-nodes-lock-", ignore_cleanup_errors=True) as base:
        lock = Lock(Path(base))
        if lock.host.failed_imports:
            raise SystemExit("\n".join(lock.host.failed_imports))
        if unknown := [name for name in asked.nodes if name not in lock.host.classes]:
            raise SystemExit(f"No such node here: {', '.join(unknown)}")
        node_ids = asked.nodes or sorted(lock.host.classes)
        logging.disable(logging.CRITICAL)
        if asked.command == "record":
            record(lock, node_ids)
            found = 0
        else:
            found = check(lock, node_ids, everything=not asked.nodes)
    print(f"in {time.monotonic() - started:.0f} s")
    return int(found > 0)


if __name__ == "__main__":
    raise SystemExit(main())
