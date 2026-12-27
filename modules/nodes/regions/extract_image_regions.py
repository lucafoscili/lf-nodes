"""Headless named crop editing; the existing editor owns the visual experience."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.helpers.logic import normalize_output_image
from ...utils.image_regions import extract_image_regions
from ...utils.node import JSON


class LF_ExtractImageRegions(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_ExtractImageRegions",
            display_name="Extract Image Regions",
            category=CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Exactly one RGB/RGBA source image."),
                JSON.Input("regions",
                           tooltip="Object with ordered regions: [{id,label,rect:[x,y,width,height]}]. No overlaps."),
                io.Int.Input("canvas_size", default=512, min=1, max=4096,
                             tooltip="Square editing canvas; each crop fits without stretching, with edge padding."),
            ],
            outputs=[
                io.Image.Output(display_name="images", tooltip="All ordered region canvases in one compatible batch."),
                io.Image.Output(display_name="image_list", tooltip="Ordered individual region canvases.",
                                is_output_list=True),
                JSON.Output(display_name="layout",
                            tooltip="Source rectangles and canvas content rectangles for composition."),
                JSON.Output(display_name="editor_config",
                            tooltip="Named image_entries configuration for the image editing breakpoint."),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, regions, canvas_size=512, **_) -> io.NodeOutput:
        images, layout, config = extract_image_regions(image, regions, canvas_size)
        batches, image_list = normalize_output_image(images)
        return io.NodeOutput(batches[0], image_list, layout, config)


NODE_CLASS_MAPPINGS = {"LF_ExtractImageRegions": LF_ExtractImageRegions}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_ExtractImageRegions": "Extract Image Regions"}
