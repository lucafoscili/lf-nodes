from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import unsharp_mask_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_UnsharpMask
class LF_UnsharpMask(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_UnsharpMask", "Unsharp Mask", "unsharp mask effect applied",
            io.Float.Input("amount", default=0.5, min=0.0, max=5.0, step=0.05,
                           tooltip="Strength of the sharpening effect."),
            io.Int.Input("radius", default=5, min=1, max=31, step=2,
                         tooltip="Gaussian blur kernel size (odd values work best)."),
            io.Float.Input("sigma", default=1.0, min=0.1, max=5.0, step=0.1,
                           tooltip="Gaussian blur sigma controlling softness of edges."),
            io.Float.Input("threshold", default=0.0, min=0.0, max=1.0, step=0.01,
                           tooltip="Suppress sharpening for pixels below this contrast threshold."),
            image_tooltip="Input image tensor or list of tensors to sharpen.",
        )

    @classmethod
    def execute(cls, image, amount, radius, sigma, threshold, **_) -> io.NodeOutput:
        amount, radius, sigma, threshold = map(normalize_list_to_value, (amount, radius, sigma, threshold))
        return run_filter(cls, image, unsharp_mask_effect, amount=amount, radius=radius, sigma=sigma,
                          threshold=threshold)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_UnsharpMask": LF_UnsharpMask,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_UnsharpMask": "Unsharp Mask",
}
# endregion
