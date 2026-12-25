import random

from comfy_api.latest import io

from . import CATEGORY
from ._documents import reorder_keys
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.logic import normalize_list_to_value, normalize_json_input
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_ShuffleJSONKeys
class LF_ShuffleJSONKeys(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ShuffleJSONKeys", "Shuffle JSON keys", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="Input JSON object."),
                io.Boolean.Input("mutate_source", default=False,
                                 tooltip="Shuffles the input JSON in place without creating a new dictionary as a copy."),
                io.Int.Input("seed", default=0, min=0, max=INT_MAX, tooltip="Seed for the random shuffle."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="JSON value with object keys shuffled."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, json_input, mutate_source, seed, **_) -> io.NodeOutput:
        random.seed(normalize_list_to_value(seed))

        shuffled_json = reorder_keys(normalize_json_input(json_input), random.shuffle,
                                     in_place=normalize_list_to_value(mutate_source))

        tell(cls, {"value": shuffled_json})

        return io.NodeOutput(shuffled_json)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ShuffleJSONKeys": LF_ShuffleJSONKeys,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ShuffleJSONKeys": "Shuffle JSON keys",
}
# endregion
