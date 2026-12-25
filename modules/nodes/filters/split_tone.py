from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import split_tone_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_SplitTone
class LF_SplitTone(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_SplitTone", "Split Tone", "split tone effect applied",
            io.String.Input("shadows_tint", default="0066FF",
                            tooltip="Hex colour applied to shadows (e.g. 0066FF)."),
            io.String.Input("highlights_tint", default="FFAA55",
                            tooltip="Hex colour applied to highlights (e.g. FFAA55)."),
            io.Float.Input("balance", default=0.50, min=0.0, max=1.0, step=0.01,
                           tooltip="Luminance pivot. 0 = lift even deep blacks; 1 = tint only the brightest pixels."),
            io.Float.Input("softness", default=0.25, min=0.01, max=0.5, step=0.01,
                           tooltip="Width of the transition band around the balance value."),
            io.Float.Input("intensity", default=0.60, min=0.0, max=2.0, step=0.05,
                           tooltip="Strength of the tint applied."),
            image_tooltip="Base image to colour-grade.",
        )

    @classmethod
    def execute(cls, image, shadows_tint, highlights_tint, balance, softness, intensity, **_) -> io.NodeOutput:
        shadows_tint, highlights_tint, balance, softness, intensity = map(
            normalize_list_to_value, (shadows_tint, highlights_tint, balance, softness, intensity))
        return run_filter(cls, image, split_tone_effect, shadows_tint=shadows_tint, highlights_tint=highlights_tint,
                          balance=balance, softness=softness, intensity=intensity)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SplitTone": LF_SplitTone,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SplitTone": "Split Tone",
}
# endregion
