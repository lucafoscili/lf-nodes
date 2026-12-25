import json
import math

from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_Something2Number
class LF_Something2Number(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_Something2Number", "Convert to number", CATEGORY,
            inputs=[
                JSON.Input("JSON", optional=True, tooltip="JSON value to convert to numbers."),
                io.Boolean.Input("boolean", optional=True, tooltip="Boolean value to convert to numbers."),
                io.String.Input("string", optional=True, tooltip="String value to convert to numbers."),
                io.Int.Input("integer", optional=True, tooltip="Integer value to convert to numbers."),
                io.Float.Input("float", optional=True, tooltip="Float value to convert to numbers."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.Float.Output(display_name="float_sum", tooltip="Sum of all numbers as a float."),
                io.Int.Output(display_name="int_sum", tooltip="Sum of all numbers as an integer."),
                io.Float.Output(display_name="float_list", tooltip="Sum of all numbers as a list of floats.",
                                is_output_list=True),
                io.Int.Output(display_name="int_list", tooltip="Sum of all numbers as a list of integers.",
                              is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, **inputs: Any) -> io.NodeOutput:
        def extract_numbers(data):
            if isinstance(data, bool):
                i_val = 1 if data else 0
                f_val = 1.0 if data else 0.0
                float_values.append(f_val)
                integer_values.append(i_val)
                breakdown.append(f"**boolean** detected => {f_val} (float) {i_val} (int)")
            elif isinstance(data, (int, float)):
                i_val = int(data)
                f_val = float(data)
                float_values.append(f_val)
                integer_values.append(i_val)
                breakdown.append(f"**number** detected => {f_val} (float) {i_val} (int)")
            elif isinstance(data, str):
                try:
                    f_val = float(data.strip())
                    i_val = int(f_val)
                    float_values.append(f_val)
                    integer_values.append(i_val)
                    breakdown.append(f"**string** detected => {f_val} (float) {i_val} (int)")
                except ValueError:
                    try:
                        parsed_json = json.loads(data)
                        extract_numbers(parsed_json)
                    except json.JSONDecodeError:
                        pass
            elif isinstance(data, dict):
                for value in data.values():
                    extract_numbers(value)
            elif isinstance(data, (list, tuple, set)):
                for item in data:
                    extract_numbers(item)

        empty = "*Empty*"
        float_values: list[float] = []
        integer_values: list[int] = []
        breakdown: list[str] = []

        for value in inputs.values():  # every input, in the order they come in
            extract_numbers(value)

        float_sum = math.fsum(float_values)  # to the last digit, whichever Python adds: 10.3 and not 10.299999999999999
        integer_sum = sum(integer_values)

        float_log = "\n".join([str(val) for val in float_values]) if float_values else empty
        int_log = "\n".join([str(val) for val in integer_values]) if integer_values else empty
        breakdown_log = "\n".join([f"{i+1}. {val}" for i, val in enumerate(breakdown)]) if breakdown else empty

        log = f"""## Result:
  **Float sum: {str(float_sum)}**
  **Integer sum: {str(integer_sum)}**

## List of floats:
  {float_log}

## List of integers:
  {int_log}

## Breakdown:

  {breakdown_log}
    """

        tell(cls, {"value": log})

        return io.NodeOutput(float_sum, integer_sum, float_values, integer_values)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Something2Number": LF_Something2Number,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Something2Number": "Convert to number",
}
# endregion
