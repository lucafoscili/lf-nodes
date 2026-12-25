import random

from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import lf_schema, tell, ui_widget

ORDINALS = ("third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")

# region LF_WallOfText
class LF_WallOfText(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_WallOfText", "Wall of text", CATEGORY,
            inputs=[
                io.String.Input("separator", default=", ", tooltip="Character(s) separating each string apart."),
                io.String.Input("text_1", default="", tooltip="The first required string."),
                io.String.Input("text_2", default="", tooltip="The second required string."),
                *(io.String.Input(f"text_{index}", optional=True, default="", force_input=True,
                                  tooltip=f"The {ordinal} optional string.")
                  for index, ordinal in enumerate(ORDINALS, start=3)),
                io.Boolean.Input("shuffle_inputs", optional=True, default=False,
                                 tooltip="Toggle shuffling of input strings."),
                io.Int.Input("seed", optional=True, default=42, max=INT_MAX,
                             tooltip="Seed to control the randomness of the shuffling."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Combined text output."),
                io.String.Output(display_name="string_list", tooltip="Combined text output as a list.",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, separator="", shuffle_inputs=False, seed=42, **inputs: Any) -> io.NodeOutput:
        texts: list[str] = [normalize_list_to_value(inputs.get(f"text_{i}", "")) for i in range(1, 11)]

        if len(texts) > 1:
            if shuffle_inputs:
                random.seed(seed)
                random.shuffle(texts)
            wall_of_text = separator.join([text for text in texts if text])
        else:
            wall_of_text = texts[0]

        tell(cls, {"value": wall_of_text})

        return io.NodeOutput(wall_of_text, [wall_of_text])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_WallOfText": LF_WallOfText
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_WallOfText": "Wall of text"
}
# endregion
