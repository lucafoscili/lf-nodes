from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image
from ...utils.helpers.ui import create_cached_masonry_node
from ...utils.node import lf_schema, show, ui_widget


_MAX_IMAGES = 16
_IMAGE_INPUTS = tuple(f"image_{index}" for index in range(1, _MAX_IMAGES + 1))


# region LF_ImageList
class LF_ImageList(io.ComfyNode):
    """Collect independently sized image inputs into one ordered Comfy list."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        tooltip = "Image or image batch to append without resizing. Inputs are flattened in numeric order."
        return lf_schema(
            "LF_ImageList", "Images to list", CATEGORY,
            inputs=[
                *(io.Image.Input(name, optional=name != "image_1", tooltip=tooltip) for name in _IMAGE_INPUTS),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(
                    display_name="images", is_output_list=True,
                    tooltip="Ordered image list. Original dimensions, channels, dtype, and pixel values are preserved.",
                ),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, **inputs) -> io.NodeOutput:
        images = []
        for name in _IMAGE_INPUTS:
            value = inputs.get(name)
            if value is None:
                continue
            images.extend(normalize_input_image(value))
        if not images:
            raise ValueError("image_1 must contain at least one image.")

        cells = [create_cached_masonry_node(image, index=index, label=f"Image {index + 1}")
                 for index, image in enumerate(images)]

        return io.NodeOutput(images, ui=show(cls, {"dataset": {"nodes": cells}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageList": LF_ImageList,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageList": "Images to list",
}
# endregion
