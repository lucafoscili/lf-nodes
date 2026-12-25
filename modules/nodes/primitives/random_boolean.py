import random

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

# region LF_RandomBoolean
class LF_RandomBoolean(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RandomBoolean", "Random boolean", CATEGORY,
            inputs=[
                io.Float.Input("chance_true", default=50.0, step=1, min=0, max=100,
                               tooltip="Percentage chance for True output, 0-100."),
                ui_widget(Input.LF_PROGRESSBAR),
            ],
            outputs=[
                io.Boolean.Output(display_name="boolean", tooltip="Randomly selected boolean value."),
                io.Boolean.Output(display_name="boolean_list", tooltip="Randomly selected boolean value as a list.",
                                  is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, chance_true, **_) -> io.NodeOutput:
        percentage = max(0, min(100, normalize_list_to_value(chance_true)))
        random_value = random.uniform(0, 100)

        result = random_value <= percentage

        tell(cls, {"bool": result, "roll": random_value})

        return io.NodeOutput(result, [result])

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("NaN")
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_RandomBoolean": LF_RandomBoolean,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_RandomBoolean": "Random boolean",
}
# endregion
