"""What every LF node shares on ComfyUI's node API."""

from collections.abc import Sequence
from typing import Any

from comfy_api.latest import io

from .constants import Input
from .helpers.comfy.safe_send_sync import safe_send_sync

JSON = io.Custom(Input.JSON)  # the type 150 sockets of the pack carry; a rarer one is io.Custom(Input.TAGGER) in its node

# region lf_schema
def lf_schema(node_id: str, display_name: str, category: str, inputs: Sequence[io.Input], outputs: Sequence[io.Output],
              *, hidden: Sequence[io.Hidden] = (), **flags: Any) -> io.Schema:
    """A node's schema, with the id its widget is reached by.

    ComfyUI gives nodes that are alike one run between them, and only one of their widgets would hear of it.
    ``not_idempotent`` asks for a run in each place a node has in a graph.
    """

    return io.Schema(node_id=node_id, display_name=display_name, category=category, inputs=list(inputs),
                     outputs=list(outputs), hidden=[io.Hidden.unique_id, *hidden], not_idempotent=True, **flags)
# endregion

# region ui_widget
def ui_widget(kind: str, default: Any = None) -> io.Input:
    """The widget a node shows its result in. It is the last input, and a client without a page may leave it out."""

    return io.Custom(kind).Input("ui_widget", optional=True, extra_dict={"default": {} if default is None else default})
# endregion

# region show
def show(node: type[io.ComfyNode], payload: dict[str, Any]) -> dict[str, list]:
    """Send ``payload`` to the node's widget now, and return it as ComfyUI keeps it for the history."""

    event = node.SCHEMA.node_id.removeprefix("LF_").lower()
    safe_send_sync(event, payload, node.hidden.unique_id)
    return {"lf_output": [payload]}
# endregion
