from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import clarity_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Clarity
class LF_Clarity(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Clarity", "Clarity", "clarity effect applied",
            io.Float.Input("clarity_strength", default=0.5, min=0.0, max=5.0, step=0.1,
                           tooltip="Controls the amount of contrast enhancement in midtones."),
            io.Float.Input("sharpen_amount", default=1.0, min=0.0, max=5.0, step=0.1,
                           tooltip="Controls how much sharpening is applied to the image."),
            io.Int.Input("blur_kernel_size", default=7, min=1, max=15, step=2,
                         tooltip="Controls the size of the Gaussian blur kernel. Higher values mean more smoothing."),
            io.Float.Input("clarity_amount", optional=True, default=0.0, min=-1.0, max=1.0, step=0.05,
                           tooltip="Lightroom-style clarity slider. Negative values soften, positive values enhance local contrast. Overrides advanced parameters when set."),
        )

    @classmethod
    def execute(cls, image, clarity_strength, sharpen_amount, blur_kernel_size, clarity_amount=None,
                **_) -> io.NodeOutput:
        clarity_strength, sharpen_amount, blur_kernel_size, clarity_amount = map(
            normalize_list_to_value, (clarity_strength, sharpen_amount, blur_kernel_size, clarity_amount))
        # A prompt that leaves clarity_amount out fails here with a TypeError, as it did before the node moved.
        if clarity_amount != 0.0:
            amount = float(max(-1.0, min(1.0, clarity_amount)))
            clarity_strength = -amount * 4.0
            sharpen_amount = max(0.0, amount) * 0.75
            blur_kernel_size = (5 + int(abs(amount) * 6)) | 1  # the next odd size

        return run_filter(cls, image, clarity_effect, clarity_strength=clarity_strength, sharpen_amount=sharpen_amount,
                          blur_kernel_size=blur_kernel_size)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Clarity": LF_Clarity,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Clarity": "Clarity",
}
# endregion
