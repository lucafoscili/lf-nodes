"""A node run by a test as ComfyUI runs it, whichever of ComfyUI's two APIs it is written for."""

import asyncio
from typing import Any


def run_node(node: type, /, *, node_id: Any = "1", prompt: Any = None, extra_pnginfo: Any = None, **inputs: Any) -> Any:
    """What ``node`` returns for ``inputs``: its outputs as a tuple, or ``{"ui": ..., "result": outputs}``.

    The hidden values reach the node the way its API hands them over, so a test says what a node does and not how it is
    written. ``prompt`` is the hidden graph, but for a node with an input of that name.
    """

    from comfy_api.internal import _ComfyNodeInternal
    from comfy_api.latest import io

    offered = node.INPUT_TYPES()
    if any("prompt" in offered.get(kind, {}) for kind in ("required", "optional")):
        inputs, prompt = ({**inputs, "prompt": prompt} if prompt is not None else inputs), None

    if not issubclass(node, _ComfyNodeInternal):
        held = {"UNIQUE_ID": node_id, "PROMPT": prompt, "EXTRA_PNGINFO": extra_pnginfo}
        hidden = {name: held[kind] for name, kind in offered.get("hidden", {}).items()}
        return _finished(getattr(node(), node.FUNCTION)(**inputs, **hidden))
    node.GET_SCHEMA()  # ComfyUI has read it long before a node runs
    given = _finished(node.PREPARE_CLASS_CLONE({"hidden_inputs": {
        io.Hidden.unique_id: node_id, io.Hidden.prompt: prompt, io.Hidden.extra_pnginfo: extra_pnginfo,
    }}).execute(**inputs))
    if not isinstance(given, io.NodeOutput) or given.ui is None:
        return given.args if isinstance(given, io.NodeOutput) else given
    ui = given.ui if isinstance(given.ui, dict) else given.ui.as_dict()
    return {"ui": ui, "result": given.args}


def _finished(given: Any) -> Any:
    """What a node returned, awaited where it is async."""

    return asyncio.run(given) if asyncio.iscoroutine(given) else given
