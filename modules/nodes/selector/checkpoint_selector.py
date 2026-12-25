import comfy.sd
import folder_paths
import random

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, INT_MAX
from ...utils.helpers.api import process_model_async
from ...utils.helpers.comfy import get_comfy_list, get_current_client_id, safe_send_sync
from ...utils.helpers.logic import (
    build_is_changed_tuple,
    dataset_from_metadata,
    filter_list,
    is_none,
    LazyCache,
    normalize_list_to_value,
    register_cache,
    register_selector_list,
)
from ...utils.helpers.ui import prepare_model_dataset
from ...utils.node import choice_output, lf_schema, tell, ui_widget

# region LF_CheckpointSelector
class LF_CheckpointSelector(io.ComfyNode):
    initial_list: list[str] = []
    _CACHE = LazyCache()
    _LAST_SELECTION: dict[str, str] = {}
    register_cache(_CACHE)

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CheckpointSelector", "Checkpoint selector", CATEGORY,
            inputs=[
                io.Combo.Input("checkpoint", options=["None"] + cls.initial_list, default="None",
                               tooltip="Checkpoint used to generate the image."),
                io.Boolean.Input("get_civitai_info", default=True,
                                 tooltip="Attempts to retrieve more info about the model from CivitAI."),
                io.Boolean.Input("randomize", default=False,
                                 tooltip="Selects a checkpoint randomly from your checkpoints directory."),
                io.String.Input("filter", default="",
                                tooltip="When randomization is active, this field can be used to filter checkpoint file names. Supports wildcards (*)"),
                io.Int.Input("seed", default=42, min=0, max=INT_MAX,
                             tooltip="Seed value for when randomization is active."),
                ui_widget(Input.LF_CARD),
            ],
            outputs=[
                choice_output("combo", cls.initial_list, tooltip="Combo list of the checkpoints."),
                io.String.Output(display_name="string", tooltip="Selected checkpoint item as a string."),
                io.String.Output(display_name="path", tooltip="Path to the selected checkpoint."),
                io.Image.Output(display_name="image", tooltip="Cover image of the selected checkpoint."),
                io.Model.Output(display_name="model", tooltip="Loaded model from the selected checkpoint."),
                io.Clip.Output(display_name="clip", tooltip="Loaded CLIP from the selected checkpoint."),
                io.Vae.Output(display_name="vae", tooltip="Loaded VAE from the selected checkpoint."),
            ],
        )

    @classmethod
    def execute(cls, checkpoint, get_civitai_info, randomize, filter, seed, **_) -> io.NodeOutput:
        checkpoint, get_civitai_info, randomize, filter, seed = map(
            normalize_list_to_value, (checkpoint, get_civitai_info, randomize, filter, seed))
        node_id = cls.hidden.unique_id

        if is_none(checkpoint):
            checkpoint = None

        checkpoints = get_comfy_list("checkpoints")

        if randomize:
            if filter:
                checkpoints = filter_list(filter, checkpoints)
                if not checkpoints:
                    raise ValueError(f"Not found a model with the specified filter: {filter}")
            if not checkpoints:
                raise ValueError(
                    f"Checkpoint selector (node {node_id}): randomize is on, "
                    "but the checkpoints folder has no models."
                )
            random.seed(seed)
            checkpoint = random.choice(checkpoints)

        if not checkpoint:
            raise ValueError(
                f"Checkpoint selector (node {node_id}): no checkpoint was selected "
                "(it received 'None'). Pick a checkpoint in the node, or turn on randomize."
            )

        model = None
        clip = None
        vae = None

        if checkpoint:
            ckpt_path = folder_paths.get_full_path_or_raise("checkpoints", checkpoint)
            key = ("ckpt", ckpt_path)
            out = cls._CACHE.get_or_set(
                key,
                lambda: comfy.sd.load_checkpoint_guess_config(
                    ckpt_path,
                    output_vae=True,
                    output_clip=True,
                    embedding_directory=folder_paths.get_folder_paths("embeddings"),
                ),
            )
            model, clip, vae = out[:3]

        should_fetch_civitai = bool(get_civitai_info)

        callback = None
        if node_id and checkpoint:
            event_client_id = get_current_client_id()
            def _metadata_callback(metadata_ready: dict) -> None:
                model_path_ready = metadata_ready.get("model_path")
                if not model_path_ready:
                    return
                if cls._LAST_SELECTION.get(node_id) != model_path_ready:
                    return

                dataset_ready, hash_ready = dataset_from_metadata(metadata_ready)
                hash_event_ready = hash_ready if hash_ready and hash_ready != "Unknown" else ""
                fetch_flag_ready = (
                    should_fetch_civitai
                    and not metadata_ready.get("saved_info")
                    and bool(hash_event_ready)
                )

                safe_send_sync(
                    "checkpointselector",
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

        metadata = process_model_async("checkpoint", checkpoint, "checkpoints", on_complete=callback)
        model_path = metadata.get("model_path")

        if node_id:
            if model_path:
                cls._LAST_SELECTION[node_id] = model_path
            else:
                cls._LAST_SELECTION.pop(node_id, None)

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

        tell(cls, {
            "datasets": [dataset],
            "hashes": [hash_event],
            "apiFlags": [fetch_now],
            "paths": [path_event],
        })

        return io.NodeOutput(
            checkpoint,
            metadata.get("model_name") or checkpoint,
            model_path,
            metadata.get("model_cover"),
            model,
            clip,
            vae,
        )

    @classmethod
    def validate_inputs(cls, **kwargs):
        return True

    @classmethod
    def fingerprint_inputs(cls, checkpoint, get_civitai_info, randomize, filter, seed, ui_widget):
        return build_is_changed_tuple(randomize, seed, filter, checkpoint, get_civitai_info)
# endregion

# Register refresh handler so options update when ComfyUI refreshes node definitions
_CHECKPOINT_SELECTOR_LIST = register_selector_list(
    LF_CheckpointSelector,
    lambda: get_comfy_list("checkpoints"),
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_CheckpointSelector": LF_CheckpointSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CheckpointSelector": "Checkpoint selector",
}
# endregion
