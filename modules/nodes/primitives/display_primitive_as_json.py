from typing import Any

from comfy_api.latest import io

from . import display_schema
from ...utils.constants import INT_MAX
from ...utils.helpers.logic import normalize_input_list
from ...utils.node import JSON, tell

# region LF_DisplayPrimitiveAsJSON
class LF_DisplayPrimitiveAsJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return display_schema(
            "LF_DisplayPrimitiveAsJSON", "Display primitive as JSON",
            io.Int.Input("integer", optional=True, default=0, force_input=True, max=INT_MAX, tooltip="Integer value."),
            io.Float.Input("float", optional=True, default=0.0, force_input=True, step=0.1, tooltip="Float value."),
            io.String.Input("string", optional=True, default="", force_input=True, tooltip="String value."),
            io.Boolean.Input("boolean", optional=True, default=False, force_input=True, tooltip="Boolean value."),
            outputs=[
                JSON.Output(display_name="json",
                            tooltip="Dataset containing the supplied primitive values grouped by type."),
            ],
        )

    @classmethod
    def execute(cls, **inputs: Any) -> io.NodeOutput:
        nodes: list[dict] = []
        dataset: dict = {"nodes": nodes}

        for kind in ("boolean", "float", "integer", "string"):
            for idx, value in enumerate(normalize_input_list(inputs.get(kind)) or []):
                shown = value if kind == "string" else str(value)
                nodes.append({
                    "children": [{"id": f"{kind}_{idx}", "value": shown}],
                    "description": shown, "id": f"{kind}_{idx}", "value": kind
                })

        tell(cls, {"value": dataset})

        return io.NodeOutput(dataset)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DisplayPrimitiveAsJSON": LF_DisplayPrimitiveAsJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DisplayPrimitiveAsJSON": "Display primitive as JSON",
}
# endregion
