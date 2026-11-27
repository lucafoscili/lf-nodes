from __future__ import annotations

from typing import Any

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_output_image
from ...utils.helpers.torch.enlarge_pixels import enlarge_pixels
from ...utils.helpers.torch.pixeloe_pixelize import ALPHA_SOURCES, FITS, PIXELOE_MODES, pixelize_sprites
from ...utils.helpers.ui import cache_generated_preview, create_masonry_node

_MAX_PREVIEWS = 64


class LF_PixelOE:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (Input.IMAGE, {
                    "tooltip": "Pictures or frames, as a batch or a list, RGB or RGBA.",
                }),
                "target_height": (Input.INTEGER, {
                    "default": 0, "min": 0, "max": 1024, "step": 1,
                    "tooltip": (
                        "Height of the figure's box in output pixels. 0 keeps the picture's own scale and only "
                        "pixelizes it at pixel_size."
                    ),
                }),
                "pixel_size": (Input.INTEGER, {
                    "default": 4, "min": 2, "max": 32, "step": 1,
                    "tooltip": "Source pixels per output pixel: the figure is scaled to target_height x pixel_size first.",
                }),
                "thickness": (Input.INTEGER, {
                    "default": 2, "min": 0, "max": 16, "step": 1,
                    "tooltip": "PixelOE's outline expansion in source pixels; 0 turns it off.",
                }),
                "mode": (Input.COMBO, {
                    "default": "contrast", "options": list(PIXELOE_MODES),
                    "tooltip": "PixelOE's downscale: contrast-aware, k-centroid, or a plain resampling filter.",
                }),
                "color_match": (Input.BOOLEAN, {
                    "default": True,
                    "tooltip": "PixelOE's colour match of the result to the source's colour statistics.",
                }),
                "alpha_source": (Input.COMBO, {
                    "default": "image", "options": list(ALPHA_SOURCES),
                    "tooltip": (
                        "Where the figure's alpha comes from: the picture's alpha channel, the mask input (white on "
                        "the figure), a flood from the corners over a flat background, or opaque."
                    ),
                }),
                "flood_threshold": (Input.INTEGER, {
                    "default": 60, "min": 0, "max": 765, "step": 1,
                    "tooltip": (
                        "corner_flood: how far a background pixel may stray from its corner's colour, as the sum of "
                        "the three channels' differences (0-765)."
                    ),
                }),
                "alpha_cut": (Input.FLOAT, {
                    "default": 0.5, "min": 0.0, "max": 0.99, "step": 0.01,
                    "tooltip": "A pixel is part of the figure above this alpha, and an output pixel is opaque when more of its cell is covered.",
                }),
                "fit": (Input.COMBO, {
                    "default": "shared", "options": list(FITS),
                    "tooltip": (
                        "shared: one box over every picture, so a loop's frames keep one scale and one grid and never "
                        "jitter (they must share a canvas); each: every picture stood at target_height on its own."
                    ),
                }),
                "matte": (Input.STRING, {
                    "default": "#000000",
                    "tooltip": "The #rrggbb colour the figure is laid on before pixelizing; its edges blend towards it.",
                }),
            },
            "optional": {
                "mask": (Input.MASK, {
                    "tooltip": "alpha_source mask: the figure's mask, white on the figure; one for all or one a picture.",
                }),
                "ui_widget": (Input.LF_MASONRY, {"default": {}}),
            },
            "hidden": {"node_id": "UNIQUE_ID"},
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    INPUT_IS_LIST = True
    OUTPUT_NODE = True
    OUTPUT_TOOLTIPS = (
        "The sprites as an RGBA batch (the first size's, when sizes differ).",
        "Every sprite in order, RGBA, alpha binary.",
        "lf.pixeloe_pixelize.receipt.v1: the settings, each picture's box, scale and output size.",
        "The figures as cut, RGBA at the source's resolution, cropped to their box (the first size's, when sizes differ).",
        "Every figure as cut, in order: the picture with the alpha the sprite was made from, before pixelizing.",
    )
    OUTPUT_IS_LIST = (False, True, False, False, True)
    RETURN_NAMES = ("image", "image_list", "receipt", "figure", "figure_list")
    RETURN_TYPES = (Input.IMAGE, Input.IMAGE, Input.JSON, Input.IMAGE, Input.IMAGE)

    def on_exec(self, **kwargs: Any) -> dict[str, Any]:
        images = normalize_input_image(kwargs["image"])
        sprites, figures, receipt = pixelize_sprites(
            images,
            target_height=normalize_list_to_value(kwargs.get("target_height", 0)),
            pixel_size=normalize_list_to_value(kwargs.get("pixel_size", 4)),
            thickness=normalize_list_to_value(kwargs.get("thickness", 2)),
            mode=normalize_list_to_value(kwargs.get("mode", "contrast")),
            color_match=normalize_list_to_value(kwargs.get("color_match", True)),
            alpha_source=normalize_list_to_value(kwargs.get("alpha_source", "image")),
            flood_threshold=normalize_list_to_value(kwargs.get("flood_threshold", 60)),
            alpha_cut=normalize_list_to_value(kwargs.get("alpha_cut", 0.5)),
            fit=normalize_list_to_value(kwargs.get("fit", "shared")),
            matte=normalize_list_to_value(kwargs.get("matte", "#000000")),
            masks=kwargs.get("mask"),
        )

        nodes = []
        for position, index in enumerate(range(min(len(sprites), _MAX_PREVIEWS))):
            preview = cache_generated_preview(enlarge_pixels(sprites[index]), max_long_edge=0)
            nodes.append(create_masonry_node(f"Sprite {index}", preview.url, position))
        payload = {"dataset": {"nodes": nodes}, "receipt": receipt}
        safe_send_sync("pixeloe", payload, normalize_list_to_value(kwargs.get("node_id")))

        batch_groups, image_list = normalize_output_image(sprites)
        figure_groups, figure_list = normalize_output_image(figures)
        return {
            "ui": {"lf_output": [payload]},
            "result": (batch_groups[0], image_list, receipt, figure_groups[0], figure_list),
        }


NODE_CLASS_MAPPINGS = {
    "LF_PixelOE": LF_PixelOE,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_PixelOE": "PixelOE pixelize",
}
