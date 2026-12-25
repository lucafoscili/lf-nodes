from comfy_api.latest import io

from . import LazySwitch, switch_schema, switched

# region LF_SwitchString
class LF_SwitchString(LazySwitch, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return switch_schema(
            "LF_SwitchString", "Switch String", io.String, lazy=True, multiline=True,
            outputs=[
                io.String.Output(display_name="string", tooltip="Final output string."),
                io.String.Output(display_name="string_list", tooltip="List of all output strings (if any).",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, boolean, on_true=None, on_false=None, **_) -> io.NodeOutput:
        value = switched(cls, boolean, on_true, on_false)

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
