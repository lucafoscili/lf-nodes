from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import vibrance_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Vibrance
class LF_Vibrance(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Vibrance", "Vibrance", "vibrance effect applied",
            io.Float.Input("intensity", default=0.6, min=-1.0, max=2.0, step=0.05,
                           tooltip="Negative = tame colours, positive = boost muted hues"),
            io.Boolean.Input("protect_skin", optional=True, default=True,
                             tooltip="Less push on hue-range 15-50° (common skin)"),
            io.Boolean.Input("clip_soft", optional=True, default=True,
                             tooltip="Roll saturation off near max to avoid clipping"),
        )

    @classmethod
    def execute(cls, image, intensity, protect_skin=True, clip_soft=True, **_) -> io.NodeOutput:
        intensity, protect_skin, clip_soft = map(normalize_list_to_value, (intensity, protect_skin, clip_soft))
        return run_filter(cls, image, vibrance_effect, intensity=intensity, protect_skin=protect_skin,
                          clip_soft=clip_soft)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Vibrance": LF_Vibrance,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Vibrance": "Vibrance",
}
# endregion
