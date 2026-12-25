from comfy_api.latest import io

from . import LazySwitch, switch_schema, switched

# region LF_SwitchFloat
class LF_SwitchFloat(LazySwitch, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return switch_schema(
            "LF_SwitchFloat", "Switch Float", io.Float, lazy=True, default=0,
            outputs=[
                io.Float.Output(display_name="float", tooltip="Final output float value."),
                io.Float.Output(display_name="float_list", tooltip="List of all output float values (if any).",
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
    "LF_SwitchFloat": LF_SwitchFloat,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SwitchFloat": "Switch Float",
}
# endregion
