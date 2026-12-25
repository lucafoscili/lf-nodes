from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.filters import line_effect
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Line
class LF_Line(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return filter_schema(
            "LF_Line", "Line", "line effect applied",
            io.Float.Input("start_x", default=0.5, min=0, max=1,
                           tooltip="Horizontal position to begin the line drawing, expressed as a value between 0 and 1."),
            io.Float.Input("start_y", default=0, min=0, max=1,
                           tooltip="Vertical position to begin the line drawing, expressed as a value between 0 and 1."),
            io.Float.Input("end_x", default=0.5, min=0, max=1,
                           tooltip="Horizontal position to end the line drawing, expressed as a value between 0 and 1."),
            io.Float.Input("end_y", default=1, min=0, max=1,
                           tooltip="Vertical position to end the line drawing, expressed as a value between 0 and 1."),
            io.Int.Input("size", default=10, min=1, max=500, step=1, tooltip="Diameter of the line in pixels."),
            io.String.Input("color", default="FF0000", tooltip="Hex color of the line."),
            io.Float.Input("opacity", default=1.0, min=0.0, max=1.0, step=0.01, tooltip="Opacity of the line."),
            io.Boolean.Input("smooth", default=False, tooltip="Draws a smooth line."),
            io.Float.Input("mid_x", optional=True, default=0.25, min=0, max=1,
                           tooltip="Horizontal midpoint of the line, expressed as a value between 0 and 1."),
            io.Float.Input("mid_y", optional=True, default=0.25, min=0, max=1,
                           tooltip="Vertical midpoint of the line, expressed as a value between 0 and 1."),
            image_tooltip="Input image tensor to draw a line upon.",
        )

    @classmethod
    def execute(cls, image, start_x, start_y, end_x, end_y, size, color, opacity, smooth, **optional) -> io.NodeOutput:
        start_x, start_y, end_x, end_y, size, color, opacity, smooth = map(
            normalize_list_to_value, (start_x, start_y, end_x, end_y, size, color, opacity, smooth))

        points = [(start_x, start_y)]
        if smooth:
            # A middle point the graph leaves out lies halfway between the two ends, not at its widget's default.
            points.append((normalize_list_to_value(optional.get("mid_x", (start_x + end_x) / 2)),
                           normalize_list_to_value(optional.get("mid_y", (start_y + end_y) / 2))))
        points.append((end_x, end_y))

        return run_filter(cls, image, line_effect, points=points, size=size, color=color, opacity=opacity,
                          smooth=smooth)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Line": LF_Line,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Line": "Line",
}
# endregion
