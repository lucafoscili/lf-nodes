from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_image, normalize_output_image
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.node import JSON, lf_schema, show, ui_widget

# region LF_CompareImages
class LF_CompareImages(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CompareImages", "Compare images", CATEGORY,
            inputs=[
                io.Image.Input("image_after", tooltip="Image to be compared (AFTER)."),
                io.Image.Input("image_before", optional=True,
                               tooltip="Reference image (BEFORE). If not provided, the AFTER image is reused."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Passthrough image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of passthrough image tensors.",
                                is_output_list=True),
                io.Image.Output(display_name="all_images", tooltip="All images involved in the comparison.",
                                is_output_list=True),
                JSON.Output(display_name="dataset", tooltip="Dataset information for visualization."),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image_after, image_before=None, **_) -> io.NodeOutput:
        has_before = image_before is not None
        after = normalize_input_image(image_after)
        before = normalize_input_image(image_before) if has_before else after

        if len(after) != len(before):
            raise ValueError("Image lists must have the same length if both inputs are provided.")

        cells = [create_cached_compare_node(img_before, img_after, index=index)
                 for index, (img_before, img_after) in enumerate(zip(before, after))]
        dataset = {"nodes": cells}

        image_batch, image_list = normalize_output_image(after)
        _, all_images = normalize_output_image(after + (before if has_before else []))

        return io.NodeOutput(image_batch[0], image_list, all_images, dataset, ui=show(cls, {"dataset": dataset}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_CompareImages": LF_CompareImages,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CompareImages": "Compare images",
}
# endregion
