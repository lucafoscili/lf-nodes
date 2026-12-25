from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.node import lf_schema, ui_widget

# region LF_ControlPanel
class LF_ControlPanel(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ControlPanel", "Control panel", CATEGORY,
            inputs=[ui_widget(Input.LF_CONTROL_PANEL)],
            outputs=[],
        )

    @classmethod
    def execute(cls, **_) -> io.NodeOutput:
        return io.NodeOutput()
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ControlPanel": LF_ControlPanel,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ControlPanel": "Control panel",
}
# endregion
