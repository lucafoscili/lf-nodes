import re

from PIL import Image
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.conversion import hex_to_tuple, pil_to_tensor
from ...utils.helpers.logic import normalize_input_list, normalize_output_image
from ...utils.helpers.ui import create_cached_masonry_node
from ...utils.node import lf_schema, show, ui_widget

# region LF_EmptyImage
class LF_EmptyImage(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_EmptyImage", "Empty image", CATEGORY,
            inputs=[
                io.Int.Input("width", default=1024, min=64, max=8192, step=64, tooltip="Width of the empty image."),
                io.Int.Input("height", default=512, min=1, max=4096, step=1, tooltip="Height of the empty image."),
                io.String.Input("color", default="000000",
                                tooltip="Color of the empty image. Format: RRGGBB (hexadecimal)."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Generated empty image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of generated empty image tensors.",
                                is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, width, height, color, **_) -> io.NodeOutput:
        width, height, color = map(normalize_input_list, (width, height, color))

        if len(width) != len(height) or len(width) != len(color):
            raise ValueError("Width, height, and color lists must have the same length.")

        cells: list[dict] = []
        empty_images = []
        for index, (w, h, c) in enumerate(zip(width, height, color)):
            if not isinstance(c, str) or not re.fullmatch(r"[0-9A-Fa-f]{6}", c):
                raise ValueError("Color must be a hexadecimal string in the format RRGGBB.")

            empty_image = pil_to_tensor(Image.new("RGB", (w, h), hex_to_tuple(c)))
            cells.append(create_cached_masonry_node(empty_image, index=index, label=f"{w}×{h} #{c.upper()}"))
            empty_images.append(empty_image)

        image_batch, image_list = normalize_output_image(empty_images)

        return io.NodeOutput(image_batch[0], image_list, ui=show(cls, {"dataset": {"nodes": cells}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_EmptyImage": LF_EmptyImage,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_EmptyImage": "Empty image",
}
# endregion
