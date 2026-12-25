from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_output_image
from ...utils.helpers.torch.enlarge_pixels import enlarge_pixels
from ...utils.helpers.torch.palette_map import map_to_palette, palette_colours
from ...utils.helpers.ui import cache_generated_preview, create_masonry_node
from ...utils.node import JSON, lf_schema, show, ui_widget

_MAX_PREVIEWS = 64


# region LF_PaletteMap
class LF_PaletteMap(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_PaletteMap", "Palette map (OKLab)", CATEGORY,
            inputs=[
                io.Image.Input("image",
                               tooltip="Pictures or frames, as a batch or a list, RGB or RGBA; alpha is kept as it is."),
                io.Image.Input("palette", tooltip=(
                    "The palette as pictures: each distinct opaque colour once, in the order it first appears "
                    "(a strip of swatches, one pixel each, is enough)."
                )),
                io.Float.Input("lightness_weight", default=1.0, min=0.01, max=16.0, step=0.05,
                               tooltip="How much more lightness counts than hue in the OKLab distance (1 is plain OKLab)."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image",
                                tooltip="The mapped pictures as a batch (the first size's, when sizes differ)."),
                io.Image.Output(display_name="image_list", tooltip="Every mapped picture in order, with its alpha.",
                                is_output_list=True),
                JSON.Output(display_name="receipt",
                            tooltip="lf.palette_map.receipt.v1: colours used and distance moved per picture, and the frame-to-frame change of a batch."),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, palette, lightness_weight=1.0, **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        colours = palette_colours(normalize_input_image(palette))
        mapped, receipt = map_to_palette(
            images, colours, lightness_weight=normalize_list_to_value(lightness_weight))

        nodes = []
        for position, index in enumerate(range(min(len(mapped), _MAX_PREVIEWS))):
            preview = cache_generated_preview(enlarge_pixels(mapped[index]), max_long_edge=0)
            nodes.append(create_masonry_node(f"Mapped {index}", preview.url, position))
        ui = show(cls, {"dataset": {"nodes": nodes}, "receipt": receipt})

        batch_groups, image_list = normalize_output_image(mapped)
        return io.NodeOutput(batch_groups[0], image_list, receipt, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_PaletteMap": LF_PaletteMap,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_PaletteMap": "Palette map (OKLab)",
}
# endregion
