from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_DisplayJSON
class LF_DisplayJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_DisplayJSON", "Display JSON", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="JSON object to display."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="Pass-through JSON object."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, json_input, **_) -> io.NodeOutput:
        json_input = normalize_json_input(json_input)

        tell(cls, {"value": json_input})

        return io.NodeOutput(json_input, ui={"lf_output": [{"json": json_input}]})
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DisplayJSON": LF_DisplayJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DisplayJSON": "Display JSON",
}
# endregion
