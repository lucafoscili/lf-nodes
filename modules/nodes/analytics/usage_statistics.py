from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.node import ui_widget

# region LF_UsageStatistics
class LF_UsageStatistics(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_UsageStatistics",
            display_name="Usage statistics",
            category=CATEGORY,
            inputs=[ui_widget(Input.LF_TAB_BAR_CHART)],
            outputs=[],
        )

    @classmethod
    def execute(cls, **_) -> io.NodeOutput:
        return io.NodeOutput()
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_UsageStatistics": LF_UsageStatistics,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_UsageStatistics": "Usage statistics",
}
# endregion