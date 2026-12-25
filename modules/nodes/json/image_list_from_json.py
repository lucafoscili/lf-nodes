import numpy as np

from comfy_api.latest import io

from . import CATEGORY
from ._documents import unwrap_object
from ...utils.constants import Input
from ...utils.helpers.conversion import numpy_to_tensor
from ...utils.helpers.logic import normalize_output_image, normalize_list_to_value, normalize_json_input
from ...utils.helpers.ui import create_cached_masonry_node
from ...utils.node import JSON, lf_schema, show, ui_widget

# region LF_ImageListFromJSON
class LF_ImageListFromJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ImageListFromJSON", "Image list from JSON", CATEGORY,
            inputs=[
                JSON.Input("json_input", tooltip="Input JSON containing keys to determine batch size."),
                io.Boolean.Input("add_noise", default=True, tooltip="Add noise to the images."),
                io.Int.Input("width", default=1024, tooltip="Width of the images."),
                io.Int.Input("height", default=1024, tooltip="Height of the images."),
                io.Int.Input("seed", default=42, tooltip="Seed for generating random noise."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Generated image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of generated image tensors.",
                                is_output_list=True),
                io.String.Output(display_name="keys", tooltip="List of generated keys.", is_output_list=True),
                io.Int.Output(display_name="nr", tooltip="Number of images generated."),
                io.Int.Output(display_name="width", tooltip="Width of generated images."),
                io.Int.Output(display_name="height", tooltip="Height of generated images."),
            ],
        )

    @classmethod
    def execute(cls, json_input, add_noise, width, height, seed, **_) -> io.NodeOutput:
        json_input = unwrap_object(normalize_json_input(json_input))
        add_noise = normalize_list_to_value(add_noise)
        width = normalize_list_to_value(width)
        height = normalize_list_to_value(height)
        seed = normalize_list_to_value(seed)

        nodes = []
        dataset = { "nodes": nodes }

        keys = list(json_input.keys())
        num_images = len(keys)

        np.random.seed(seed)

        image = []
        for index in range(num_images):

            if add_noise:
                img = numpy_to_tensor(np.random.randint(0, 256, (height, width, 3), dtype=np.uint8))
            else:
                img = numpy_to_tensor(np.full((height, width, 3), 255, dtype=np.uint8))

            image.append(img)
            nodes.append(
                create_cached_masonry_node(
                    img,
                    index=index,
                    label=str(keys[index]),
                )
            )

        ui = show(cls, {"dataset": dataset})

        image_batch, image_list = normalize_output_image(image)

        return io.NodeOutput(image_batch[0], image_list, keys, num_images, width, height, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImageListFromJSON": LF_ImageListFromJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImageListFromJSON": "Image list from JSON",
}
# endregion
