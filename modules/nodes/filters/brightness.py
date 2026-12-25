from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import brightness_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Brightness
class LF_Brightness(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Brightness", "Brightness", "brightness adjusted",
            io.Float.Input("brightness_strength", default=0.0, min=-1.0, max=1.0, step=0.05,
                           tooltip="Adjust the brightness of the image. Negative values darken, positive values brighten."),
            io.Float.Input("gamma", default=1.0, min=0.1, max=3.0, step=0.1,
                           tooltip="Adjust the gamma correction. Values < 1 brighten shadows, > 1 darken highlights."),
            io.Float.Input("midpoint", optional=True, default=0.5, min=0.0, max=1.0, step=0.05,
                           tooltip="Defines the tonal midpoint for brightness scaling."),
            io.Boolean.Input("localized_brightness", optional=True, default=False,
                             tooltip="Enhance brightness locally in darker regions."),
        )

    @classmethod
    def execute(cls, image, brightness_strength, gamma, midpoint=0.5, localized_brightness=False, **_) -> io.NodeOutput:
        brightness_strength, gamma, midpoint = map(normalize_list_to_value, (brightness_strength, gamma, midpoint))
        return run_filter(cls, image, brightness_effect, brightness_strength=brightness_strength, gamma=gamma,
                          midpoint=midpoint, localized_brightness=localized_brightness)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Brightness": LF_Brightness,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Brightness": "Brightness",
}
# endregion
