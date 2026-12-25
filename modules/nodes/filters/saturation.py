from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import saturation_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Saturation
class LF_Saturation(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Saturation", "Saturation", "saturation effect applied",
            io.Float.Input("intensity", default=1.2, min=0.0, max=5.0, step=0.1,
                           tooltip="1.0 = no change, <1 = desat, >1 = saturation boost."),
        )

    @classmethod
    def execute(cls, image, intensity, **_) -> io.NodeOutput:
        return run_filter(cls, image, saturation_effect, intensity=normalize_list_to_value(intensity))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Saturation": LF_Saturation,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Saturation": "Saturation",
}
# endregion
