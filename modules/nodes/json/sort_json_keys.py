from comfy_api.latest import io

from . import CATEGORY
from ._documents import reorder_keys
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value, normalize_json_input
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_SortJSONKeys
class LF_SortJSONKeys(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SortJSONKeys", "Sort JSON keys", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="Input JSON object."),
                io.Boolean.Input("ascending", default=True, tooltip="Sort ascending (True) or descending (False)."),
                io.Boolean.Input("mutate_source", default=False,
                                 tooltip="Sorts the input JSON in place without creating a new dictionary as a copy."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="JSON value with object keys sorted."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, json_input, ascending, mutate_source, **_) -> io.NodeOutput:
        ascending = normalize_list_to_value(ascending)

        sorted_json = reorder_keys(normalize_json_input(json_input), lambda keys: keys.sort(reverse=not ascending),
                                   in_place=normalize_list_to_value(mutate_source))

        tell(cls, {"value": sorted_json})

        return io.NodeOutput(sorted_json)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SortJSONKeys": LF_SortJSONKeys,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SortJSONKeys": "Sort JSON keys",
}
# endregion
