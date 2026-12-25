from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import contrast_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Contrast
class LF_Contrast(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Contrast", "Contrast", "contrast effect applied",
            io.Float.Input("contrast_strength", default=0.25, min=-1.0, max=1.0, step=0.05,
                           tooltip="Controls the intensity of the contrast adjustment. 1.0 is no change, below 1 reduces contrast, above 1 increases contrast."),
            io.Float.Input("midpoint", default=0.5, min=0.0, max=1.0, step=0.05,
                           tooltip="Defines the tonal midpoint for contrast scaling."),
            io.Boolean.Input("localized_contrast", optional=True, default=False,
                             tooltip="Apply contrast enhancement locally to edges and textures."),
        )

    @classmethod
    def execute(cls, image, contrast_strength, midpoint, localized_contrast=False, **_) -> io.NodeOutput:
        contrast_strength, midpoint = map(normalize_list_to_value, (contrast_strength, midpoint))
        return run_filter(cls, image, contrast_effect, contrast_strength=contrast_strength, midpoint=midpoint,
                          localized_contrast=localized_contrast)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Contrast": LF_Contrast,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Contrast": "Contrast",
}
# endregion
