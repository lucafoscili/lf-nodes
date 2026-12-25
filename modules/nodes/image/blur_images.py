from PIL import ImageFilter
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.conversion import pil_to_tensor, tensor_to_pil
from ...utils.helpers.logic import normalize_input_image, normalize_input_list, normalize_list_to_value, normalize_output_image
from ...utils.helpers.ui import create_cached_masonry_node
from ...utils.node import lf_schema, show, ui_widget

# region LF_BlurImages
class LF_BlurImages(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_BlurImages", "Blur images", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="List of images to blur."),
                io.Float.Input("blur_percentage", default=0.25, min=0.0, max=1.0, step=0.05,
                               tooltip="0% Blur: No blur applied, the image remains as-is. 100% Blur: Maximum blur applied based on the image's dimensions, which would result in a highly blurred (almost unrecognizable) image."),
                io.String.Input("file_name", optional=True, force_input=True,
                                tooltip="Corresponding list of file names for the images."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Image tensor with blur effect applied."),
                io.Image.Output(display_name="image_list", tooltip="List of image tensors with blur effect applied.",
                                is_output_list=True),
                io.String.Output(display_name="file_name", tooltip="Corresponding list of file names for the images.",
                                 is_output_list=True),
                io.Int.Output(display_name="count", tooltip="Total number of images processed."),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, blur_percentage, file_name=None, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        blur_percentage = normalize_list_to_value(blur_percentage)
        file_name = normalize_input_list(file_name)

        if file_name and len(file_name) != len(image):
            raise ValueError(
                "file_name must contain exactly one name for each input image."
            )

        blurred_images = []
        blurred_file_names = []
        cells: list[dict] = []
        for index, img in enumerate(image):
            base_name = file_name[index].rsplit('.', 1)[0] if file_name else ""

            pil_image = tensor_to_pil(img)
            radius = blur_percentage * (min(pil_image.size) / 10)
            blurred = pil_to_tensor(pil_image.filter(ImageFilter.GaussianBlur(radius)))
            blurred_images.append(blurred)

            filename_prefix = f"{base_name}_Blur"
            cells.append(
                create_cached_masonry_node(blurred, index=index, label=filename_prefix or f"Blurred image {index + 1}")
            )
            blurred_file_names.append(filename_prefix)

        image_batch, image_list = normalize_output_image(blurred_images)

        return io.NodeOutput(image_batch[0], image_list, blurred_file_names, len(image_list),
                             ui=show(cls, {"dataset": {"nodes": cells}}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_BlurImages": LF_BlurImages,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_BlurImages": "Blur images",
}
# endregion
