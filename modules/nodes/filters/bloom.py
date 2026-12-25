from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import bloom_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Bloom
class LF_Bloom(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Bloom", "Bloom", "bloom effect applied",
            io.Float.Input("threshold", default=0.80, min=0.00, max=1.00, step=0.01, tooltip=(
                "Bright-pass cutoff.\n"
                "‣ 0 = everything glows • 1 = nothing glows\n"
                "‣ For dim scenes start around **0.15-0.35**; for high-key images **0.65-0.85**.\n"
                "Accepts 0-1 *or* 0-255 (e.g. 200 ≈ 0.78)."
            )),
            io.Int.Input("radius", default=15, min=3, max=127, step=2, tooltip=(
                "Blur radius in **pixels** (odd numbers only).\n"
                "Bigger radius → softer, more cinematic glow.\n"
                "A value ~1-2 % of image width is a good starting point."
            )),
            io.Float.Input("intensity", default=0.60, min=0.00, max=2.00, step=0.05, tooltip=(
                "How strong the bloom reads after compositing.\n"
                "1.0 = add the blurred highlights at full strength.\n"
                "< 1.0 softens; > 1.0 exaggerates (can wash out mid-tones)."
            )),
            io.String.Input("tint", optional=True, default="FFFFFF", tooltip=(
                "Hex colour for the glow (e.g. FFCCAA).\n"
                "Pure white **FFFFFF** keeps original hue."
            )),
            image_tooltip=(
                "Source frame to receive the glow.\n"
                "Tip ▸ Works best if the image is already at final resolution; "
                "up-res after blooming can soften the effect."
            ),
        )

    @classmethod
    def execute(cls, image, threshold, radius, intensity, tint="FFFFFF", **_) -> io.NodeOutput:
        threshold, radius, intensity, tint = map(normalize_list_to_value, (threshold, radius, intensity, tint))
        return run_filter(cls, image, bloom_effect, threshold=threshold, radius=radius, intensity=intensity, tint=tint)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Bloom": LF_Bloom,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Bloom": "Bloom",
}
# endregion
