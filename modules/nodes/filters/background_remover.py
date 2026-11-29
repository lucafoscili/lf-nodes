from __future__ import annotations

from typing import Any, Dict, List

import torch

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.filters import RMBG3_MODELS, background_removal_session, background_remover_effect
from ...utils.helpers.comfy import safe_send_sync
from ...utils.helpers.logic import (
    normalize_input_image,
    normalize_list_to_value,
    normalize_output_image,
    normalize_output_mask,
)
from ...utils.helpers.ui import create_cached_compare_node, create_compare_node

# region LF_BackgroundRemover
class LF_BackgroundRemover:
    @classmethod
    def INPUT_TYPES(cls):
        models = [
            "u2net",
            "u2netp",
            "u2net_human_seg",
            "silueta",
            "isnet-general-use",
            "isnet-anime",
            "RMBG-2.0",
            "RMBG-3.0",
        ]
        return {
            "required": {
                "image": (
                    Input.IMAGE,
                    {"tooltip": "Input image tensor or list of tensors."},
                ),
                "transparent_background": (
                    Input.BOOLEAN,
                    {
                        "default": True,
                        "tooltip": "When enabled, keep the background transparent instead of filling it with the chosen color.",
                    },
                ),
                "background_color": (
                    Input.STRING,
                    {
                        "default": "#000000",
                        "tooltip": "Hex color used when transparency is disabled (e.g. #FFFFFF).",
                    },
                ),
                "model": (
                    models,
                    {
                        "default": "u2net",
                        "tooltip": "Background removal model. RMBG-2.0 uses the trusted local model package in models/RMBG/RMBG-2.0; RMBG-3.0 renders a soft matte with the diffusion_model, text_encoder and vae inputs; no automatic download.",
                    },
                ),
            },
            "optional": {
                "ui_widget": (
                    Input.LF_COMPARE,
                    {"default": {}},
                ),
                "diffusion_model": (
                    Input.MODEL,
                    {"tooltip": "RMBG-3.0 only: Load Diffusion Model with rmbg3_bf16 or rmbg3_int8_convrot."},
                ),
                "text_encoder": (
                    Input.CLIP,
                    {"tooltip": "RMBG-3.0 only: Load CLIP with qwen3vl_4b_bf16 or qwen3vl_4b_int8_convrot, type fibo2."},
                ),
                "vae": (
                    Input.VAE,
                    {"tooltip": "RMBG-3.0 only: Load VAE with flux2-vae."},
                ),
            },
            "hidden": {
                "node_id": "UNIQUE_ID",
            },
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    INPUT_IS_LIST = True
    OUTPUT_IS_LIST = (False, True, True, False, True, False, False)
    OUTPUT_TOOLTIPS = (
        "Image tensor with background removed.",
        "List of image tensors with background removed.",
        "List of cutout image tensors.",
        "Mask tensor used for background removal.",
        "List of mask tensors used for background removal.",
        "JSON object with statistics about the background removal process.",
        "Cutout image batch. Appended to preserve the indices of published outputs.",
    )
    RETURN_NAMES = (
        "image",
        "image_list",
        "cutout_list",
        "mask",
        "mask_list",
        "stats",
        "cutout",
    )
    RETURN_TYPES = (
        Input.IMAGE,
        Input.IMAGE,
        Input.IMAGE,
        Input.MASK,
        Input.MASK,
        Input.JSON,
        Input.IMAGE,
    )

    def on_exec(self, **kwargs: dict):
        node_id = kwargs.get("node_id")
        images = normalize_input_image(kwargs.get("image"))
        if not images:
            raise RuntimeError("No images provided for background removal.")

        transparent = normalize_list_to_value(kwargs.get("transparent_background"))
        if transparent is None:
            transparent = True

        background_color = normalize_list_to_value(kwargs.get("background_color")) or "#000000"
        model = str(normalize_list_to_value(kwargs.get("model")) or "u2net")

        nodes: List[dict] = []
        dataset: Dict[str, Any] = {"nodes": nodes}

        composite_images: List[torch.Tensor] = []
        cutout_images: List[torch.Tensor] = []
        mask_images: List[torch.Tensor] = []
        stats_rows: List[dict] = []

        models = {name: normalize_list_to_value(kwargs.get(name)) for name in RMBG3_MODELS}
        with background_removal_session(model, images=images, **models) as remover:
            for index, image in enumerate(images):
                composite, payload = background_remover_effect(
                    image,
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

                stats = dict(payload.get("stats", {})) if payload.get("stats") else {}
                stats["index"] = index
                stats_rows.append(stats)

                nodes.append(
                    create_cached_compare_node(
                        image,
                        composite,
                        index=len(nodes),
                    )
                )

                cutout_url = payload.get("cutout")
                mask_url = payload.get("mask")
                if cutout_url and mask_url:
                    nodes.append(create_compare_node(cutout_url, mask_url, len(nodes)))

        payload = {"dataset": dataset}
        safe_send_sync("backgroundremover", payload, node_id)

        composite_batches, composite_list = normalize_output_image(composite_images)
        cutout_batches, cutout_list = normalize_output_image(cutout_images)

        mask_batches, mask_list = normalize_output_mask(mask_images)
        mask_output = mask_batches[0] if mask_batches else mask_list[0]

        stats_output = {"runs": stats_rows}

        primary_image = composite_batches[0] if composite_batches else composite_images[0]

        return {
            "ui": {"lf_output": [payload]},
            "result": (
                primary_image,
                composite_list,
                cutout_list,
                mask_output,
                mask_list,
                stats_output,
                cutout_batches[0],
            ),
        }
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_BackgroundRemover": LF_BackgroundRemover,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_BackgroundRemover": "Background Remover",
}
# endregion
