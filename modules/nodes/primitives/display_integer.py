from comfy_api.latest import io

from . import display_schema, display_value

# region LF_DisplayInteger
class LF_DisplayInteger(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return display_schema(
            "LF_DisplayInteger", "Display integer",
            io.Int.Input("integer", default=0, force_input=True, tooltip="Integer value."),
            outputs=[io.Int.Output(display_name="integer", tooltip="Pass-through integer value.")],
        )

    @classmethod
    def execute(cls, integer, **_) -> io.NodeOutput:
        return display_value(cls, integer)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DisplayInteger": LF_DisplayInteger,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DisplayInteger": "Display integer",
}
# endregion
