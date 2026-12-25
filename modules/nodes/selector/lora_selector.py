from comfy_api.latest import io

from . import (
    CATEGORY,
    choice_input,
    chosen,
    civitai_input,
    filter_input,
    ModelSelector,
    narrowed,
    picked,
    randomize_input,
    seed_input,
    stack_input,
    weight_input,
)
from ._prompt import lora_tag, stacked
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_LoraSelector
class LF_LoraSelector(ModelSelector, io.ComfyNode):
    initial_list: list[str] = []

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoraSelector", "LoRA selector", CATEGORY,
            inputs=[
                choice_input("lora", cls.initial_list, "Lora model to use."),
                civitai_input(),
                weight_input("Lora weight."),
                randomize_input("Selects a Lora randomly from your loras directory."),
                filter_input("When randomization is active, this field can be used to filter Lora file names. Supports wildcards (*)."),
                # said out loud: ComfyUI counts saved values, and with a socket like the stack it miscounts a seed's own choice
                seed_input(control_after_generate=True),
                stack_input("lora_stack", "Optional string usable to concatenate subsequent selector nodes."),
                ui_widget(Input.LF_CARD),
            ],
            outputs=[
                choice_output("lora", cls.initial_list, tooltip="Selected LoRA item as a combo."),
                io.String.Output(display_name="lora_tag",
                                 tooltip="Prompt-ready LoRA tag with its weight and optional stacked tags."),
                io.String.Output(display_name="lora_name", tooltip="Selected LoRA model name."),
                io.String.Output(display_name="model_path", tooltip="File path of the LoRA."),
                io.Image.Output(display_name="model_cover", tooltip="Image of the LoRA (when available)."),
            ],
        )

    @classmethod
    def execute(cls, lora, get_civitai_info, weight, randomize, filter, seed, lora_stack="", **_) -> io.NodeOutput:
        lora, get_civitai_info, weight, randomize, filter, seed, lora_stack = map(
            normalize_list_to_value, (lora, get_civitai_info, weight, randomize, filter, seed, lora_stack))
        lora = chosen(lora)

        if not lora and not randomize:
            cls.show_no_card()
            return io.NodeOutput(None, lora_stack, "", "", None)

        if randomize:
            lora = picked(narrowed(get_comfy_list("loras"), filter), seed)

        metadata = cls.show_card("lora", lora, "loras", get_civitai_info)
        name = metadata.get("model_name") or lora

        return io.NodeOutput(
            lora,
            stacked(lora_tag(name, weight), lora_stack),
            name,
            metadata.get("model_path"),
            metadata.get("model_cover"),
        )
# endregion

_LORA_SELECTOR_LIST = register_selector_list(
    LF_LoraSelector,
    lambda: get_comfy_list("loras"),
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoraSelector": LF_LoraSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoraSelector": "LoRA selector",
}
# endregion
