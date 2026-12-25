from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.node import JSON, lf_schema, show, ui_widget

# region LF_StringToJSON
class LF_StringToJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_StringToJSON", "Convert string to JSON", CATEGORY,
            inputs=[
                io.String.Input("string", default="{}", multiline=True, tooltip="Stringified JSON"),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="Parsed JSON value."),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, string, **_) -> io.NodeOutput:
        json_data = normalize_json_input(string)
        display_value = normalize_list_to_value(string)
        if not isinstance(display_value, str):
            display_value = str(display_value or "")

        return io.NodeOutput(json_data, ui=show(cls, {"value": display_value}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_StringToJSON": LF_StringToJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_StringToJSON": "Convert string to JSON",
}
# endregion
