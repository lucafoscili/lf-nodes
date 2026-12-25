from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

# region LF_SwitchString
class LF_SwitchString(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SwitchString", "Switch String", CATEGORY,
            inputs=[
                io.String.Input("on_true", lazy=True, multiline=True,
                                tooltip="Value to return if the boolean condition is true."),
                io.String.Input("on_false", lazy=True, multiline=True,
                                tooltip="Value to return if the boolean condition is false."),
                io.Boolean.Input("boolean", default=False,
                                 tooltip="Boolean condition to switch between 'on_true' and 'on_false' values."),
                ui_widget(Input.LF_PROGRESSBAR),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Final output string."),
                io.String.Output(display_name="string_list", tooltip="List of all output strings (if any).",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def check_lazy_status(cls, boolean, **_):
        return ["on_true"] if boolean else ["on_false"]

    @classmethod
    def execute(cls, boolean, on_true=None, on_false=None, **_) -> io.NodeOutput:
        boolean = normalize_list_to_value(boolean)
        tell(cls, {"bool": boolean})

        value = on_true if boolean else on_false

        return io.NodeOutput(value, [value])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SwitchString": LF_SwitchString,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SwitchString": "Switch String",
}
# endregion
