from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input
from ...utils.node import JSON, lf_schema, tell

# region LF_WriteJSON
class LF_WriteJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_WriteJSON", "Write JSON", CATEGORY,
            inputs=[
                # Not ui_widget(): this one is the node's own input, required and with a tooltip.
                io.Custom(Input.LF_TEXTAREA).Input("ui_widget", tooltip="Write your JSON content here.",
                                                   extra_dict={"default": "{}"}),
            ],
            outputs=[
                JSON.Output(display_name="json", tooltip="Parsed JSON value authored in the textarea."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, ui_widget, **_) -> io.NodeOutput:
        ui_widget = normalize_json_input(ui_widget)

        tell(cls, {"value": ui_widget})

        return io.NodeOutput(ui_widget)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_WriteJSON": LF_WriteJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_WriteJSON": "Write JSON",
}
# endregion
