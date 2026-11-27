from __future__ import annotations

from typing import Any

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_output_image
from ...utils.helpers.torch.enlarge_pixels import enlarge_pixels
from ...utils.helpers.torch.palette_map import map_to_palette, palette_colours
from ...utils.helpers.ui import cache_generated_preview, create_masonry_node

_MAX_PREVIEWS = 64


class LF_PaletteMap:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (Input.IMAGE, {
                    "tooltip": "Pictures or frames, as a batch or a list, RGB or RGBA; alpha is kept as it is.",
                }),
                "palette": (Input.IMAGE, {
                    "tooltip": (
                        "The palette as pictures: each distinct opaque colour once, in the order it first appears "
                        "(a strip of swatches, one pixel each, is enough)."
                    ),
                }),
                "lightness_weight": (Input.FLOAT, {
                    "default": 1.0, "min": 0.01, "max": 16.0, "step": 0.05,
                    "tooltip": "How much more lightness counts than hue in the OKLab distance (1 is plain OKLab).",
                }),
            },
            "optional": {
                "ui_widget": (Input.LF_MASONRY, {"default": {}}),
            },
            "hidden": {"node_id": "UNIQUE_ID"},
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    INPUT_IS_LIST = True
    OUTPUT_NODE = True
    OUTPUT_TOOLTIPS = (
        "The mapped pictures as a batch (the first size's, when sizes differ).",
        "Every mapped picture in order, with its alpha.",
        "lf.palette_map.receipt.v1: colours used and distance moved per picture, and the frame-to-frame change of a batch.",
    )
    OUTPUT_IS_LIST = (False, True, False)
    RETURN_NAMES = ("image", "image_list", "receipt")
    RETURN_TYPES = (Input.IMAGE, Input.IMAGE, Input.JSON)

    def on_exec(self, **kwargs: Any) -> dict[str, Any]:
        images = normalize_input_image(kwargs["image"])
        colours = palette_colours(normalize_input_image(kwargs["palette"]))
        mapped, receipt = map_to_palette(
            images, colours, lightness_weight=normalize_list_to_value(kwargs.get("lightness_weight", 1.0)))

        nodes = []
        for position, index in enumerate(range(min(len(mapped), _MAX_PREVIEWS))):
            preview = cache_generated_preview(enlarge_pixels(mapped[index]), max_long_edge=0)
            nodes.append(create_masonry_node(f"Mapped {index}", preview.url, position))
        payload = {"dataset": {"nodes": nodes}, "receipt": receipt}
        safe_send_sync("palettemap", payload, normalize_list_to_value(kwargs.get("node_id")))

        batch_groups, image_list = normalize_output_image(mapped)
        return {"ui": {"lf_output": [payload]}, "result": (batch_groups[0], image_list, receipt)}


NODE_CLASS_MAPPINGS = {
    "LF_PaletteMap": LF_PaletteMap,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_PaletteMap": "Palette map (OKLab)",
}
