from comfy_api.latest import io

from . import (
    CATEGORY,
    choice_input,
    filter_input,
    history_input,
    history_nodes,
    narrowed,
    picked,
    randomize_input,
    seed_input,
    tell_history,
)
from ...utils.constants import Input, SAMPLERS
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_SamplerSelector
class LF_SamplerSelector(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SamplerSelector", "Sampler selector", CATEGORY,
            inputs=[
                choice_input("sampler", SAMPLERS, "Sampler used to generate the image."),
                history_input(),
                randomize_input("Selects a sampler randomly."),
                filter_input("When randomization is active, this field can be used to filter sampler names. Supports wildcards (*)."),
                seed_input(),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                choice_output("combo", SAMPLERS, tooltip="Combo list of samplers."),
                io.String.Output(display_name="string", tooltip="Selected sampler item as a string."),
            ],
        )

    @classmethod
    def execute(cls, sampler, enable_history, randomize, filter, seed, ui_widget="{}", **_) -> io.NodeOutput:
        sampler, enable_history, randomize, filter, seed = map(
            normalize_list_to_value, (sampler, enable_history, randomize, filter, seed))
        nodes = history_nodes(ui_widget)

        if randomize:
            sampler = picked(narrowed(SAMPLERS, filter), seed)

        tell_history(cls, sampler, enable_history, nodes)

        return io.NodeOutput(sampler, sampler)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SamplerSelector": LF_SamplerSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SamplerSelector": "Sampler selector",
}
# endregion
