"""What the two inpaint nodes share: their pictures, mask and models, the inputs both offer, and the run."""

from typing import Any

import torch

from comfy_api.latest import io

from . import filter_schema, run_filter
from ...utils.constants import SAMPLERS, SCHEDULERS
from ...utils.filters.inpaint import apply_inpaint_filter_tensor
from ...utils.helpers.logic import (
    normalize_conditioning,
    normalize_input_image,
    normalize_list_to_value,
    normalize_masks_for_images,
)

# region inpaint_schema
def inpaint_schema(node_id: str, display_name: str, *settings: io.Input) -> io.Schema:
    """A filter's schema, its pictures joined by the mask and the models, and every input taken as a list."""

    return filter_schema(
        node_id, display_name, "inpainting effect applied",
        io.Mask.Input("mask",
                      tooltip="Regions to inpaint (1=inpaint). Supports a single mask or a per-image mask list/batch."),
        io.Model.Input("model", tooltip="Diffusion model."),
        io.Clip.Input("clip", tooltip="CLIP text encoder."),
        io.Vae.Input("vae", tooltip="VAE for encode/decode."),
        *settings,
        image_tooltip="Base image.",
        is_input_list=True,
    )
# endregion

# region inputs
def conditioning_inputs() -> tuple[io.Input, io.Input]:
    return (
        io.Conditioning.Input("positive_conditioning", optional=True,
                              tooltip="Conditioning inputs to guide the inpainting process."),
        io.Conditioning.Input("negative_conditioning", optional=True,
                              tooltip="Conditioning inputs to discourage certain elements in the inpainting process."),
    )


def sampler_inputs(**words: Any) -> tuple[io.Input, io.Input]:
    """The sampler and the scheduler; ``words`` are what a node says of both, as ``io.Combo.Input`` takes them."""

    return (
        io.Combo.Input("sampler", options=SAMPLERS, default="dpmpp_2m",
                       tooltip="The sampler to use for the diffusion process.", **words),
        io.Combo.Input("scheduler", options=SCHEDULERS, default="karras",
                       tooltip="The scheduler to use for the diffusion process.", **words),
    )
# endregion

# region prompt_settings
def prompt_settings(positive_prompt: Any, negative_prompt: Any, positive_conditioning: Any,
                    negative_conditioning: Any) -> dict[str, Any]:
    return {
        "positive_prompt": normalize_list_to_value(positive_prompt or ""),
        "negative_prompt": normalize_list_to_value(negative_prompt or ""),
        "positive_conditioning": normalize_conditioning(positive_conditioning),
        "negative_conditioning": normalize_conditioning(negative_conditioning),
    }
# endregion

# region run_inpaint
def run_inpaint(node: type[io.ComfyNode], image: Any, mask: Any, model: Any, clip: Any, vae: Any,
                settings: dict[str, Any]) -> io.NodeOutput:
    """Inpaint each picture of ``image`` inside its mask, one mask serving all or each its own."""

    images = normalize_input_image(image)
    model, clip, vae = map(normalize_list_to_value, (model, clip, vae))
    if model is None or clip is None or vae is None:
        raise ValueError("Model, CLIP and VAE are required.")

    masks = normalize_masks_for_images(mask, len(images))
    mask_iter = iter(masks if len(masks) == len(images) else masks * len(images))

    def inpaint(picture: torch.Tensor) -> torch.Tensor:
        processed, _ = apply_inpaint_filter_tensor(
            image=picture, mask=next(mask_iter), model=model, clip=clip, vae=vae, settings=settings)
        return processed

    return run_filter(node, images, inpaint)
# endregion
