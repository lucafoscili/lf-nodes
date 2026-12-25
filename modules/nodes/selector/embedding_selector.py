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
from ._prompt import embedding_prompt, stacked
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_EmbeddingSelector
class LF_EmbeddingSelector(ModelSelector, io.ComfyNode):
    initial_list: list[str] = []

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_EmbeddingSelector", "Embedding selector", CATEGORY,
            inputs=[
                choice_input("embedding", cls.initial_list, "Embedding to use."),
                civitai_input(),
                weight_input("Embedding's weight."),
                randomize_input("Selects an embedding randomly from your embeddings directory."),
                # said out loud: ComfyUI counts saved values, and with a socket like the stack it miscounts a seed's own choice
                seed_input(control_after_generate=True),
                filter_input("When randomization is active, this field can be used to filter embedding file names. Supports wildcards (*)."),
                stack_input("embedding_stack", "Optional string usable to concatenate subsequent selector nodes."),
                ui_widget(Input.LF_CARD),
            ],
            outputs=[
                choice_output("combo", cls.initial_list, tooltip="Combo list of embeddings."),
                io.String.Output(display_name="prompt", tooltip="Selected embedding item as a prompt string."),
                io.String.Output(display_name="string", tooltip="Selected embedding item as a string."),
                io.String.Output(display_name="path", tooltip="Path to the selected embedding."),
                io.Image.Output(display_name="image", tooltip="Cover image of the selected embedding."),
            ],
        )

    @classmethod
    def execute(cls, embedding, get_civitai_info, weight, randomize, seed, filter, embedding_stack="",
                **_) -> io.NodeOutput:
        embedding, get_civitai_info, weight, randomize, seed, filter, embedding_stack = map(
            normalize_list_to_value,
            (embedding, get_civitai_info, weight, randomize, seed, filter, embedding_stack))
        embedding = chosen(embedding)

        if not embedding and not randomize:
            cls.show_no_card()
            return io.NodeOutput(None, embedding_stack, "", "", None)

        if randomize:
            embedding = picked(narrowed(get_comfy_list("embeddings"), filter), seed)

        metadata = cls.show_card("embedding", embedding, "embeddings", get_civitai_info)
        name = metadata.get("model_name") or embedding

        return io.NodeOutput(
            embedding,
            stacked(embedding_prompt(name, weight), embedding_stack),
            name,
            metadata.get("model_path"),
            metadata.get("model_cover"),
        )
# endregion

_EMBEDDING_SELECTOR_LIST = register_selector_list(
    LF_EmbeddingSelector,
    lambda: get_comfy_list("embeddings"),
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_EmbeddingSelector": LF_EmbeddingSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_EmbeddingSelector": "Embedding selector",
}
# endregion
