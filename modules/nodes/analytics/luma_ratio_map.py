"""Where a change of light lands between two registered renders: the per-pixel luma ratio and its band medians."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_output_image
from ...utils.helpers.tone import DEFAULT_EDGES, as_rgb, luma_ratio_map
from ...utils.helpers.tone.common import binary_masks
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.image_regions import single_image
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_LumaRatioMap(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LumaRatioMap", "Luma ratio map", CATEGORY,
            inputs=[
                io.Image.Input("before", tooltip="Exactly one render: the scene before the change."),
                io.Image.Input("after", tooltip="Exactly one registered render of the same scene after it, same size."),
                io.Float.Input("sigma", default=3.0, min=0.0, max=64.0, step=0.5, tooltip="Blur in pixels before the ratio, so texture does not read as light."),
                io.Float.Input("floor", default=0.03, min=0.001, max=0.5, step=0.001, tooltip="Before luma under which a pixel is left out."),
                io.String.Input("band_edges", default=",".join(f"{edge:g}" for edge in DEFAULT_EDGES), tooltip="Comma-separated, increasing before-luma band edges."),
                io.Float.Input("stops", default=1.0, min=0.1, max=8.0, step=0.1, tooltip="Stops at which the picture's colour is full."),
                io.Mask.Input("mask", optional=True, tooltip="One mask at the images' size: each band reports outside and inside it."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                JSON.Output(display_name="report", tooltip="lf.luma-ratio-map.v1: the after/before luma ratio's median per band of before luma, outside and inside the mask."),
                io.Image.Output(display_name="ratio_map", tooltip="Grey unchanged, orange brighter, blue darker (full at the chosen stops), black left out."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, before=None, after=None, sigma=3.0, floor=0.03, band_edges="", stops=1.0, mask=None,
                **_) -> io.NodeOutput:
        before_image, after_image = single_image(before, "before"), single_image(after, "after")
        inside = None
        if mask is not None:
            inside = binary_masks(mask)
            if inside.ndim == 3:
                if inside.shape[0] != 1:
                    raise ValueError(f"mask must be one mask, not a batch of {inside.shape[0]}.")
                inside = inside[0]
        report, picture = luma_ratio_map(
            as_rgb(before_image, "before"), as_rgb(after_image, "after"), mask=inside, sigma=float(sigma),
            floor=float(floor), edges=band_edges or DEFAULT_EDGES, stops=float(stops))
        darkest, brightest = report["darkest"], report["brightest"]
        title = "ratio map"
        if darkest is not None:
            title += f" | darkest band x{darkest:.2f} | brightest x{brightest:.2f}"
        dataset = {"nodes": [create_cached_compare_node(after_image, picture, index=0, title=title)]}
        payload = {"dataset": dataset, "report": report}
        return io.NodeOutput(report, normalize_output_image([picture])[0][0], ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_LumaRatioMap": LF_LumaRatioMap}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_LumaRatioMap": "Luma ratio map"}
