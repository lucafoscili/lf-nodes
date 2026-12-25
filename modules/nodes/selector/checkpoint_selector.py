import comfy.sd
import folder_paths

from comfy_api.latest import io

from . import (
    CATEGORY,
    choice_input,
    chosen,
    civitai_input,
    filter_input,
    loaded_models,
    ModelSelector,
    narrowed,
    picked,
    randomize_input,
    seed_input,
)
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import build_is_changed_tuple, normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_CheckpointSelector
class LF_CheckpointSelector(ModelSelector, io.ComfyNode):
    initial_list: list[str] = []
    _CACHE = loaded_models()

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CheckpointSelector", "Checkpoint selector", CATEGORY,
            inputs=[
                choice_input("checkpoint", cls.initial_list, "Checkpoint used to generate the image."),
                civitai_input(),
                randomize_input("Selects a checkpoint randomly from your checkpoints directory."),
                filter_input("When randomization is active, this field can be used to filter checkpoint file names. Supports wildcards (*)"),
                seed_input(),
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
        checkpoint = chosen(checkpoint)

        if randomize:
            checkpoints = narrowed(get_comfy_list("checkpoints"), filter)
            if not checkpoints:
                raise ValueError(
                    f"Checkpoint selector (node {node_id}): randomize is on, "
                    "but the checkpoints folder has no models."
                )
            checkpoint = picked(checkpoints, seed)

        if not checkpoint:
            raise ValueError(
                f"Checkpoint selector (node {node_id}): no checkpoint was selected "
                "(it received 'None'). Pick a checkpoint in the node, or turn on randomize."
            )

        path = folder_paths.get_full_path_or_raise("checkpoints", checkpoint)
        model, clip, vae = cls._CACHE.get_or_set(("ckpt", path), lambda: comfy.sd.load_checkpoint_guess_config(
            path,
            output_vae=True,
            output_clip=True,
            embedding_directory=folder_paths.get_folder_paths("embeddings"),
        ))[:3]

        metadata = cls.show_card("checkpoint", checkpoint, "checkpoints", get_civitai_info)

        return io.NodeOutput(
            checkpoint,
            metadata.get("model_name") or checkpoint,
            metadata.get("model_path"),
            metadata.get("model_cover"),
            model,
            clip,
            vae,
        )

    @classmethod
    def fingerprint_inputs(cls, checkpoint, get_civitai_info, randomize, filter, seed, **_):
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
