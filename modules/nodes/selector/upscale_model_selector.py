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
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_UpscaleModelSelector
class LF_UpscaleModelSelector(io.ComfyNode):
    initial_list: list[str] = []

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_UpscaleModelSelector", "Upscale model selector", CATEGORY,
            inputs=[
                choice_input("upscale_model", cls.initial_list, "Upscale model used to upscale the image."),
                history_input(),
                randomize_input("Selects a scheduler randomly."),
                filter_input("When randomization is active, this field can be used to filter upscale models names. Supports wildcards (*)."),
                seed_input(),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                choice_output("combo", cls.initial_list, tooltip="Combo list of upscale models."),
                io.String.Output(display_name="string", tooltip="Selected upscale model item as a string."),
            ],
        )

    @classmethod
    def execute(cls, upscale_model, enable_history, randomize, filter, seed, ui_widget="{}", **_) -> io.NodeOutput:
        upscale_model, enable_history, randomize, filter, seed = map(
            normalize_list_to_value, (upscale_model, enable_history, randomize, filter, seed))
        nodes = history_nodes(ui_widget)

        if randomize:
            upscale_model = picked(narrowed(get_comfy_list("upscale_models"), filter), seed)

        tell_history(cls, upscale_model, enable_history, nodes)

        return io.NodeOutput(upscale_model, upscale_model)
# endregion

_UPSCALE_MODEL_SELECTOR_LIST = register_selector_list(
    LF_UpscaleModelSelector,
    lambda: get_comfy_list("upscale_models"),
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_UpscaleModelSelector": LF_UpscaleModelSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_UpscaleModelSelector": "Upscale model selector",
}
# endregion
