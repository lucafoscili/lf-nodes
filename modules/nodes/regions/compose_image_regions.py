"""Headless composition of the crops Extract Image Regions handed out, once edited."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.helpers.logic import normalize_output_image
from ...utils.image_regions import compose_image_regions
from ...utils.node import JSON


class LF_ComposeImageRegions(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_ComposeImageRegions",
            display_name="Compose Image Regions",
            category=CATEGORY,
            inputs=[
                io.Image.Input("original", tooltip="Exact single source image used for extraction; alpha is retained."),
                io.Image.Input("edited", tooltip="Edited canvases in validated original entry order."),
                io.Image.Input("original_regions",
                               tooltip="Breakpoint orig_image_list, in the same order; required for local edit deltas."),
                JSON.Input("layout", tooltip="Layout returned by Extract Image Regions."),
            ],
            outputs=[
                io.Image.Output(display_name="image",
                                tooltip="Original image with region RGB edit deltas; alpha and untouched pixels retained."),
                io.Image.Output(display_name="image_list", tooltip="Single-item list containing the composed image.",
                                is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, original, edited, original_regions, layout, **_) -> io.NodeOutput:
        result = compose_image_regions(original, edited, original_regions, layout)
        batches, image_list = normalize_output_image([result])
        return io.NodeOutput(batches[0], image_list)


NODE_CLASS_MAPPINGS = {"LF_ComposeImageRegions": LF_ComposeImageRegions}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_ComposeImageRegions": "Compose Image Regions"}
