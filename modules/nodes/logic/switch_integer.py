from comfy_api.latest import io

from . import switch_schema, switched
from ...utils.constants import INT_MAX
from ...utils.helpers.logic import normalize_list_to_value

# region LF_SwitchInteger
class LF_SwitchInteger(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return switch_schema(
            "LF_SwitchInteger", "Switch Integer", io.Int, default=0, max=INT_MAX,
            outputs=[
                io.Int.Output(display_name="int", tooltip="Final output integer value."),
                io.Int.Output(display_name="int_list", tooltip="List of all output integer values (if any).",
                              is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, boolean, on_true, on_false, **_) -> io.NodeOutput:
        value = switched(cls, boolean, normalize_list_to_value(on_true), normalize_list_to_value(on_false))

        return io.NodeOutput(value, [value])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SwitchInteger": LF_SwitchInteger,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SwitchInteger": "Switch Integer",
}
# endregion
