"""Headless composition of the layers Load Image Layers handed out, once edited."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.helpers.logic import normalize_output_image
from ...utils.image_layers import compose_image_layers
from ...utils.node import JSON


class LF_ComposeImageLayers(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_ComposeImageLayers",
            display_name="Compose Image Layers",
            category=CATEGORY,
            inputs=[
                io.Image.Input("base", tooltip="Exactly one RGB/RGBA base atlas."),
                io.Image.Input("edited", tooltip="Edited canvases in validated original entry order."),
                io.Image.Input("original_layers",
                               tooltip="Breakpoint orig_image_list, in the same order; required for local edit deltas."),
                io.Image.Input("source_layers", tooltip="Native RGBA source_layers returned by Load Image Layers."),
                JSON.Input("layout", tooltip="Layout returned by Load Image Layers."),
                io.Mask.Input("base_mask", optional=True,
                              tooltip="Base-region RGB edit coverage: white permits edits, black preserves the original base."),
            ],
            outputs=[
                io.Image.Output(display_name="atlas",
                                tooltip="Pillow-compatible RGBA atlas with restored layers alpha-composited in manifest order."),
                io.Image.Output(display_name="atlas_list", tooltip="Single-item list containing the composed atlas.",
                                is_output_list=True),
                io.Image.Output(display_name="layer_images",
                                tooltip="Ordered native-size RGBA layer images with RGB edits and original coverage, optionally reduced by cut masks.",
                                is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, base, edited, original_layers, source_layers, layout, base_mask=None, **_) -> io.NodeOutput:
        atlas, layers = compose_image_layers(
            base, edited, original_layers, source_layers, layout, base_mask)
        batches, atlas_list = normalize_output_image([atlas])
        return io.NodeOutput(batches[0], atlas_list, layers)


NODE_CLASS_MAPPINGS = {"LF_ComposeImageLayers": LF_ComposeImageLayers}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_ComposeImageLayers": "Compose Image Layers"}
