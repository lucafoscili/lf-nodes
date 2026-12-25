import random

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

# region LF_ResolutionSwitcher
class LF_ResolutionSwitcher(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ResolutionSwitcher", "Resolution switcher", CATEGORY,
            inputs=[
                io.Float.Input("chance_landscape", default=20.0, step=5, min=0, max=100,
                               tooltip="Percentage chance for landscape output, 0-100."),
                io.Int.Input("portrait_width", default=832, min=1, step=1,
                             tooltip="Width when the image is portrait-oriented."),
                io.Int.Input("portrait_height", default=1216, min=1, step=1,
                             tooltip="Height when the image is portrait-oriented."),
                io.Int.Input("landscape_width", default=1216, min=1, step=1,
                             tooltip="Width when the image is landscape-oriented."),
                io.Int.Input("landscape_height", default=832, min=1, step=1,
                             tooltip="Height when the image is landscape-oriented."),
                ui_widget(Input.LF_PROGRESSBAR),
            ],
            outputs=[
                io.Int.Output(display_name="width", tooltip="Width of the image depending on orientation."),
                io.Int.Output(display_name="height", tooltip="Height of the image depending on orientation."),
                io.Boolean.Output(display_name="is_landscape",
                                  tooltip="Whether the final image is in landscape orientation."),
            ],
        )

    @classmethod
    def execute(cls, chance_landscape, portrait_width, portrait_height, landscape_width, landscape_height,
                **_) -> io.NodeOutput:
        chance_landscape, portrait_width, portrait_height, landscape_width, landscape_height = map(
            normalize_list_to_value,
            (chance_landscape, portrait_width, portrait_height, landscape_width, landscape_height))

        percentage = max(0, min(100, chance_landscape))
        random_value = random.uniform(0, 100)

        is_landscape = random_value <= percentage

        width = landscape_width if is_landscape else portrait_width
        height = landscape_height if is_landscape else portrait_height

        tell(cls, {"bool": is_landscape, "roll": random_value})

        return io.NodeOutput(width, height, is_landscape)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ResolutionSwitcher": LF_ResolutionSwitcher,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ResolutionSwitcher": "Resolution switcher",
}
# endregion
