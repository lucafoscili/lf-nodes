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
from ._prompt import embedding_prompt, lora_tag, stacked
from ...utils.constants import Input
from ...utils.helpers.api import process_model_async
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import dataset_from_metadata, normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_LoraAndEmbeddingSelector
class LF_LoraAndEmbeddingSelector(ModelSelector, io.ComfyNode):
    initial_emb_list: list[str] = []
    initial_lora_list: list[str] = []

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoraAndEmbeddingSelector", "LoRA and embedding selector", CATEGORY,
            inputs=[
                choice_input("lora", cls.initial_lora_list,
                             "Lora model to use, it will also select the embedding with the same name."),
                civitai_input("Attempts to retrieve more info about the models from CivitAI."),
                weight_input("Lora and embedding weights."),
                randomize_input("Selects a combination of Lora and Embedding randomly from your directories."),
                filter_input("When randomization is active, this field can be used to filter file names. Supports wildcards (*)."),
                seed_input(),
                stack_input("lora_stack", "Optional string usable to concatenate subsequent Lora selector nodes."),
                stack_input("embedding_stack",
                            "Optional string usable to concatenate subsequent embedding selector nodes."),
                ui_widget(Input.LF_CARD),
            ],
            outputs=[
                choice_output("lora_combo", cls.initial_lora_list, tooltip="Combo list of LoRAs."),
                choice_output("emb_combo", cls.initial_emb_list, tooltip="Combo list of embeddings."),
                io.String.Output(display_name="lora_tag", tooltip="Selected LoRA item as a tag."),
                io.String.Output(display_name="emb_prompt", tooltip="Selected embedding item as a prompt string."),
                io.String.Output(display_name="lora_string", tooltip="Selected LoRA item as a string."),
                io.String.Output(display_name="emb_string", tooltip="Selected embedding item as a string."),
                io.String.Output(display_name="lora_path", tooltip="Path to the selected LoRA."),
                io.String.Output(display_name="emb_path", tooltip="Path to the selected embedding."),
                io.Image.Output(display_name="lora_image", tooltip="Cover image of the selected LoRA."),
                io.Image.Output(display_name="emb_image", tooltip="Cover image of the selected embedding."),
            ],
        )

    @classmethod
    def execute(cls, lora, get_civitai_info, weight, randomize, filter, seed, lora_stack="", embedding_stack="",
                **_) -> io.NodeOutput:
        lora, get_civitai_info, weight, randomize, filter, seed, lora_stack, embedding_stack = map(
            normalize_list_to_value,
            (lora, get_civitai_info, weight, randomize, filter, seed, lora_stack, embedding_stack))
        lora = chosen(lora)

        if not lora and not randomize:
            cls.show_no_card()
            return io.NodeOutput(None, None, lora_stack, embedding_stack, "", "", "", "", None, None)

        embeddings = get_comfy_list("embeddings")
        if randomize:
            lora = picked(narrowed(get_comfy_list("loras"), filter), seed)

        embedding = lora
        if embedding not in embeddings:
            raise ValueError(f"Not found an embedding named {lora}")

        l_metadata, e_metadata = cls.show_cards(lora, get_civitai_info)
        l_name = l_metadata.get("model_name") or lora
        e_name = e_metadata.get("model_name") or embedding

        return io.NodeOutput(
            lora,
            embedding,
            stacked(lora_tag(l_name, weight), lora_stack),
            stacked(embedding_prompt(e_name, weight), embedding_stack),
            l_name,
            e_name,
            l_metadata.get("model_path"),
            e_metadata.get("model_path"),
            l_metadata.get("model_cover"),
            e_metadata.get("model_cover"),
        )

    @classmethod
    def show_cards(cls, name: str, get_civitai_info: bool) -> tuple[dict, dict]:
        """The metadata of the LoRA and of the embedding of one ``name``, both their cards shown in one payload."""

        wanted = bool(get_civitai_info)
        send = cls.later_sender()
        found: dict[str, dict | None] = {"lora": None, "embedding": None}

        def paths(metadata: dict) -> tuple:
            return tuple(one.get("model_path") if one else None for one in metadata.values())

        def remember() -> None:
            pair = paths(found)
            cls.remember(pair if any(pair) else None)

        def send_cards() -> None:
            if None in found.values():
                return
            cards = [(metadata, *dataset_from_metadata(metadata)) for metadata in found.values()]
            send({
                "datasets": [dataset for _, dataset, _ in cards],
                # unlike a card of one file, these say "Unknown" for a hash not yet worked out
                "hashes": [hash_value for _, _, hash_value in cards],
                "apiFlags": [cls.asks_civitai(metadata, hash_value, wanted) for metadata, _, hash_value in cards],
                "paths": [metadata.get("model_path") or "" for metadata, _, _ in cards],
            })

        def arrival(kind: str):
            def on_complete(ready: dict) -> None:
                # The node may have given another pair while this one was hashed.
                current = cls.remembered()
                if current and current != paths({**found, kind: ready}):
                    return
                found[kind] = ready
                remember()
                send_cards()

            return on_complete

        hears = bool(cls.hidden.unique_id and name)
        for kind, folder in (("lora", "loras"), ("embedding", "embeddings")):
            found[kind] = process_model_async(kind, name, folder, on_complete=arrival(kind) if hears else None)
        remember()
        send_cards()

        return found["lora"], found["embedding"]
# endregion

_LORA_AND_EMBEDDING_LORA_LIST = register_selector_list(
    LF_LoraAndEmbeddingSelector,
    lambda: get_comfy_list("loras"),
    attr_name="initial_lora_list",
    return_index=0,
)
_LORA_AND_EMBEDDING_EMBEDDING_LIST = register_selector_list(
    LF_LoraAndEmbeddingSelector,
    lambda: get_comfy_list("embeddings"),
    attr_name="initial_emb_list",
    return_index=1,
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoraAndEmbeddingSelector": LF_LoraAndEmbeddingSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoraAndEmbeddingSelector": "LoRA and embedding selector",
}
# endregion
