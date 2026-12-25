from comfy_api.latest import io

from . import viewer_output, viewer_schema
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image
from ...utils.helpers.ui import create_cached_masonry_node

# region LF_ImagesSlideshow
class LF_ImagesSlideshow(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return viewer_schema("LF_ImagesSlideshow", "Images slideshow", Input.LF_CAROUSEL)

    @classmethod
    def execute(cls, image, **_) -> io.NodeOutput:
        image = normalize_input_image(image)

        cells = [create_cached_masonry_node(img, index=index, label=f"Slide {index + 1}")
                 for index, img in enumerate(image)]

        return viewer_output(cls, image, cells)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImagesSlideshow": LF_ImagesSlideshow,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImagesSlideshow": "Images slideshow",
}
# endregion
