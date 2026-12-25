from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import gaussian_blur_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_GaussianBlur
class LF_GaussianBlur(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_GaussianBlur", "Gaussian Blur", "Gaussian blur effect applied",
            io.Int.Input("blur_kernel_size", default=7, min=1, max=51, step=2,
                         tooltip="Controls the size of the Gaussian blur kernel. Higher values mean more smoothing."),
            io.Float.Input("blur_sigma", default=1.0, min=0.0, max=10.0, step=0.1,
                           tooltip="Standard deviation for the Gaussian kernel. Controls blur intensity."),
        )

    @classmethod
    def execute(cls, image, blur_kernel_size, blur_sigma, **_) -> io.NodeOutput:
        blur_kernel_size, blur_sigma = map(normalize_list_to_value, (blur_kernel_size, blur_sigma))
        return run_filter(cls, image, gaussian_blur_effect, blur_kernel_size=blur_kernel_size, blur_sigma=blur_sigma)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_GaussianBlur": LF_GaussianBlur,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_GaussianBlur": "Gaussian Blur",
}
# endregion
