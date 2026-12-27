"""What the image nodes that hand on a batch of frames share: how they end."""

from typing import Any

import torch

from comfy_api.latest import io

from ...utils.helpers.logic import normalize_output_image
from ...utils.helpers.ui import create_cached_masonry_node
from ...utils.node import show

# region show_frames
def show_frames(node: type[io.ComfyNode], frames: torch.Tensor, receipt: dict[str, Any], *, label: str,
                indices_key: str, total_key: str, most: int = 64) -> io.NodeOutput:
    """The outputs of ``frames`` (the batch, ``receipt``, the frames one by one), and the node's widget shown up to
    ``most`` of them, spread from the first to the last, each named ``label`` and its place.

    ``indices_key`` and ``total_key`` are the widget's words for the places shown and for the number of frames.
    """

    count = int(frames.shape[0])
    shown = (list(range(count)) if count <= most
             else [(2 * index * (count - 1) + most - 1) // (2 * (most - 1)) for index in range(most)])
    cells = [create_cached_masonry_node(frames[frame].unsqueeze(0), index=index, label=f"{label} {frame}")
             for index, frame in enumerate(shown)]
    payload = {
        "dataset": {"nodes": cells},
        "receipt": receipt,
        "preview": {
            indices_key: shown,
            "displayedFrameCount": len(shown),
            total_key: count,
            "truncated": len(shown) < count,
        },
    }
    _, frame_list = normalize_output_image(frames)
    return io.NodeOutput(frames, receipt, frame_list, ui=show(node, payload))
# endregion
