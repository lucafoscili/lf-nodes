import json

from itertools import combinations
from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.node import JSON, lf_schema, show, ui_widget

# The kinds that can be joined, and an output for each set of them: the outputs' order is what saved workflows link by.
INPUT_KEYS = ("json", "boolean", "float", "integer")
COMBINATIONS = tuple("_".join(combo) for size in range(1, len(INPUT_KEYS) + 1)
                     for combo in combinations(INPUT_KEYS, size))

# region LF_Something2String
class LF_Something2String(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_Something2String", "Convert to string", CATEGORY,
            inputs=[
                io.String.Input("separator", default=", ", tooltip="Character(s) separating each string apart."),
                JSON.Input("json", optional=True, tooltip="JSON value to convert to string."),
                io.Boolean.Input("boolean", optional=True, tooltip="Boolean value to convert to string."),
                io.Float.Input("float", optional=True, tooltip="Float value to convert to string."),
                io.Int.Input("integer", optional=True, tooltip="Integer value to convert to string."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name=name, tooltip="String joined from the connected input combination.")
                for name in COMBINATIONS
            ],
        )

    @classmethod
    def execute(cls, separator=", ", **inputs: Any) -> io.NodeOutput:
        def flatten_input(input_item):
            if isinstance(input_item, list):
                return [str(sub_item) for item in input_item for sub_item in flatten_input(item)]
            elif isinstance(input_item, (dict, bool, float, int)):
                try:
                    flattened_value = json.dumps(input_item, ensure_ascii=False)
                except Exception:
                    flattened_value = str(input_item)

                breakdown.append(f"**{type(input_item).__name__}** detected => {flattened_value}")
                return [flattened_value]
            elif input_item is not None:
                flattened_value = str(input_item)
                breakdown.append(f"**string** detected => {flattened_value}")
                return [flattened_value]
            return []

        breakdown: list[str] = []
        results: list[str] = []
        combination_logs: list[str] = []

        for combo_name in COMBINATIONS:
            items = combo_name.split("_")
            flattened_combo = []

            for item in items:
                if item in inputs:
                    flattened_combo.extend(flatten_input(inputs[item]))

            combined_string = separator.join(flattened_combo)
            results.append(combined_string)
            combination_logs.append(f"**{combo_name}** => {combined_string}")

        flattened_log = "\n".join([f"{i+1}. {val}" for i, val in enumerate(breakdown)]) if breakdown else "*Empty*"
        combinations_log = "\n".join([f"{i+1}. {val}" for i, val in enumerate(combination_logs)]) if combination_logs else "*Empty*"

        log = f"""## Breakdown

{flattened_log}

## Combination Results:
{combinations_log}
        """

        return io.NodeOutput(*results, ui=show(cls, {"value": log}))
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Something2String": LF_Something2String,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Something2String": "Convert to string",
}
# endregion
