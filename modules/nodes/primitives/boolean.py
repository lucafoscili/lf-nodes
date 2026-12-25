from typing import Any

from comfy_api.latest import io

from . import history_output, history_schema

# region LF_Boolean
class LF_Boolean(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return history_schema(
            "LF_Boolean", "Boolean",
            io.Boolean.Input("boolean", default=False, tooltip="Boolean value."),
            outputs=[
                io.Boolean.Output(display_name="boolean", tooltip="Boolean value."),
                io.Boolean.Output(display_name="boolean_list", tooltip="Boolean value as a list.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, boolean, enable_history, randomize, seed, **optional: Any) -> io.NodeOutput:
        return history_output(cls, boolean, enable_history, randomize, seed, optional.get("ui_widget", {}),
                              written=str, read=lambda picked: picked.lower() == "true")
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Boolean": LF_Boolean,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Boolean": "Boolean",
}
# endregion
