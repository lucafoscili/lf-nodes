from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value, normalize_json_input, normalize_parallel_list
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_SetValueInJSON
class LF_SetValueInJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SetValueInJSON", "Set/Create a Value in a JSON Object", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="JSON Object."),
                io.String.Input("key", tooltip="Key to update or insert."),
                io.AnyType.Input("value", tooltip="Value to set."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="Updated JSON object."),
                JSON.Output(display_name="json_list",
                            tooltip="Updated JSON array/object collection on the published scalar JSON socket."),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, json_input, key, value, **_) -> io.NodeOutput:
        json_input = normalize_json_input(json_input)
        key = normalize_list_to_value(key)

        log = f"## Updated key\n{key}\n\n## Content:\n"

        if isinstance(json_input, list):
            values = normalize_parallel_list(value, len(json_input), "value")
            json_input = list(json_input)  # what came in is the giver's own result: only copies change
            for index, item in enumerate(json_input):
                v = values[index]
                if isinstance(item, dict):
                    json_input[index] = {**item, key: v}
                    log += f"\n[{index}]: {v}"
                elif isinstance(item, list):
                    json_input[index] = [{**one, key: v} if isinstance(one, dict) else one for one in item]
                    log += "".join(f"\n[{index}][{sub}]: {v}" for sub, one in enumerate(item) if isinstance(one, dict))
                else:
                    log += f"\n[{index}]: Could not update non-dict item."
        else:
            scalar_value = normalize_parallel_list(value, 1, "value")[0]
            json_input = {**json_input, key: scalar_value}
            log += f"\n{scalar_value}"

        tell(cls, {"value": log})

        s = json_input[0] if isinstance(json_input, list) and len(json_input) == 1 else json_input

        return io.NodeOutput(s, json_input)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SetValueInJSON": LF_SetValueInJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SetValueInJSON" : "Set/Create a Value in a JSON Object",
}
# endregion
