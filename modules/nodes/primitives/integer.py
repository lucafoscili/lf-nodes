from typing import Any

from comfy_api.latest import io

from . import history_output, history_schema
from ...utils.constants import INT_MAX

# region LF_Integer
class LF_Integer(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return history_schema(
            "LF_Integer", "Integer",
            io.Int.Input("integer", default=0, max=INT_MAX, tooltip="Integer value."),
            outputs=[
                io.Int.Output(display_name="int", tooltip="Integer value."),
                io.Int.Output(display_name="int_list", tooltip="Integer value as a list.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, integer, enable_history, randomize, seed, **optional: Any) -> io.NodeOutput:
        return history_output(cls, integer, enable_history, randomize, seed, optional.get("ui_widget", {}),
                              written=str, read=int)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Integer": LF_Integer,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Integer": "Integer",
}
# endregion
