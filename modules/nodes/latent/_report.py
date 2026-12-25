"""What the two VAE nodes say alike in the log they send their widget."""

from collections.abc import Iterable
from typing import Any

import torch

# region distinct_shapes
def distinct_shapes(tensors: Iterable[torch.Tensor]) -> list[tuple[int, ...]]:
    """Each shape among ``tensors`` once, in the order they first come."""

    return list(dict.fromkeys(tuple(int(size) for size in tensor.shape) for tensor in tensors))
# endregion

# region compression_lines
def compression_lines(vae: Any, direction: str) -> list[str]:
    """How much ``vae`` says it compresses on its way to ``direction``, "encode" or "decode": a line for space and one
    for time, and none where it does not say or fails to."""

    lines = []
    for label, kind in (("Spatial", "spacial"), ("Temporal", "temporal")):  # "spacial" is how ComfyUI spells it
        ask = getattr(vae, f"{kind}_compression_{direction}", None)
        try:
            factor = ask() if callable(ask) else None
        except Exception:
            factor = None
        if factor is not None:
            lines.append(f"- {label} compression ({direction}): `{factor}`")
    return lines
# endregion
