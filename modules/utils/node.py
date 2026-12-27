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
def ui_widget(kind: str, default: Any = None, *, optional: bool = True, tooltip: str | None = None) -> io.Input:
    """The widget a node shows its result in. It is the last input, and a client without a page may leave it out, but for
    the few nodes that work on what the widget holds."""

    return io.Custom(kind).Input("ui_widget", optional=optional, tooltip=tooltip,
                                 extra_dict={"default": {} if default is None else default})
# endregion

# region advanced
def advanced(given: io.Input) -> io.Input:
    """``given`` among the settings the page folds away. ComfyUI's own word for it, ``advanced=True``, came in 0.10, and
    0.3.48, the oldest version the pack loads in, refuses it."""

    given.extra_dict = {**given.extra_dict, "advanced": True}
    return given
# endregion

# region choice_output
def choice_output(name: str, choices: list, **words: Any) -> io.Output:
    """An output that gives one of ``choices``, the very list a dropdown of the same kind offers.

    Core lets a link into an older dropdown only when both ends hold the same list, and ``io.Combo.Output`` says no more
    than "COMBO": the graphs that feed a sampler's name from one of ours would be refused.
    """

    return io.Custom(choices).Output(name, display_name=name, **words)
# endregion

# region tell
def tell(node: type[io.ComfyNode], payload: dict[str, Any]) -> None:
    """Send ``payload`` to the node's widget, by the event of its name: ``lf-foobar`` for ``LF_FooBar``."""

    safe_send_sync(node.SCHEMA.node_id.removeprefix("LF_").lower(), payload, node.hidden.unique_id)
# endregion

# region show
def show(node: type[io.ComfyNode], payload: dict[str, Any]) -> dict[str, list]:
    """``tell``, and the same payload as ComfyUI keeps it for the history."""

    tell(node, payload)
    return {"lf_output": [payload]}
# endregion
