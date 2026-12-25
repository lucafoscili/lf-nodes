import torch

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image
from ...utils.node import lf_schema, tell, ui_widget

# region LF_IsLandscape
class LF_IsLandscape(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_IsLandscape", "Is image in landscape res.?", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Input image/images."),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                io.Boolean.Output(display_name="is_landscape", tooltip="Is the image in landscape orientation?"),
                io.Int.Output(display_name="height", tooltip="Height of the image."),
                io.Int.Output(display_name="width", tooltip="Width of the image."),
                io.Boolean.Output(display_name="is_landscape_list", tooltip="List of landscape status for each image.",
                                  is_output_list=True),
                io.Int.Output(display_name="heights_list", tooltip="List of heights for each image.",
                              is_output_list=True),
                io.Int.Output(display_name="widths_list", tooltip="List of widths for each image.",
                              is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, image, **_) -> io.NodeOutput:
        images: list[torch.Tensor] = normalize_input_image(image)

        nodes: list[dict] = []
        dataset: dict = {"nodes": nodes}

        heights_list: list[int] = []
        widths_list: list[int] = []
        is_landscape_list: list[bool] = []

        counter = 0

        for img in images:
            counter += 1
            _, height, width, _ = img.shape
            heights_list.append(height)
            widths_list.append(width)
            result = width >= height
            is_landscape_list.append(result)
            nodes.append({"icon": "check" if result else "x",
                          "id": counter,
                          "value": f"Image {counter}: {str(result)}"})

        tell(cls, {"dataset": dataset})

        return io.NodeOutput(is_landscape_list[0], heights_list[0], widths_list[0],
                             is_landscape_list, heights_list, widths_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_IsLandscape": LF_IsLandscape,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_IsLandscape": "Is image in landscape res.?",
}
# endregion
