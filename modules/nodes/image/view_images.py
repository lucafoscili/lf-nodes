from comfy_api.latest import io

from . import viewer_output, viewer_schema
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image
from ...utils.helpers.ui import create_cached_masonry_node

# region LF_ViewImages
class LF_ViewImages(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return viewer_schema("LF_ViewImages", "View images", Input.LF_MASONRY, is_input_list=True)

    @classmethod
    def execute(cls, image, **_) -> io.NodeOutput:
        image = normalize_input_image(image)

        cells = [create_cached_masonry_node(img, index=index, label=f"Image {index + 1}")
                 for index, img in enumerate(image)]

        return viewer_output(cls, image, cells)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ViewImages": LF_ViewImages,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ViewImages": "View images",
}
# endregion
