"""Headless source-owned layer editing; the existing editor owns the UI."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.helpers.logic import normalize_output_image
from ...utils.image_layers import load_image_layers
from ...utils.node import JSON


class LF_LoadImageLayers(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_LoadImageLayers",
            display_name="Load Image Layers",
            category=CATEGORY,
            inputs=[
                JSON.Input("manifest",
                           tooltip="Object with root and ordered layers: [{id,label,file,sha256?,rect:[x,y,width,height]}]."),
                io.Int.Input("canvas_size", default=512, min=1, max=4096,
                             tooltip="Square RGBA editing canvas; each native layer fits without stretching."),
                io.Boolean.Input("include_masks", optional=True, default=False,
                                 tooltip="Add cut-mask canvases: white keeps coverage, black cuts, gray partially keeps."),
                io.Image.Input("base", optional=True,
                               tooltip="One base image; supply together with base_regions to edit it in the same session."),
                JSON.Input("base_regions", optional=True,
                           tooltip="Non-overlapping base regions: {regions:[{id,label,rect:[x,y,width,height]}]}."),
            ],
            outputs=[
                io.Image.Output(display_name="images",
                                tooltip="All ordered RGBA editing canvases in one compatible batch."),
                io.Image.Output(display_name="image_list", tooltip="Ordered individual RGBA editing canvases.",
                                is_output_list=True),
                JSON.Output(display_name="layout",
                            tooltip="Layer order, target rectangles, native sizes and content rectangles for composition."),
                JSON.Output(display_name="editor_config",
                            tooltip="Named image_entries configuration for the image editing breakpoint."),
                io.Image.Output(display_name="source_layers",
                                tooltip="Authoritative ordered native-size RGBA sources; connect directly to Compose Image Layers.",
                                is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, manifest, canvas_size=512, include_masks=False, base=None, base_regions=None,
                **_) -> io.NodeOutput:
        images, layout, config, sources = load_image_layers(
            manifest, canvas_size, include_masks, base, base_regions)
        batches, image_list = normalize_output_image(images)
        return io.NodeOutput(batches[0], image_list, layout, config, sources)


NODE_CLASS_MAPPINGS = {"LF_LoadImageLayers": LF_LoadImageLayers}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_LoadImageLayers": "Load Image Layers"}
