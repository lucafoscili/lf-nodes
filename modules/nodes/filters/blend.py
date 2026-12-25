from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.constants import BLEND_MODE_COMBO
from ...utils.filters import blend_effect
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_output_image
from ...utils.node import lf_schema, show, ui_widget
from ...utils.helpers.ui import create_cached_compare_node

# region LF_Blend
class LF_Blend(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_Blend", "Blend", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="The base image to blend with."),
                io.Image.Input("overlay_image", tooltip="The overlay image to blend onto the base image."),
                io.Float.Input("opacity", default=0.5, min=0.0, max=1.0, step=0.01,
                               tooltip="Opacity of the overlay. 0 means invisible, 1 means fully opaque."),
                io.Combo.Input("blend_mode", options=BLEND_MODE_COMBO, default="normal",
                               tooltip="Pixel blend mode to use when combining base and overlay images."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Blended image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of blended image tensors.",
                                is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, overlay_image, opacity, blend_mode, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        overlay_image = normalize_input_image(overlay_image)
        opacity = normalize_list_to_value(opacity)
        blend_mode = normalize_list_to_value(blend_mode) or "normal"

        image_count = len(image)
        overlay_count = len(overlay_image)
        if image_count != overlay_count and image_count != 1 and overlay_count != 1:
            raise ValueError(
                "image and overlay_image must contain the same number of images, "
                "or one input must contain exactly one image for broadcasting."
            )
        pair_count = max(image_count, overlay_count)

        nodes: list[dict] = []

        processed_images = []
        for index in range(pair_count):
            base = image[0] if image_count == 1 else image[index]
            overlay = overlay_image[0] if overlay_count == 1 else overlay_image[index]
            processed = blend_effect(
                base,
                overlay_image=overlay,
                alpha_mask=opacity,
                mode=blend_mode,
            )
            processed_images.append(processed)
            nodes.append(
                create_cached_compare_node(
                    base,
                    processed,
                    index=index,
                )
            )

        batch_list, image_list = normalize_output_image(processed_images)

        return io.NodeOutput(batch_list[0], image_list, ui=show(cls, {"dataset": {"nodes": nodes}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Blend": LF_Blend,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Blend": "Blend",
}
# endregion
