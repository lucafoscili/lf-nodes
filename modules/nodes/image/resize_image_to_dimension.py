from comfy_api.latest import io

from . import resize_output, resize_schema
from ...utils.constants import INT_MAX, RESAMPLERS, RESIZE_MODE_COMBO
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_parallel_list
from ...utils.helpers.torch import resize_and_crop_image

# region LF_ResizeImageToDimension
class LF_ResizeImageToDimension(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return resize_schema(
            "LF_ResizeImageToDimension", "Resize image to dimension",
            io.Int.Input("height", default=1216, max=INT_MAX, tooltip="The target height for the output image."),
            io.Int.Input("width", default=832, max=INT_MAX, tooltip="The target width for the output image."),
            io.Combo.Input("resize_method", options=RESAMPLERS, default="bicubic", tooltip="Method to resize the image."),
            io.Combo.Input("resize_mode", options=RESIZE_MODE_COMBO, default="crop",
                           tooltip="Choose whether to crop or pad when resizing."),
            io.String.Input("pad_color", default="000000",
                            tooltip="Color to use for padding if 'pad' mode is selected (hexadecimal)."),
        )

    @classmethod
    def execute(cls, image, height, width, resize_method, resize_mode, pad_color, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        height = normalize_parallel_list(height, len(image), "height")
        width = normalize_parallel_list(width, len(image), "width")
        resize_method, resize_mode, pad_color = map(normalize_list_to_value, (resize_method, resize_mode, pad_color))

        resized = [resize_and_crop_image(img, resize_method, h, w, resize_mode, pad_color)
                   for img, h, w in zip(image, height, width)]

        return resize_output(cls, image, resized)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ResizeImageToDimension": LF_ResizeImageToDimension,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ResizeImageToDimension": "Resize image to dimension",
}
# endregion
