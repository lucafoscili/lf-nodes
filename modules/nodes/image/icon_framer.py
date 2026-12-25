"""Frame a cut-out subject as a square game-style icon.

The node takes an image and the mask of its subject (for example Background
Remover's mask), fits the subject's bounding box into a square at a chosen
fill, composites it over a flat or source backdrop with an optional glow and
outline, darkens the corners, draws a bevelled rim and writes the result at a
master size and at a small display size.
"""

import torch
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_masks_for_images,
    normalize_output_image,
)
from ...utils.helpers.torch.icon_frame import BACKDROPS, frame_icon
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.node import lf_schema, show, ui_widget


# region LF_IconFramer
class LF_IconFramer(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_IconFramer", "Icon Framer", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Image (or list of images) holding the subject."),
                io.Mask.Input("mask", tooltip="Subject mask, one per image or one shared; 1 marks the subject."),
                io.Int.Input("master_size", default=512, min=16, max=4096,
                             tooltip="Edge of the large square output, in pixels."),
                io.Int.Input("icon_size", default=64, min=8, max=4096,
                             tooltip="Edge of the small square output, downscaled from the large one."),
                io.Float.Input("fill", default=0.86, min=0.1, max=1.0, step=0.01,
                               tooltip="Share of the area inside the rim that the subject's longer side fills."),
                io.Combo.Input("backdrop", options=list(BACKDROPS), default="color",
                               tooltip="color: a flat backdrop colour; source: the image's own surroundings."),
                io.String.Input("backdrop_color", default="#000000",
                                tooltip="Backdrop colour, and the fill outside the source image (#RRGGBB)."),
                io.String.Input("glow_color", default="#000000",
                                tooltip="Colour of the glow behind the subject (#RRGGBB)."),
                io.Float.Input("glow_strength", default=0.0, min=0.0, max=1.0, step=0.05,
                               tooltip="Glow behind the subject; 0 turns it off."),
                io.Float.Input("outline", default=0.012, min=0.0, max=0.1, step=0.001,
                               tooltip="Width of the dark outline around the subject, as a share of the edge; 0 turns it off."),
                io.String.Input("outline_color", default="#000000", tooltip="Outline colour (#RRGGBB)."),
                io.Float.Input("vignette", default=0.35, min=0.0, max=1.0, step=0.05,
                               tooltip="How much the corners darken; 0 turns it off."),
                io.Float.Input("bevel", default=0.05, min=0.0, max=0.2, step=0.005,
                               tooltip="Width of the bevelled rim, as a share of the edge; 0 draws no rim."),
                io.String.Input("bevel_color", default="#8a8a8a", tooltip="Base colour of the rim (#RRGGBB)."),
                io.Float.Input("bevel_light", default=0.35, min=0.0, max=1.0, step=0.05,
                               tooltip="Contrast between the rim's lit top-left and shaded bottom-right sides."),
                io.Float.Input("threshold", default=0.5, min=0.0, max=0.99, step=0.01,
                               tooltip="Mask value above which a pixel counts towards the subject's bounding box."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Image.Output(display_name="master", tooltip="Framed icons at master size, as a batch."),
                io.Image.Output(display_name="master_list", tooltip="Framed icons at master size, one per input image.",
                                is_output_list=True),
                io.Image.Output(display_name="icon", tooltip="Framed icons at icon size, as a batch."),
                io.Image.Output(display_name="icon_list", tooltip="Framed icons at icon size, one per input image.",
                                is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, mask, **inputs) -> io.NodeOutput:
        images = normalize_input_image(image)
        if not images:
            raise ValueError("Icon Framer needs at least one image.")
        masks = normalize_masks_for_images(mask, len(images))
        if len(masks) == 1 and len(images) > 1:
            masks = masks * len(images)

        settings = {
            name: normalize_list_to_value(inputs.get(name))
            for name in (
                "master_size", "icon_size", "fill", "backdrop", "backdrop_color", "glow_color",
                "glow_strength", "outline", "outline_color", "vignette", "bevel", "bevel_color",
                "bevel_light", "threshold",
            )
        }
        settings = {name: value for name, value in settings.items() if value is not None}

        masters: list[torch.Tensor] = []
        icons: list[torch.Tensor] = []
        nodes: list[dict] = []
        for index, (image, mask) in enumerate(zip(images, masks)):
            master, icon = frame_icon(image, mask, **settings)
            masters.append(master)
            icons.append(icon)
            nodes.append(create_cached_compare_node(image[..., :3], master, index=index))

        ui = show(cls, {"dataset": {"nodes": nodes}})

        master_batches, master_list = normalize_output_image(masters)
        icon_batches, icon_list = normalize_output_image(icons)
        return io.NodeOutput(master_batches[0], master_list, icon_batches[0], icon_list, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_IconFramer": LF_IconFramer,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_IconFramer": "Icon Framer",
}
# endregion
