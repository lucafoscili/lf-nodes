from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.constants import VIGNETTE_SHAPE_COMBO
from ...utils.filters import vignette_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Vignette
class LF_Vignette(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Vignette", "Vignette", "vignette effect applied",
            io.Float.Input("intensity", default=0.5, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the darkness of the vignette effect. Higher values mean darker edges."),
            io.Float.Input("radius", default=0.75, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the size of the vignette effect. Lower values mean a smaller vignette."),
            io.Combo.Input("shape", options=VIGNETTE_SHAPE_COMBO, default="elliptical",
                           tooltip="Selects the shape of the vignette effect."),
            io.String.Input("color", default="000000",
                            tooltip="Color to use for padding if 'pad' mode is selected (hexadecimal)."),
        )

    @classmethod
    def execute(cls, image, intensity, radius, shape, color, **_) -> io.NodeOutput:
        intensity, radius, shape, color = map(normalize_list_to_value, (intensity, radius, shape, color))
        return run_filter(cls, image, vignette_effect, intensity=intensity, radius=radius, shape=shape, color=color)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Vignette": LF_Vignette,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Vignette": "Vignette",
}
# endregion
