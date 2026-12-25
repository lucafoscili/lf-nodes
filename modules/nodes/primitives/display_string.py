from comfy_api.latest import io

from . import display_schema, numbered
from ...utils.helpers.logic import normalize_input_list
from ...utils.node import tell

# region LF_DisplayString
class LF_DisplayString(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return display_schema(
            "LF_DisplayString", "Display string",
            io.String.Input("string", default="", force_input=True, tooltip="String value."),
            outputs=[
                io.String.Output(display_name="string", tooltip="Pass-through string value."),
                io.String.Output(display_name="string_list", tooltip="Pass-through string value as a list.",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, string, **_) -> io.NodeOutput:
        strings = normalize_input_list(string)

        tell(cls, {"value": numbered(strings)})

        out_string = strings[0] if strings else None
        out_list = strings or [None]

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
