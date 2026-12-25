from comfy_api.latest import io

from . import resize_output, resize_schema
from ...utils.constants import INT_MAX, RESAMPLERS
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_parallel_list
from ...utils.helpers.torch import resize_image

# region LF_ResizeImageByEdge
class LF_ResizeImageByEdge(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return resize_schema(
            "LF_ResizeImageByEdge", "Resize image by edge",
            io.Boolean.Input("longest_edge", default=False,
                             tooltip="Resizes the image by the longest side if set to True. Otherwise, resizes by the shortest side."),
            io.Int.Input("new_size", default=1024, max=INT_MAX, tooltip="The size of the longest edge of the output image."),
            io.Combo.Input("resize_method", options=RESAMPLERS, default="bicubic", tooltip="Method to resize the image."),
        )

    @classmethod
    def execute(cls, image, longest_edge, new_size, resize_method, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        longest_edge = normalize_list_to_value(longest_edge)
        new_size = normalize_parallel_list(new_size, len(image), "new_size")
        resize_method = normalize_list_to_value(resize_method)

        resized = [resize_image(img, resize_method, longest_edge, size) for img, size in zip(image, new_size)]

        return resize_output(cls, image, resized)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ResizeImageByEdge": LF_ResizeImageByEdge,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ResizeImageByEdge": "Resize image by edge",
}
# endregion
