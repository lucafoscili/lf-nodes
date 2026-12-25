from collections.abc import Sequence
from typing import Any

from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX, Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

CATEGORY = f"{CATEGORY_PREFIX}/Logic"

# region switch_schema
def switch_schema(node_id: str, display_name: str, kind: type[io.ComfyTypeIO], *, outputs: Sequence[io.Output],
                  **words: Any) -> io.Schema:
    """A switch's schema: two values of one ``kind``, the condition that picks one and the widget that shows it.

    ``words`` are what a node says of both values, as ``kind.Input`` takes them.
    """

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[
            kind.Input("on_true", tooltip="Value to return if the boolean condition is true.", **words),
            kind.Input("on_false", tooltip="Value to return if the boolean condition is false.", **words),
            io.Boolean.Input("boolean", default=False,
                             tooltip="Boolean condition to switch between 'on_true' and 'on_false' values."),
            ui_widget(Input.LF_PROGRESSBAR),
        ],
        outputs=outputs,
    )
# endregion

# region switched
def switched(node: type[io.ComfyNode], boolean: Any, on_true: Any, on_false: Any) -> Any:
    """The value the condition picks, and the node's widget told which way it went."""

    boolean = normalize_list_to_value(boolean)
    tell(node, {"bool": boolean})

    return on_true if boolean else on_false
# endregion

# region LazySwitch
class LazySwitch:
    """What a switch whose two values are ``lazy`` adds to its node: it asks only for the one it will give.

    It stands before ``io.ComfyNode`` among the bases, so that its ``check_lazy_status`` is the one ComfyUI finds.
    """

    @classmethod
    def check_lazy_status(cls, boolean, **_):
        return ["on_true"] if boolean else ["on_false"]
# endregion
