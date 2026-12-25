from typing import Any

from comfy_api.latest import io

from . import history_output, history_schema

# region LF_Float
class LF_Float(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return history_schema(
            "LF_Float", "Float",
            io.Float.Input("float", default=0, step=0.1, tooltip="Float value."),
            outputs=[
                io.Float.Output(display_name="float", tooltip="Float value."),
                io.Float.Output(display_name="float_list", tooltip="Float value as a list.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, enable_history, randomize, seed, **inputs: Any) -> io.NodeOutput:
        # The input "float" stays among the others: as a parameter it would hide the type that reads the history.
        return history_output(cls, inputs["float"], enable_history, randomize, seed, inputs.get("ui_widget", {}),
                              written=str, read=float)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Float": LF_Float,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Float": "Float",
}
# endregion
