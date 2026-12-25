from comfy_api.latest import io

from . import counter_input, saver_schema
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_dir, resolve_filepath
from ...utils.helpers.logic import normalize_list_to_value, split_svgs
from ...utils.node import tell

# region LF_SaveSVG
class LF_SaveSVG(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return saver_schema(
            "LF_SaveSVG", "Save SVG",
            io.String.Input("svg", tooltip="SVG data to save (.svg)."),
            "SVG",
            counter_input(),
            widget=Input.LF_MASONRY,
            output=io.String.Output(display_name="svg", tooltip="Saved SVG string."),
        )

    @classmethod
    def execute(cls, svg, filename_prefix, add_timestamp, add_counter, **_) -> io.NodeOutput:
        svg, filename_prefix, add_timestamp, add_counter = map(
            normalize_list_to_value, (svg, filename_prefix, add_timestamp, add_counter))

        svg_blocks = split_svgs(svg)

        filenames: list[str] = []
        nodes: list[dict] = []
        for index, block in enumerate(svg_blocks):
            output_file, _, filename = resolve_filepath(
                filename_prefix=filename_prefix,
                base_output_path=get_comfy_dir("output"),
                add_timestamp=add_timestamp,
                extension="svg",
                add_counter=add_counter
            )

            with open(output_file, "w", encoding="utf-8") as svg_file:
                svg_file.write(block)

            nodes.append({
                "cells": {
                    "lfSlot": {
                        "shape": "slot",
                        "value": filename
                    }
                },
                "id": str(index),
                "value": str(index)
            })
            filenames.append(filename)

        dataset = {"nodes": nodes}
        slot_map = dict(zip(filenames, svg_blocks))

        tell(cls, {"dataset": dataset, "slot_map": slot_map})

        return io.NodeOutput(svg, ui={"lf_output": [{"dataset": dataset, "slot_map": slot_map, "svg": svg}]})
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SaveSVG": LF_SaveSVG,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SaveSVG": "Save SVG",
}
# endregion
