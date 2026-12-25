from collections.abc import Callable, Sequence
from typing import Any

from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX, INT_MAX, Input
from ...utils.helpers.logic import (
    normalize_input_list,
    normalize_json_input,
    normalize_list_to_value,
    randomize_from_history,
)
from ...utils.helpers.ui import create_history_node
from ...utils.node import lf_schema, tell, ui_widget

CATEGORY = f"{CATEGORY_PREFIX}/Primitives"

# region display_schema
def display_schema(node_id: str, display_name: str, *values: io.Input, outputs: Sequence[io.Output]) -> io.Schema:
    """A display's schema: what comes in over its links, the widget that shows it, and the end of a graph."""

    return lf_schema(node_id, display_name, CATEGORY, inputs=[*values, ui_widget(Input.LF_CODE, "")],
                     outputs=outputs, is_output_node=True)
# endregion

# region numbered
def numbered(values: list | None) -> Any:
    """What a display shows of what ``normalize_input_list`` made of its input: one value as it is, more as a numbered
    list, and an empty text for none."""

    if not values:
        return ""
    if len(values) == 1:
        return values[0]
    return "\n\n".join(f"{i+1}. {item}" for i, item in enumerate(values))
# endregion

# region display_value
def display_value(node: type[io.ComfyNode], value: Any) -> io.NodeOutput:
    """Show ``value`` as text on the node's widget, and pass it on as it came."""

    tell(node, {"value": str(numbered(normalize_input_list(value)))})
    return io.NodeOutput(value)
# endregion

# region history_schema
def history_schema(node_id: str, display_name: str, value: io.Input, *, outputs: Sequence[io.Output]) -> io.Schema:
    """The schema of a primitive with a history: its value, the settings of the history and the widget that holds it."""

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[
            value,
            io.Boolean.Input("enable_history", default=True,
                             tooltip="Enables history, saving the execution value and date of the widget."),
            io.Boolean.Input("randomize", default=False,
                             tooltip="Randomly selects a previously used value (must be present in the history list)."),
            io.Int.Input("seed", default=42, max=INT_MAX,
                         tooltip="Seed to control the randomness when 'randomize' is active."),
            ui_widget(Input.LF_HISTORY),
        ],
        outputs=outputs,
    )
# endregion

# region history_output
def history_output(node: type[io.ComfyNode], value: Any, enable_history: Any, randomize: Any, seed: Any,
                   ui_widget: Any, *, written: Callable[[Any], Any] = lambda value: value,
                   read: Callable[[Any], Any] = lambda picked: picked) -> io.NodeOutput:
    """``value``, or with ``randomize`` one picked from the history that ``ui_widget`` holds, alone and in a list.

    ``written`` says how the history spells a value, and ``read`` turns what is picked from it back into one.
    """

    value, enable_history, randomize, seed = map(normalize_list_to_value, (value, enable_history, randomize, seed))
    nodes: list[dict] = normalize_json_input(ui_widget).get("nodes", [])

    if enable_history:
        create_history_node(written(value), nodes)

    if randomize:
        value = read(randomize_from_history(nodes, seed))

    tell(node, {"dataset": {"nodes": nodes}})

    return io.NodeOutput(value, [value])
# endregion
