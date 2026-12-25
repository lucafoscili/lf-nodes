from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_list
from ...utils.node import lf_schema, tell, ui_widget

# region LF_DisplayString
class LF_DisplayString(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_DisplayString", "Display string", CATEGORY,
            inputs=[
                io.String.Input("string", default="", force_input=True, tooltip="String value."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Pass-through string value."),
                io.String.Output(display_name="string_list", tooltip="Pass-through string value as a list.",
                                 is_output_list=True),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, string, **_) -> io.NodeOutput:
        display_string = normalize_input_list(string)

        if isinstance(display_string, list):
            if len(display_string) > 1:
                markdown_value = "\n\n".join(f"{i+1}. {item}" for i, item in enumerate(display_string))
            else:
                markdown_value = display_string[0]
        else:
            markdown_value = ""

        tell(cls, {"value": markdown_value})

        out_string = display_string[0] if isinstance(display_string, list) else display_string
        out_list = display_string if isinstance(display_string, list) else [display_string]

        return io.NodeOutput(out_string, out_list, ui={
            "lf_output": [{
                "string": out_string,
            }],
        })
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DisplayString": LF_DisplayString,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DisplayString": "Display string",
}
# endregion
