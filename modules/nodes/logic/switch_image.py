from comfy_api.latest import io

from . import LazySwitch, switch_schema, switched
from ...utils.helpers.logic import normalize_input_image, normalize_output_image

# region LF_SwitchImage
class LF_SwitchImage(LazySwitch, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return switch_schema(
            "LF_SwitchImage", "Switch Image", io.Image, lazy=True,
            outputs=[
                io.Image.Output(display_name="image", tooltip="Final output image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of all output image tensors (if any).",
                                is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, boolean, on_true=None, on_false=None, **_) -> io.NodeOutput:
        value = switched(cls, boolean, on_true, on_false)
        image_batches, image_list = normalize_output_image(normalize_input_image(value))

        return io.NodeOutput(image_batches[0], image_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SwitchImage": LF_SwitchImage,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SwitchImage": "Switch Image",
}
# endregion
