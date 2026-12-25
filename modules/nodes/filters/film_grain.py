from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import film_grain_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_FilmGrain
class LF_FilmGrain(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_FilmGrain", "Film grain", "film grain effect applied",
            io.Float.Input("intensity", default=0.5, min=0.0, max=1.0, step=0.05,
                           tooltip="Controls the strength of the film grain effect."),
            io.Float.Input("size", default=1.0, min=0.5, max=5.0, step=0.1,
                           tooltip="Controls the size of the grain. Smaller values = finer grain."),
            io.String.Input("tint", default="FFFFFF", tooltip="Hexadecimal color (default is FFFFFF for no tint)."),
            io.Boolean.Input("soft_blend", default=False, tooltip="If True, uses a soft blending mode for the grain."),
        )

    @classmethod
    def execute(cls, image, intensity, size, tint, soft_blend, **_) -> io.NodeOutput:
        intensity, size, tint, soft_blend = map(normalize_list_to_value, (intensity, size, tint, soft_blend))
        return run_filter(cls, image, film_grain_effect, intensity=intensity, size=size, tint=tint,
                          soft_blend=soft_blend)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_FilmGrain": LF_FilmGrain,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_FilmGrain": "Film grain",
}
# endregion
