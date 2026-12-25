from __future__ import annotations

import hashlib
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Callable, Dict, Iterator, Sequence, Tuple

import numpy as np
import torch
from PIL import Image

from ...utils.helpers.conversion import (
    hex_to_tuple,
    normalize_hex_color,
    numpy_to_tensor,
    tensor_to_pil,
)
from ...utils.helpers.detection.rembg import get_rembg_session, load_rembg
from ...utils.helpers.ui import cache_generated_preview

RemoveImage = Callable[[Image.Image], Image.Image | bytes]

RMBG3_MODELS = ("diffusion_model", "text_encoder", "vae")
"""The ComfyUI models RMBG-3.0 renders its matte with, by the node's input names."""


def _with_mask(image: Image.Image, mask: Image.Image) -> Image.Image:
    """IMAGE's colours with MASK as alpha, intersected with any alpha IMAGE has (a clear pixel stays clear)."""
    if "A" in image.getbands():
        alpha = np.asarray(image.getchannel("A"), dtype=np.float32) / 255.0
        mask = Image.fromarray(np.rint(np.asarray(mask, dtype=np.float32) * alpha).astype(np.uint8))
    cutout = image.convert("RGBA")
    cutout.putalpha(mask)
    return cutout


def _picture_key(picture: Image.Image) -> str:
    rgb = picture.convert("RGB")
    return f"{rgb.size}:{hashlib.blake2b(rgb.tobytes(), digest_size=16).hexdigest()}"


@contextmanager
def background_removal_session(
    model_name: str, *, images: Sequence[torch.Tensor] = (), **models: Any
) -> Iterator[RemoveImage]:
    """Own one backend for a complete node execution, including mixed image sizes.

    RMBG-3.0 renders its matte with the ComfyUI models named in RMBG3_MODELS, every one required; it mattes IMAGES
    up front in one pass of each model, and an image it was not given there on its own when asked. Models given to
    any other backend are refused by name, never ignored.
    """
    given = sorted(name for name, value in models.items() if value is not None)
    unknown = sorted(set(models) - set(RMBG3_MODELS))
    if unknown:
        raise ValueError(f"background removal takes no {', '.join(unknown)}.")
    if model_name == "RMBG-3.0":
        missing = [name for name in RMBG3_MODELS if models.get(name) is None]
        if missing:
            raise ValueError(
                "RMBG-3.0 renders its matte with ComfyUI's own models: connect "
                f"{', '.join(missing)} (Load Diffusion Model: rmbg3; Load CLIP: qwen3vl_4b, type fibo2; "
                "Load VAE: flux2-vae)."
            )
        from ...utils.helpers.detection.rmbg3 import rmbg3_masks

        backend = {name: models[name] for name in RMBG3_MODELS}
        pictures = [tensor_to_pil(image).convert("RGB") for image in images]
        rendered = {
            _picture_key(picture): mask
            for picture, mask in zip(pictures, rmbg3_masks(pictures, **backend))
        }

        def remove_rendered(image: Image.Image) -> Image.Image:
            mask = rendered.get(_picture_key(image))
            if mask is None:
                mask = rmbg3_masks([image.convert("RGB")], **backend)[0]
            return _with_mask(image, mask)

        yield remove_rendered
        return
    if given:
        raise ValueError(
            f"{', '.join(given)} feed RMBG-3.0 alone, and the model is {model_name}: choose RMBG-3.0 or "
            "disconnect them."
        )
    if model_name == "RMBG-2.0":
        from ...utils.helpers.detection.rmbg2 import rmbg2_session

        with rmbg2_session() as predict_mask:
            yield lambda image: _with_mask(image, predict_mask(image.convert("RGB")))
    else:
        session = get_rembg_session(model_name)
        remove = load_rembg().remove
        yield lambda image: remove(image, session=session)


@dataclass
class BackgroundRemovalResult:
    """
    Represents the result of a background removal operation.

    Attributes:
        composite (torch.Tensor): The image with the background removed and replaced, typically with transparency or a new background.
        cutout (torch.Tensor): The foreground object extracted from the original image.
        mask (torch.Tensor): The binary or alpha mask indicating the foreground region.
        stats (Dict[str, Any]): Additional statistics or metadata about the background removal process.
    """
    composite: torch.Tensor
    cutout: torch.Tensor
    mask: torch.Tensor
    stats: Dict[str, Any]

# region Helpers
def _ensure_rgba_image(value: Image.Image | bytes) -> Image.Image:
    """
    Ensures that the input image is in RGBA mode.

    Args:
        value (Image.Image | bytes): The input image, either as a PIL Image object or as bytes.

    Returns:
        Image.Image: The image in RGBA mode.

    Raises:
        UnidentifiedImageError: If the input bytes cannot be opened as an image.
    """
    image: Image.Image
    if isinstance(value, Image.Image):
        image = value
    else:
        image = Image.open(BytesIO(value))
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    return image

def _compute_stats(alpha: np.ndarray, width: int, height: int) -> Dict[str, Any]:
    """
    Computes statistics about the foreground and background regions in an alpha mask.

    Args:
        alpha (np.ndarray): A 2D numpy array representing the alpha mask, where values > 0.01 are considered foreground.
        width (int): The width of the image.
        height (int): The height of the image.

    Returns:
        Dict[str, Any]: A dictionary containing:
            - "width": The width of the image.
            - "height": The height of the image.
            - "foreground_pixels": Number of pixels classified as foreground.
            - "background_pixels": Number of pixels classified as background.
            - "foreground_ratio": Ratio of foreground coverage (mean of alpha values).
            - "bounding_box" (optional): [x_min, y_min, x_max, y_max] coordinates of the foreground bounding box, if any foreground pixels are present.
    """
    foreground_mask = alpha > 0.01
    foreground_pixels = int(foreground_mask.sum())
    total_pixels = int(alpha.size)
    background_pixels = total_pixels - foreground_pixels
    coverage = float(alpha.mean())

    stats: Dict[str, Any] = {
        "width": width,
        "height": height,
        "foreground_pixels": foreground_pixels,
        "background_pixels": background_pixels,
        "foreground_ratio": coverage,
    }

    if foreground_pixels:
        ys, xs = np.nonzero(foreground_mask)
        bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        stats["bounding_box"] = bbox

    return stats
# endregion

# region Apply Background Removal
def apply_background_removal(
    image: torch.Tensor,
    *,
    transparent_background: bool,
    background_color: str,
    model_name: str,
    remover: RemoveImage | None = None,
) -> BackgroundRemovalResult:
    """
    Removes the background from an input image tensor using a specified model, and returns the processed results.

    Args:
        image (torch.Tensor): The input image tensor to process.
        transparent_background (bool): If True, the output image will have a transparent background; 
            otherwise, the background will be filled with the specified color.
        background_color (str): The hex color code (e.g., "#FFFFFF") to use for the background if transparency is not desired.
        model_name (str): The name of the background removal model to use.

    Returns:
        BackgroundRemovalResult: An object containing:
            - composite (torch.Tensor): The final image tensor with the background removed or replaced.
            - cutout (torch.Tensor): The cutout image tensor with alpha channel.
            - mask (torch.Tensor): The alpha mask tensor indicating foreground regions.
            - stats (dict): Statistics and metadata about the background removal process.
    """
    normalized_color = normalize_hex_color(background_color)
    pil_image = tensor_to_pil(image)
    context = nullcontext(remover) if remover is not None else background_removal_session(model_name)
    with context as remove_image:
        removed = remove_image(pil_image)
    cutout_image = _ensure_rgba_image(removed)

    alpha = np.array(cutout_image.getchannel("A"), dtype=np.float32) / 255.0
    mask_tensor = torch.from_numpy(alpha).unsqueeze(0)

    if transparent_background:
        composite_image = cutout_image
    else:
        rgb = hex_to_tuple(normalized_color)
        background = Image.new("RGBA", cutout_image.size, rgb + (255,))
        composite_image = Image.alpha_composite(background, cutout_image).convert("RGB")

    composite_tensor = numpy_to_tensor(np.array(composite_image))
    cutout_tensor = numpy_to_tensor(np.array(cutout_image))
    stats = _compute_stats(alpha, cutout_image.width, cutout_image.height)
    stats.update(
        {
            "model": model_name,
            "transparent_background": transparent_background,
            "background_color": normalized_color,
        }
    )

    return BackgroundRemovalResult(
        composite=composite_tensor,
        cutout=cutout_tensor,
        mask=mask_tensor,
        stats=stats,
    )
# endregion

# region Background Remover Effect
def background_remover_effect(
    image: torch.Tensor,
    *,
    transparent_background: bool,
    background_color: str,
    model_name: str,
    remover: RemoveImage | None = None,
) -> Tuple[torch.Tensor, Dict[str, Any]]:
    """Apply background removal and prepare auxiliary artifacts for UI consumption."""

    result = apply_background_removal(
        image,
        transparent_background=transparent_background,
        background_color=background_color,
        model_name=model_name,
        remover=remover,
    )

    cutout_url = cache_generated_preview(result.cutout).url
    mask_preview = result.mask.unsqueeze(-1).repeat(1, 1, 1, 3)
    mask_url = cache_generated_preview(mask_preview).url

    payload: Dict[str, Any] = {
        "mask": mask_url,
        "cutout": cutout_url,
        "stats": result.stats,
        "mask_tensor": result.mask,
        "cutout_tensor": result.cutout,
    }

    return result.composite, payload
# endregion

__all__ = [
    "BackgroundRemovalResult",
    "RMBG3_MODELS",
    "background_removal_session",
    "apply_background_removal",
    "background_remover_effect",
]
