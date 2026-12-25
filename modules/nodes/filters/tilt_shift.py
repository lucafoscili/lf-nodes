from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.constants import BLUR_FEATHER_COMBO, TILT_SHIFT_ORIENTATION_COMBO
from ...utils.filters import tilt_shift_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_TiltShift
class LF_TiltShift(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_TiltShift", "Tilt Shift", "tilt-shift effect applied",
            io.Float.Input("focus_position", default=0.5, min=0.0, max=1.0, step=0.01,
                           tooltip="Vertical centre of sharp band (0 = top, 1 = bottom)."),
            io.Float.Input("focus_size", default=0.25, min=0.05, max=0.9, step=0.01,
                           tooltip="Height of sharp zone as fraction of image."),
            io.Int.Input("blur_radius", default=25, min=3, max=151, step=2,
                         tooltip="Gaussian radius for out-of-focus areas."),
            io.Combo.Input("feather", options=BLUR_FEATHER_COMBO, default="smooth",
                           tooltip="Fall-off curve of blur vs distance."),
            io.Combo.Input("orientation", optional=True, options=TILT_SHIFT_ORIENTATION_COMBO, default="horizontal",
                           tooltip="Direction of the focus band."),
            image_tooltip="Image to miniature-ify.",
        )

    @classmethod
    def execute(cls, image, focus_position, focus_size, blur_radius, feather, orientation="horizontal",
                **_) -> io.NodeOutput:
        focus_position, focus_size, blur_radius, feather, orientation = map(
            normalize_list_to_value, (focus_position, focus_size, blur_radius, feather, orientation))
        return run_filter(cls, image, tilt_shift_effect, focus_position=focus_position, focus_size=focus_size,
                          blur_radius=blur_radius, feather=feather, orient=orientation)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_TiltShift": LF_TiltShift,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_TiltShift": "Tilt Shift",
}
# endregion
