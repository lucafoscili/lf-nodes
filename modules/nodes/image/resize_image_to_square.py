from comfy_api.latest import io

from . import resize_output, resize_schema
from ...utils.constants import CROP_POSITION_COMBO, RESAMPLERS
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_parallel_list
from ...utils.helpers.torch import resize_to_square

# region LF_ResizeImageToSquare
class LF_ResizeImageToSquare(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return resize_schema(
            "LF_ResizeImageToSquare", "Resize image to square",
            io.Int.Input("square_size", default=1024, tooltip="The length of the square's edge."),
            io.Combo.Input("resize_method", options=RESAMPLERS, default="bicubic",
                           tooltip="Resampling method for resizing."),
            io.Combo.Input("crop_position", options=CROP_POSITION_COMBO, default="center",
                           tooltip="Where to crop the image."),
        )

    @classmethod
    def execute(cls, image, square_size, resize_method, crop_position, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        square_size = normalize_parallel_list(square_size, len(image), "square_size")
        resize_method, crop_position = map(normalize_list_to_value, (resize_method, crop_position))

        resized = [resize_to_square(img, size, resize_method, crop_position) for img, size in zip(image, square_size)]

        return resize_output(cls, image, resized)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ResizeImageToSquare": LF_ResizeImageToSquare,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ResizeImageToSquare": "Resize image to square",
}
# endregion
