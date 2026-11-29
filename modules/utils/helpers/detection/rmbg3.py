"""RMBG-3.0, Bria's generative matte, through ComfyUI's own models.

RMBG-3.0 is Fibo 2.0 distilled to a four-step image edit without guidance: its text encoder (Qwen3-VL-4B, loaded by
Load CLIP as type ``fibo2``) reads the image beside a fixed instruction, the VAE (flux2-vae) encodes the image as the
edit's reference, and four steps of the diffusion model (Load Diffusion Model) render a grayscale matte, white where
the subject is opaque, whose red channel is the alpha. The instruction, sampler and steps are those of ComfyUI's
RMBG 3.0 template with its automatic prompt off, the setting the model was trained on.

A list of images runs in phases: every image through the text encoder and the VAE's encoder, then every one through
the diffusion model, then every one through the decoder, so each model is loaded once for the whole list (its 8B
transformer and 4B encoder do not fit one 24 GB card together, and swapping them for each frame of a clip costs
seconds a frame). Every image is sampled from the same noise, so a clip's frames get one seed's matte. An image whose
sides are multiples of 16 within a tenth of a megapixel's area (the model's training size) runs at its own size; any
other is resized to about a megapixel, each side a multiple of 16, and its matte resized back.
"""

from __future__ import annotations

import logging
import math
import time
from typing import Any, Sequence

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

INSTRUCTION = (
    '{"edit_instruction": "Generate a detailed grayscale alpha matte. Map the opaque foreground to white and the '
    'background to black. Produce soft, anti-aliased grayscale gradients at the edges of the subject to represent '
    'fine details and transparency."}'
)
SEED = 42
STEPS = 4
CFG = 1.0
SAMPLER = "euler"
SCHEDULER = "simple"
MEGAPIXEL = 1024 * 1024
_TOLERANCE = 0.1

_LOG = logging.getLogger(__name__)


def matte_size(width: int, height: int) -> tuple[int, int]:
    """The size an image is matted at: its own when both sides are multiples of 16 and its area lies within a tenth of
    a megapixel, else about a megapixel at its own aspect, each side rounded to a multiple of 16."""
    if width < 1 or height < 1:
        raise ValueError(f"RMBG-3.0 cannot matte an image of {width} x {height} pixels.")
    area = width * height
    if width % 16 == 0 and height % 16 == 0 and abs(area - MEGAPIXEL) <= _TOLERANCE * MEGAPIXEL:
        return width, height
    scale = math.sqrt(MEGAPIXEL / area)
    return max(16, round(width * scale / 16) * 16), max(16, round(height * scale / 16) * 16)


def _check(diffusion_model: Any, text_encoder: Any, vae: Any) -> None:
    """Refuse, by name, models that are not RMBG-3.0's three."""
    base = getattr(diffusion_model, "model", None)
    if type(base).__name__ != "Fibo2":
        raise ValueError(
            "RMBG-3.0's diffusion_model is a Fibo 2.0 model (Load Diffusion Model with rmbg3_bf16 or "
            f"rmbg3_int8_convrot), not {type(base).__name__}."
        )
    tokenizer = getattr(text_encoder, "tokenizer", None)
    if type(tokenizer).__name__ != "Fibo2Tokenizer":
        raise ValueError(
            "RMBG-3.0's text_encoder is Qwen3-VL-4B loaded as type fibo2 (Load CLIP with qwen3vl_4b_bf16 or "
            f"qwen3vl_4b_int8_convrot, type fibo2), not one tokenizing as {type(tokenizer).__name__}."
        )
    channels = diffusion_model.get_model_object("latent_format").latent_channels
    if getattr(vae, "latent_channels", None) != channels:
        raise ValueError(
            f"RMBG-3.0's vae encodes {getattr(vae, 'latent_channels', None)}-channel latents, its diffusion model "
            f"reads {channels}: load flux2-vae."
        )


def in_use_gb() -> tuple[float, float]:
    """The current CUDA device's memory in use and its total, in GB, as its driver reads them: every allocation on it
    counts, where torch's own peak statistic misses weights a model manager keeps outside its caching allocator."""
    free, total = torch.cuda.mem_get_info()
    return (total - free) / 2**30, total / 2**30


def _pixels(image: Image.Image, size: tuple[int, int]) -> torch.Tensor:
    """IMAGE (RGB) as a [1, H, W, 3] tensor in 0..1 at SIZE (Lanczos where it differs)."""
    rgb = image.convert("RGB")
    if rgb.size != size:
        rgb = rgb.resize(size, Image.Resampling.LANCZOS)
    return torch.from_numpy(np.asarray(rgb, dtype=np.float32) / 255.0).unsqueeze(0)


def rmbg3_masks(
    images: Sequence[Image.Image], *, diffusion_model: Any, text_encoder: Any, vae: Any
) -> list[Image.Image]:
    """Each image's RMBG-3.0 matte as an L image of its own size, in order, rendered in phases (encode all, sample
    all, decode all) by the three models ComfyUI loaded; one log line names the phases' seconds and the GPU memory in
    use (in_use_gb) at the start or a phase's end, the most of those readings."""
    import node_helpers
    import nodes
    from comfy import model_management

    _check(diffusion_model, text_encoder, vae)
    if not images:
        return []
    cuda = torch.cuda.is_available()
    readings = [in_use_gb()] if cuda else []
    clock = [time.perf_counter()]

    sizes = [matte_size(*image.size) for image in images]
    null = text_encoder.encode_from_tokens_scheduled(text_encoder.tokenize(""))
    jobs = []
    for image, size in zip(images, sizes):
        pixels = _pixels(image, size)
        reference = vae.encode(pixels)
        values = {"reference_latents": [reference]}
        positive = text_encoder.encode_from_tokens_scheduled(text_encoder.tokenize(INSTRUCTION, images=[pixels]))
        jobs.append((
            node_helpers.conditioning_set_values(positive, values, append=True),
            node_helpers.conditioning_set_values(null, values, append=True),
            {"samples": torch.zeros(tuple(reference.shape), device=model_management.intermediate_device())},
        ))
    clock.append(time.perf_counter())
    readings += [in_use_gb()] if cuda else []

    latents = [
        nodes.common_ksampler(
            diffusion_model, SEED, STEPS, CFG, SAMPLER, SCHEDULER, positive, negative, latent, denoise=1.0
        )[0]["samples"]
        for positive, negative, latent in jobs
    ]
    clock.append(time.perf_counter())
    readings += [in_use_gb()] if cuda else []

    masks = []
    for image, size, latent in zip(images, sizes, latents):
        decoded = vae.decode(latent)
        if decoded.ndim == 5:
            decoded = decoded.reshape(-1, *decoded.shape[-3:])
        alpha = decoded[0, :, :, 0].float().clamp(0.0, 1.0)
        if tuple(alpha.shape) != (size[1], size[0]):
            raise RuntimeError(
                f"RMBG-3.0 decoded a {alpha.shape[1]} x {alpha.shape[0]} matte for a {size[0]} x {size[1]} image."
            )
        if size != image.size:
            alpha = F.interpolate(
                alpha[None, None], size=(image.height, image.width), mode="bilinear", align_corners=False
            )[0, 0].clamp(0.0, 1.0)
        masks.append(Image.fromarray(np.rint(alpha.cpu().numpy() * 255.0).astype(np.uint8), "L"))
    clock.append(time.perf_counter())

    peak = ""
    if cuda:
        readings += [in_use_gb()]
        used, total = max(readings)
        peak = f", GPU memory in use {used:.1f} of {total:.1f} GB at most"
    phases = ", ".join(
        f"{name} {clock[i + 1] - clock[i]:.1f} s" for i, name in enumerate(("encode", "sample", "decode"))
    )
    _LOG.info("RMBG-3.0 matted %d image(s) at %s: %s%s", len(images), sorted(set(sizes)), phases, peak)
    return masks


__all__ = ["INSTRUCTION", "in_use_gb", "matte_size", "rmbg3_masks"]
