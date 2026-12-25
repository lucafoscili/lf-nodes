from comfy_api.latest import io

from . import display_schema, display_value

# region LF_DisplayFloat
class LF_DisplayFloat(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return display_schema(
            "LF_DisplayFloat", "Display float",
            io.Float.Input("float", default=0, force_input=True, tooltip="Float value."),
            outputs=[io.Float.Output(display_name="float", tooltip="Pass-through float value.")],
        )

    @classmethod
    def execute(cls, float, **_) -> io.NodeOutput:
        return display_value(cls, float)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DisplayFloat": LF_DisplayFloat,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DisplayFloat": "Display float",
}
# endregion
