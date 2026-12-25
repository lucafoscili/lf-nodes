from comfy_api.latest import io

from . import LazySwitch, switch_schema, switched
from ...utils.node import JSON

# region LF_SwitchJSON
class LF_SwitchJSON(LazySwitch, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return switch_schema(
            "LF_SwitchJSON", "Switch JSON", JSON, lazy=True,
            outputs=[
                JSON.Output(display_name="json", tooltip="Final output JSON object."),
                JSON.Output(display_name="json_list", tooltip="List of all output JSON objects (if any).",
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
    "LF_SwitchJSON": LF_SwitchJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SwitchJSON": "Switch JSON",
}
# endregion
