from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.helpers.logic.split_svgs import split_svgs
from ...utils.node import lf_schema, show, ui_widget

# region LF_ViewSVGs
class LF_ViewSVGs(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ViewSVGs", "View SVGs", CATEGORY,
            inputs=[
                io.String.Input("svg", tooltip="A string containing one or more <svg>...</svg> blocks concatenated together."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.String.Output(display_name="svg", tooltip="Pass-through SVG string."),
                io.String.Output(display_name="svg_list", tooltip="List of pass-through SVG strings.",
                                 is_output_list=True),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, svg, **_) -> io.NodeOutput:
        raw = normalize_list_to_value(svg)
        if isinstance(raw, bytes):
            try:
                svg_string = raw.decode("utf-8")
            except Exception:
                svg_string = raw.decode("latin-1", errors="ignore")
        else:
            svg_string = str(raw or "")

        svg_blocks = split_svgs(svg)

        slot_names = [f"slot-{index}" for index in range(len(svg_blocks))]
        cells = [{"cells": {"lfSlot": {"shape": "slot", "value": name}}, "id": str(index), "value": str(index)}
                 for index, name in enumerate(slot_names)]
        payload = {"dataset": {"nodes": cells}, "slot_map": dict(zip(slot_names, svg_blocks))}

        return io.NodeOutput(svg_string, svg_blocks, ui=show(cls, payload))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ViewSVGs": LF_ViewSVGs,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ViewSVGs": "View SVGs",
}
# endregion
