from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import desaturate_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Desaturation
class LF_Desaturation(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Desaturation", "Desaturation", "desaturation effect applied",
            io.Float.Input("global_level", default=0.5, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the total intensity of the desaturation. 0 is no effect, 1 is fully desaturated."),
            io.Float.Input("r_channel", default=1, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the intensity of the red channel desaturation relative to the total strength of the filter."),
            io.Float.Input("g_channel", default=1, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the intensity of the green channel desaturation relative to the total strength of the filter."),
            io.Float.Input("b_channel", default=1, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the intensity of the blue channel desaturation relative to the total strength of the filter."),
        )

    @classmethod
    def execute(cls, image, global_level, r_channel, g_channel, b_channel, **_) -> io.NodeOutput:
        global_level, *channel_levels = map(normalize_list_to_value, (global_level, r_channel, g_channel, b_channel))
        return run_filter(cls, image, desaturate_effect, global_level=global_level, channel_levels=channel_levels)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Desaturation": LF_Desaturation,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Desaturation": "Desaturation",
}
# endregion
