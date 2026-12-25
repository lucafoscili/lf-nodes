from folder_paths import get_full_path_or_raise

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, INT_MAX, SAMPLERS, SCHEDULERS, UNET_DIFFUSION_COMBO
from ...utils.helpers.api import get_embedding_hashes, get_sha256, get_lora_hashes
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import is_none, normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, JSON, lf_schema, tell, ui_widget


def _with_none(options) -> list[str]:
    """The choices, "None" first: what a file saves where nothing was chosen."""

    return ["None", *(option for option in options if option != "None")]


CHECKPOINT_VALUES = get_comfy_list("checkpoints")
UNET_VALUES = get_comfy_list("unet")
VAE_VALUES = get_comfy_list("vae")
UPSCALER_VALUES = get_comfy_list("upscale_models")


def _optional_combo(name: str, options, tooltip: str) -> io.Input:
    return io.Combo.Input(name, options=_with_none(options), optional=True, default="None", tooltip=tooltip)


def _is_selected(value) -> bool:
    return bool(value) and not is_none(value)


# region LF_CivitAIMetadataSetup
class LF_CivitAIMetadataSetup(io.ComfyNode):
    checkpoint_values = CHECKPOINT_VALUES
    unet_values = UNET_VALUES
    vae_values = VAE_VALUES
    upscaler_values = UPSCALER_VALUES

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CivitAIMetadataSetup", "CivitAI metadata setup", CATEGORY,
            inputs=[
                io.Combo.Input("model_type", options=UNET_DIFFUSION_COMBO, optional=True, default="none",
                               tooltip="Type of model to use for metadata generation."),
                _optional_combo(
                    "checkpoint", cls.checkpoint_values,
                    "Checkpoint used to generate the image (only used when model_type is 'checkpoint').",
                ),
                _optional_combo(
                    "unet", cls.unet_values,
                    "Diffusion model used to generate the image (only used when model_type is 'unet').",
                ),
                _optional_combo("vae", cls.vae_values, "VAE used to generate the image."),
                _optional_combo("sampler", SAMPLERS, "Sampler used to generate the image."),
                _optional_combo("scheduler", SCHEDULERS, "Scheduler used to generate the image."),
                io.String.Input("embeddings", optional=True, default="",
                                tooltip="Embeddings used to generate the image."),
                io.String.Input("lora_tags", optional=True, default="",
                                tooltip="Tags of the LoRAs used to generate the image."),
                io.String.Input("positive_prompt", optional=True, default="", tooltip="Prompt to generate the image."),
                io.String.Input("negative_prompt", optional=True, default="",
                                tooltip="Negative prompt used to generate the image."),
                io.Int.Input("steps", optional=True, default=30, min=1, max=10000,
                             tooltip="Steps used to generate the image."),
                io.Float.Input("denoising", optional=True, default=1.0, min=0.0, max=1.0,
                               tooltip="Denoising strength used to generate the image."),
                io.Int.Input("clip_skip", optional=True, default=-1, min=-24, max=-1,
                             tooltip="CLIP skip used to generate the image."),
                io.Float.Input("cfg", optional=True, default=7.0, min=0.0, max=30.0,
                               tooltip="CFG used to generate the image."),
                io.Int.Input("seed", optional=True, default=0, min=0, max=INT_MAX,
                             tooltip="Seed used to generate the image."),
                io.Int.Input("width", optional=True, default=1024, tooltip="Width of the image."),
                io.Int.Input("height", optional=True, default=1024, tooltip="Height of the image."),
                io.Float.Input("hires_upscale", optional=True, default=1.5, tooltip="Upscale factor for Hires-fix."),
                _optional_combo("hires_upscaler", cls.upscaler_values, "Upscale model for Hires-fix."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="metadata_string", tooltip="Metadata string for the image."),
                choice_output("checkpoint", CHECKPOINT_VALUES, tooltip="Checkpoint model used for the image."),
                choice_output("unet", UNET_VALUES, tooltip="UNet model used for the image."),
                choice_output("vae", VAE_VALUES, tooltip="VAE model used for the image."),
                choice_output("sampler", SAMPLERS, tooltip="Sampler used for the image."),
                choice_output("scheduler", SCHEDULERS, tooltip="Scheduler used for the image."),
                io.String.Output(display_name="embeddings", tooltip="Embeddings used for the image."),
                io.String.Output(display_name="lora_tags", tooltip="LoRA tags used for the image."),
                io.String.Output(display_name="full_pos_prompt", tooltip="Full positive prompt used for the image."),
                io.String.Output(display_name="neg_prompt", tooltip="Negative prompt used for the image."),
                io.Int.Output(display_name="steps", tooltip="Steps used for the image."),
                io.Float.Output(display_name="denoising", tooltip="Denoising strength used for the image."),
                io.Int.Output(display_name="clip_skip", tooltip="CLIP skip used for the image."),
                io.Float.Output(display_name="cfg", tooltip="CFG used for the image."),
                io.Int.Output(display_name="seed", tooltip="Seed used for the image."),
                io.Int.Output(display_name="width", tooltip="Width of the image."),
                io.Int.Output(display_name="height", tooltip="Height of the image."),
                choice_output("hires_upscaler", UPSCALER_VALUES, tooltip="Hires upscaler used for the image."),
                io.Float.Output(display_name="hires_upscale", tooltip="Hires upscale factor used for the image."),
                JSON.Output(display_name="analytics_dataset", tooltip="Analytics dataset for the image."),
            ],
        )

    @classmethod
    def execute(cls, model_type=None, checkpoint=None, unet=None, vae=None, sampler=None, scheduler=None,
                embeddings=None, lora_tags=None, positive_prompt=None, negative_prompt=None, steps=None,
                denoising=None, clip_skip=None, cfg=None, seed=None, width=None, height=None, hires_upscale=None,
                hires_upscaler=None, **_) -> io.NodeOutput:
        def add_metadata_node(category, item):
            """Add metadata information for a specific category."""
            if _is_selected(item):
                analytics_dataset["nodes"].append({
                    "children": [{"id": item, "value": item}],
                    "id": category
                })

        model_type, checkpoint, unet, vae, sampler, scheduler, embeddings, lora_tags = map(
            normalize_list_to_value,
            (model_type, checkpoint, unet, vae, sampler, scheduler, embeddings, lora_tags))
        positive_prompt, negative_prompt, steps, denoising, clip_skip, cfg, seed = map(
            normalize_list_to_value,
            (positive_prompt, negative_prompt, steps, denoising, clip_skip, cfg, seed))
        width, height, hires_upscale, hires_upscaler = map(
            normalize_list_to_value, (width, height, hires_upscale, hires_upscaler))

        analytics_dataset = {"nodes": []}

        model_name = "Unknown"
        model_hash = "Unknown"

        if model_type == "checkpoint" and _is_selected(checkpoint):
            model_name = checkpoint
            model_hash = get_sha256(get_full_path_or_raise("checkpoints", checkpoint))
            add_metadata_node("checkpoints", checkpoint)
        elif model_type == "unet" and _is_selected(unet):
            model_name = unet
            model_hash = get_sha256(get_full_path_or_raise("unet", unet))
            add_metadata_node("unet", unet)

        add_metadata_node("samplers", sampler)
        add_metadata_node("schedulers", scheduler)
        add_metadata_node("upscale_models", hires_upscaler)
        add_metadata_node("vaes", vae)

        vae_hash = get_sha256(get_full_path_or_raise("vae", vae)) if _is_selected(vae) else "Unknown"
        emb_hashes_str = ", ".join(get_embedding_hashes(embeddings, analytics_dataset)) if embeddings else ""
        lora_hashes_str = ", ".join(get_lora_hashes(lora_tags, analytics_dataset)) if lora_tags else ""

        emb_str = f"{embeddings}, " if embeddings else ""
        lora_str = f", {lora_tags}" if lora_tags else ""

        # Metadata string generation
        metadata_string = (
            f"{emb_str}{positive_prompt or ''}{lora_str}\n"
            f"Negative prompt: {negative_prompt or ''}\n"
            f"Steps: {steps or ''}, Sampler: {sampler or ''}, Schedule type: {scheduler or ''}, CFG scale: {cfg or ''}, "
            f"Seed: {seed or ''}, Size: {width or ''}x{height or ''}, "
            f"Denoising strength: {denoising or ''}, Clip skip: {abs(clip_skip) or ''}, "
            f"VAE hash: {vae_hash}, "
            f"Model hash: {model_hash}, Model: {model_name}, "
            f"Hires upscale: {hires_upscale or ''}, Hires upscaler: {hires_upscaler if _is_selected(hires_upscaler) else 'Latent'}, "
            f"Lora hashes: \"{lora_hashes_str}\", TI hashes: \"{emb_hashes_str}\", Version: ComfyUI.LF Nodes"
        )

        clean_metadata_string = metadata_string.replace(".safetensors", "").replace("embedding:", "")

        tell(cls, {"value": clean_metadata_string})

        output_prompt = f"{emb_str}{positive_prompt}" if positive_prompt else ""

        selected_checkpoint = checkpoint if model_type == "checkpoint" else "None"
        selected_unet = unet if model_type == "unet" else "None"

        return io.NodeOutput(
            clean_metadata_string, selected_checkpoint, selected_unet, vae, sampler, scheduler, embeddings, lora_tags,
            output_prompt, negative_prompt, steps, denoising, clip_skip, cfg, seed,
            width, height, hires_upscaler, hires_upscale, analytics_dataset
        )
# endregion

_CIVITAI_CHECKPOINT_LIST = register_selector_list(
    LF_CivitAIMetadataSetup,
    lambda: get_comfy_list("checkpoints"),
    attr_name="checkpoint_values",
    return_index=1,
)
_CIVITAI_UNET_LIST = register_selector_list(
    LF_CivitAIMetadataSetup,
    lambda: get_comfy_list("unet"),
    attr_name="unet_values",
    return_index=2,
)
_CIVITAI_VAE_LIST = register_selector_list(
    LF_CivitAIMetadataSetup,
    lambda: get_comfy_list("vae"),
    attr_name="vae_values",
    return_index=3,
)
_CIVITAI_UPSCALER_LIST = register_selector_list(
    LF_CivitAIMetadataSetup,
    lambda: get_comfy_list("upscale_models"),
    attr_name="upscaler_values",
    return_index=17,
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_CivitAIMetadataSetup": LF_CivitAIMetadataSetup,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CivitAIMetadataSetup": "CivitAI metadata setup",
}
# endregion
