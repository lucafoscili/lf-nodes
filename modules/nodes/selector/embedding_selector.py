import random

from . import CATEGORY
from ...utils.constants import FUNCTION, Input, INT_MAX
from ...utils.helpers.api import process_model_async
from ...utils.helpers.comfy import get_comfy_list, get_current_client_id, safe_send_sync
from ...utils.helpers.logic import (
    dataset_from_metadata,
    filter_list,
    is_none,
    normalize_list_to_value,
    register_selector_list,
)

# region LF_EmbeddingSelector
class LF_EmbeddingSelector:
    initial_list = get_comfy_list("embeddings")
    _LAST_SELECTION: dict[str, str] = {}

    @classmethod
    def INPUT_TYPES(self):
        return {
            "required": {
                "embedding": (["None"] + self.initial_list, {
                    "default": "None",
                    "tooltip": "Embedding to use."
                }),
                "get_civitai_info": (Input.BOOLEAN, {
                    "default": True,
                    "tooltip": "Attempts to retrieve more info about the model from CivitAI."
                }),
                "weight": (Input.FLOAT, {
                    "default": 1.0,
                    "min": -3.0,
                    "max": 3.0,
                    "tooltip": "Embedding's weight."
                }),
                "randomize": (Input.BOOLEAN, {
                    "default": False,
                    "tooltip": "Selects an embedding randomly from your embeddings directory."
                }),
                "seed": (Input.INTEGER, {
                    "default": 42,
                    "min": 0,
                    "max": INT_MAX,
                    # said out loud: ComfyUI counts saved values, and with a socket like the stack it miscounts a seed's own choice
                    "control_after_generate": True,
                    "tooltip": "Seed value for when randomization is active."
                }),
                "filter": (Input.STRING, {
                    "default": "",
                    "tooltip": "When randomization is active, this field can be used to filter embedding file names. Supports wildcards (*)."
                }),
            },
            "optional": {
                "embedding_stack": (Input.STRING, {
                    "default": "",
                    "forceInput": True,
                    "tooltip": "Optional string usable to concatenate subsequent selector nodes."
                }),
                "ui_widget": (Input.LF_CARD, {
                    "default": {}
                }),
            },
            "hidden": {
                "node_id": "UNIQUE_ID"
            }
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    OUTPUT_TOOLTIPS = (
        "Combo list of embeddings.",
        "Selected embedding item as a prompt string.",
        "Selected embedding item as a string.",
        "Path to the selected embedding.",
        "Cover image of the selected embedding.",
    )
    RETURN_NAMES = ("combo", "prompt", "string", "path", "image")
    RETURN_TYPES = (initial_list, Input.STRING, Input.STRING, Input.STRING, Input.IMAGE)

    def on_exec(self, **kwargs: dict):
        embedding: str = normalize_list_to_value(kwargs.get("embedding"))
        get_civitai_info: bool = normalize_list_to_value(kwargs.get("get_civitai_info"))
        weight: float = normalize_list_to_value(kwargs.get("weight"))
        randomize: bool = normalize_list_to_value(kwargs.get("randomize"))
        seed: int = normalize_list_to_value(kwargs.get("seed"))
        filter: str = normalize_list_to_value(kwargs.get("filter"))
        embedding_stack: str = normalize_list_to_value(kwargs.get("embedding_stack", ""))
        node_id = kwargs.get("node_id")

        if is_none(embedding):
            embedding = None

        passthrough = bool(not embedding and not randomize)

        if passthrough:

            safe_send_sync("embeddingselector", {
                "apiFlags": [False],
            }, node_id)

            if node_id:
                self._LAST_SELECTION.pop(node_id, None)

            return (None, embedding_stack, "", "", None)

        embeddings = get_comfy_list("embeddings")

        if randomize:
            if filter:
                embeddings = filter_list(filter, embeddings)
                if not embeddings:
                    raise ValueError(f"Not found a model with the specified filter: {filter}")
            random.seed(seed)
            embedding = random.choice(embeddings)

        should_fetch_civitai = bool(get_civitai_info)

        callback = None
        if node_id and embedding:
            event_client_id = get_current_client_id()
            def _metadata_callback(metadata_ready: dict) -> None:
                model_path_ready = metadata_ready.get("model_path")
                if not model_path_ready:
                    return
                if self._LAST_SELECTION.get(node_id) != model_path_ready:
                    return

                dataset_ready, hash_ready = dataset_from_metadata(metadata_ready)
                hash_event_ready = hash_ready if hash_ready and hash_ready != "Unknown" else ""
                fetch_flag_ready = (
                    should_fetch_civitai
                    and not metadata_ready.get("saved_info")
                    and bool(hash_event_ready)
                )

                safe_send_sync(
                    "embeddingselector",
                    {
                        "datasets": [dataset_ready],
                        "hashes": [hash_event_ready],
                        "apiFlags": [fetch_flag_ready],
                        "paths": [model_path_ready or ""],
                    },
                    node_id,
                    target_client_id=event_client_id,
                )

            callback = _metadata_callback

        metadata = process_model_async("embedding", embedding, "embeddings", on_complete=callback)
        model_path = metadata.get("model_path")

        if node_id:
            if model_path:
                self._LAST_SELECTION[node_id] = model_path
            else:
                self._LAST_SELECTION.pop(node_id, None)

        dataset, hash_value = dataset_from_metadata(metadata)
        if metadata.get("saved_info"):
            should_fetch_civitai = False

        metadata_pending = bool(metadata.get("metadata_pending", False))
        hash_event = hash_value if hash_value and hash_value != "Unknown" else ""
        fetch_now = (
            should_fetch_civitai
            and not metadata.get("saved_info")
            and not metadata_pending
            and bool(hash_event)
        )
        path_event = model_path or ""

        model_name = metadata.get("model_name") or embedding
        formatted_embedding = (
            f"embedding:{model_name}" if weight == 1 else f"(embedding:{model_name}:{weight})"
        )
        if embedding_stack:
            formatted_embedding = f"{formatted_embedding}, {embedding_stack}"

        safe_send_sync(
            "embeddingselector",
            {
                "datasets": [dataset],
                "hashes": [hash_event],
                "apiFlags": [fetch_now],
                "paths": [path_event],
            },
            node_id,
        )

        return (embedding, formatted_embedding, model_name, model_path, metadata.get("model_cover"))

    @classmethod
    def VALIDATE_INPUTS(self, **kwargs):
         return True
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
