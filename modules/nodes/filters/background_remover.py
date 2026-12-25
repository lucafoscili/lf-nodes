from typing import Any

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.filters import RMBG3_MODELS, background_removal_session, background_remover_effect
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_output_image,
    normalize_output_mask,
)
from ...utils.helpers.ui import create_cached_compare_node, create_compare_node
from ...utils.node import JSON, lf_schema, show, ui_widget

# region LF_BackgroundRemover
class LF_BackgroundRemover(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_BackgroundRemover", "Background Remover", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Input image tensor or list of tensors."),
                io.Boolean.Input("transparent_background", default=True,
                                 tooltip="When enabled, keep the background transparent instead of filling it with the chosen color."),
                io.String.Input("background_color", default="#000000",
                                tooltip="Hex color used when transparency is disabled (e.g. #FFFFFF)."),
                io.Combo.Input("model", default="u2net", options=[
                    "u2net",
                    "u2netp",
                    "u2net_human_seg",
                    "silueta",
                    "isnet-general-use",
                    "isnet-anime",
                    "RMBG-2.0",
                    "RMBG-3.0",
                ], tooltip="Background removal model. RMBG-2.0 uses the trusted local model package in models/RMBG/RMBG-2.0; RMBG-3.0 renders a soft matte with the diffusion_model, text_encoder and vae inputs; no automatic download."),
                ui_widget(Input.LF_COMPARE),
                io.Model.Input("diffusion_model", optional=True,
                               tooltip="RMBG-3.0 only: Load Diffusion Model with rmbg3_bf16 or rmbg3_int8_convrot."),
                io.Clip.Input("text_encoder", optional=True,
                              tooltip="RMBG-3.0 only: Load CLIP with qwen3vl_4b_bf16 or qwen3vl_4b_int8_convrot, type fibo2."),
                io.Vae.Input("vae", optional=True, tooltip="RMBG-3.0 only: Load VAE with flux2-vae."),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Image tensor with background removed."),
                io.Image.Output(display_name="image_list", tooltip="List of image tensors with background removed.",
                                is_output_list=True),
                io.Image.Output(display_name="cutout_list", tooltip="List of cutout image tensors.",
                                is_output_list=True),
                io.Mask.Output(display_name="mask", tooltip="Mask tensor used for background removal."),
                io.Mask.Output(display_name="mask_list", tooltip="List of mask tensors used for background removal.",
                               is_output_list=True),
                JSON.Output(display_name="stats",
                            tooltip="JSON object with statistics about the background removal process."),
                io.Image.Output(display_name="cutout",
                                tooltip="Cutout image batch. Appended to preserve the indices of published outputs."),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, transparent_background=None, background_color=None, model=None,
                **optional) -> io.NodeOutput:
        images = normalize_input_image(image)
        if not images:
            raise RuntimeError("No images provided for background removal.")

        transparent = normalize_list_to_value(transparent_background)
        if transparent is None:
            transparent = True
        background_color = normalize_list_to_value(background_color) or "#000000"
        model = str(normalize_list_to_value(model) or "u2net")
        models = {name: normalize_list_to_value(optional.get(name)) for name in RMBG3_MODELS}

        compared: list[dict] = []
        composite_images, cutout_images, mask_images = [], [], []
        stats_rows: list[dict[str, Any]] = []

        with background_removal_session(model, images=images, **models) as remover:
            for index, picture in enumerate(images):
                composite, payload = background_remover_effect(
                    picture,
                    transparent_background=transparent,
                    background_color=background_color,
                    model_name=model,
                    remover=remover,
                )

                cutout_tensor = payload.get("cutout_tensor")
                mask_tensor = payload.get("mask_tensor")
                if cutout_tensor is None or mask_tensor is None:
                    raise RuntimeError("Background remover filter response missing required tensors.")

                composite_images.append(composite)
                cutout_images.append(cutout_tensor)
                mask_images.append(mask_tensor)
                stats_rows.append({**(payload.get("stats") or {}), "index": index})

                compared.append(create_cached_compare_node(picture, composite, index=len(compared)))
                cutout_url = payload.get("cutout")
                mask_url = payload.get("mask")
                if cutout_url and mask_url:
                    compared.append(create_compare_node(cutout_url, mask_url, len(compared)))

        ui = show(cls, {"dataset": {"nodes": compared}})

        composite_batches, composite_list = normalize_output_image(composite_images)
        cutout_batches, cutout_list = normalize_output_image(cutout_images)
        mask_batches, mask_list = normalize_output_mask(mask_images)

        return io.NodeOutput(
            composite_batches[0],
            composite_list,
            cutout_list,
            mask_batches[0],
            mask_list,
            {"runs": stats_rows},
            cutout_batches[0],
            ui=ui,
        )
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_BackgroundRemover": LF_BackgroundRemover,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_BackgroundRemover": "Background Remover",
}
# endregion
