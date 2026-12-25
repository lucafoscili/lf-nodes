from comfy_api.latest import io

from . import CATEGORY
from ._documents import unwrap_object
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.node import JSON, lf_schema, show, ui_widget

# region LF_GetKeyFromJSONByIndex
class LF_GetKeyFromJSONByIndex(io.ComfyNode):
    """Select one key in object insertion order, without random selection."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_GetKeyFromJSONByIndex", "Get Key From JSON by Index", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="Object whose keys are read in insertion order."),
                io.Int.Input("index", default=0, min=0, max=INT_MAX,
                             tooltip="Zero-based key position: 0 selects the first key. Does not wrap."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="string",
                                 tooltip="Key at the requested zero-based position in JSON insertion order."),
            ],
        )

    @classmethod
    def execute(cls, json_input, index, **_) -> io.NodeOutput:
        target = unwrap_object(normalize_json_input(json_input))
        if not isinstance(target, dict) or not target:
            raise ValueError("Get Key From JSON by Index requires a nonempty JSON object.")
        if any(not isinstance(key, str) for key in target):
            raise ValueError("JSON object keys must be strings.")

        index = normalize_list_to_value(index)
        if isinstance(index, bool) or not isinstance(index, int):
            raise ValueError("Index must be a zero-based integer.")
        if not 0 <= index < len(target):
            raise ValueError(f"Index {index} is out of range for {len(target)} keys; use 0 to {len(target) - 1}.")

        key = list(target)[index]
        payload = {"value": f"## Selected key (index {index})\n{key}"}
        return io.NodeOutput(key, ui=show(cls, payload))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_GetKeyFromJSONByIndex": LF_GetKeyFromJSONByIndex,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_GetKeyFromJSONByIndex": "Get Key From JSON by Index",
}
# endregion
