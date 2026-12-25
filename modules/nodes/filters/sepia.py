from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import sepia_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Sepia
class LF_Sepia(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Sepia", "Sepia", "sepia effect applied",
            io.Float.Input("intensity", default=0.5, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the strength of the sepia effect."),
        )

    @classmethod
    def execute(cls, image, intensity, **_) -> io.NodeOutput:
        return run_filter(cls, image, sepia_effect, intensity=normalize_list_to_value(intensity))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Sepia": LF_Sepia,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Sepia": "Sepia",
}
# endregion
