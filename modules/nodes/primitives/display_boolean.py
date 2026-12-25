from comfy_api.latest import io

from . import display_schema, display_value

# region LF_DisplayBoolean
class LF_DisplayBoolean(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return display_schema(
            "LF_DisplayBoolean", "Display boolean",
            io.Boolean.Input("boolean", default=False, force_input=True, tooltip="Boolean value."),
            outputs=[io.Boolean.Output(display_name="boolean", tooltip="Pass-through boolean value.")],
        )

    @classmethod
    def execute(cls, boolean, **_) -> io.NodeOutput:
        return display_value(cls, boolean)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DisplayBoolean": LF_DisplayBoolean,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DisplayBoolean": "Display boolean",
}
# endregion
