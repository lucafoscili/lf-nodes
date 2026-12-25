from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_output_image
from ...utils.helpers.torch.enlarge_pixels import enlarge_pixels
from ...utils.helpers.torch.pixeloe_pixelize import ALPHA_SOURCES, FITS, PIXELOE_MODES, pixelize_sprites
from ...utils.helpers.ui import cache_generated_preview, create_masonry_node
from ...utils.node import JSON, lf_schema, show, ui_widget

_MAX_PREVIEWS = 64


# region LF_PixelOE
class LF_PixelOE(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_PixelOE", "PixelOE pixelize", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Pictures or frames, as a batch or a list, RGB or RGBA."),
                io.Int.Input("target_height", default=0, min=0, max=1024, step=1, tooltip=(
                    "Height of the figure's box in output pixels. 0 keeps the picture's own scale and only "
                    "pixelizes it at pixel_size."
                )),
                io.Int.Input("pixel_size", default=4, min=2, max=32, step=1,
                             tooltip="Source pixels per output pixel: the figure is scaled to target_height x pixel_size first."),
                io.Int.Input("thickness", default=2, min=0, max=16, step=1,
                             tooltip="PixelOE's outline expansion in source pixels; 0 turns it off."),
                io.Combo.Input("mode", options=list(PIXELOE_MODES), default="contrast",
                               tooltip="PixelOE's downscale: contrast-aware, k-centroid, or a plain resampling filter."),
                io.Boolean.Input("color_match", default=True,
                                 tooltip="PixelOE's colour match of the result to the source's colour statistics."),
                io.Combo.Input("alpha_source", options=list(ALPHA_SOURCES), default="image", tooltip=(
                    "Where the figure's alpha comes from: the picture's alpha channel, the mask input (white on "
                    "the figure), a flood from the corners over a flat background, or opaque."
                )),
                io.Int.Input("flood_threshold", default=60, min=0, max=765, step=1, tooltip=(
                    "corner_flood: how far a background pixel may stray from its corner's colour, as the sum of "
                    "the three channels' differences (0-765)."
                )),
                io.Float.Input("alpha_cut", default=0.5, min=0.0, max=0.99, step=0.01,
                               tooltip="A pixel is part of the figure above this alpha, and an output pixel is opaque when more of its cell is covered."),
                io.Combo.Input("fit", options=list(FITS), default="shared", tooltip=(
                    "shared: one box over every picture, so a loop's frames keep one scale and one grid and never "
                    "jitter (they must share a canvas); each: every picture stood at target_height on its own."
                )),
                io.String.Input("matte", default="#000000",
                                tooltip="The #rrggbb colour the figure is laid on before pixelizing; its edges blend towards it."),
                io.Mask.Input("mask", optional=True,
                              tooltip="alpha_source mask: the figure's mask, white on the figure; one for all or one a picture."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image",
                                tooltip="The sprites as an RGBA batch (the first size's, when sizes differ)."),
                io.Image.Output(display_name="image_list", tooltip="Every sprite in order, RGBA, alpha binary.",
                                is_output_list=True),
                JSON.Output(display_name="receipt",
                            tooltip="lf.pixeloe_pixelize.receipt.v1: the settings, each picture's box, scale and output size."),
                io.Image.Output(display_name="figure",
                                tooltip="The figures as cut, RGBA at the source's resolution, cropped to their box (the first size's, when sizes differ)."),
                io.Image.Output(display_name="figure_list",
                                tooltip="Every figure as cut, in order: the picture with the alpha the sprite was made from, before pixelizing.",
                                is_output_list=True),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, target_height=0, pixel_size=4, thickness=2, mode="contrast", color_match=True,
                alpha_source="image", flood_threshold=60, alpha_cut=0.5, fit="shared", matte="#000000",
                mask=None, **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        sprites, figures, receipt = pixelize_sprites(
            images,
            target_height=normalize_list_to_value(target_height),
            pixel_size=normalize_list_to_value(pixel_size),
            thickness=normalize_list_to_value(thickness),
            mode=normalize_list_to_value(mode),
            color_match=normalize_list_to_value(color_match),
            alpha_source=normalize_list_to_value(alpha_source),
            flood_threshold=normalize_list_to_value(flood_threshold),
            alpha_cut=normalize_list_to_value(alpha_cut),
            fit=normalize_list_to_value(fit),
            matte=normalize_list_to_value(matte),
            masks=mask,
        )

        nodes = []
        for position, index in enumerate(range(min(len(sprites), _MAX_PREVIEWS))):
            preview = cache_generated_preview(enlarge_pixels(sprites[index]), max_long_edge=0)
            nodes.append(create_masonry_node(f"Sprite {index}", preview.url, position))
        ui = show(cls, {"dataset": {"nodes": nodes}, "receipt": receipt})

        batch_groups, image_list = normalize_output_image(sprites)
        figure_groups, figure_list = normalize_output_image(figures)
        return io.NodeOutput(batch_groups[0], image_list, receipt, figure_groups[0], figure_list, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_PixelOE": LF_PixelOE,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_PixelOE": "PixelOE pixelize",
}
# endregion
