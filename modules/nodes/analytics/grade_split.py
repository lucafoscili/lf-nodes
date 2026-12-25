"""How much of the change between two registered renders a colour grade explains, and what is left."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_output_image
from ...utils.helpers.tone import as_rgb, grade_split
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.image_regions import single_image
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_GradeSplit(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_GradeSplit", "Grade split", CATEGORY,
            inputs=[
                io.Image.Input("before", tooltip="Exactly one render: the scene before the change."),
                io.Image.Input("after", tooltip="Exactly one registered render of the same scene after it, same size."),
                io.Int.Input("lut_size", default=32, min=2, max=64, tooltip="Cells per channel of the whole-frame colour lookup."),
                io.Int.Input("local_size", default=16, min=2, max=32, tooltip="Cells per channel, and of neighbourhood luma, of the local lookup."),
                io.Float.Input("local_sigma", default=1 / 60, min=0.001, max=0.5, step=0.001, tooltip="Neighbourhood blur as a share of the width."),
                io.Float.Input("fine_sigma", default=2.0, min=0.5, max=64.0, step=0.5, tooltip="Blur in pixels separating fine from mid detail."),
                io.Float.Input("coarse_sigma", default=16.0, min=1.0, max=256.0, step=1.0, tooltip="Blur in pixels separating mid detail from coarse light."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                JSON.Output(display_name="report", tooltip="lf.grade-split.v1: shares explained by one colour lookup and by a neighbourhood-keyed one, spatial bands of the change and of what is left, tone curve and saturation per band."),
                io.Image.Output(display_name="change", tooltip="The change in luma, after minus before: grey none, red brighter, blue darker, full at a quarter."),
                io.Image.Output(display_name="left", tooltip="What the local lookup leaves, in the same colours: the part only geometry, light and materials explain."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, before=None, after=None, lut_size=32, local_size=16, local_sigma=1 / 60, fine_sigma=2.0,
                coarse_sigma=16.0, **_) -> io.NodeOutput:
        before_image, after_image = single_image(before, "before"), single_image(after, "after")
        report, change, left = grade_split(
            as_rgb(before_image, "before"), as_rgb(after_image, "after"), lut_size=int(lut_size),
            local_size=int(local_size), local_sigma=float(local_sigma), fine_sigma=float(fine_sigma),
            coarse_sigma=float(coarse_sigma))
        explained = report["explained"]
        title = (f"grade {100 * explained['grade']:.1f}% | +local {100 * explained['local_adds']:.1f}% | "
                 f"left coarse {100 * report['left_bands']['coarse']:.0f}%")
        dataset = {"nodes": [
            create_cached_compare_node(before_image, after_image, index=0, title="before / after"),
            create_cached_compare_node(change, left, index=1, title=f"change / left | {title}"),
        ]}
        payload = {"dataset": dataset, "report": report}
        return io.NodeOutput(report, normalize_output_image([change])[0][0], normalize_output_image([left])[0][0],
                             ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_GradeSplit": LF_GradeSplit}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_GradeSplit": "Grade split"}
