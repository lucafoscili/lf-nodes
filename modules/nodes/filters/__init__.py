from collections.abc import Callable
from typing import Any

import torch

from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX, Input
from ...utils.helpers.logic import normalize_input_image, normalize_output_image
from ...utils.helpers.torch.process_and_save_image import process_and_save_image
from ...utils.node import lf_schema, show, ui_widget

CATEGORY = f"{CATEGORY_PREFIX}/Filters"

# region filter_schema
def filter_schema(node_id: str, display_name: str, done: str, *settings: io.Input,
                  image_tooltip: str = "Input image tensor or a list of image tensors.", **flags: Any) -> io.Schema:
    """A filter's schema: pictures and its settings in, the pictures out, a compare widget between the two.

    ``done`` says what happened to them: "Image tensor with brightness adjusted." ``flags`` are the schema's own, as
    ``lf_schema`` takes them.
    """

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[
            io.Image.Input("image", tooltip=image_tooltip),
            *settings,
            ui_widget(Input.LF_COMPARE),
        ],
        outputs=[
            io.Image.Output(display_name="image", tooltip=f"Image tensor with {done}."),
            io.Image.Output(display_name="image_list", tooltip=f"List of image tensors with {done}.",
                            is_output_list=True),
        ],
        **flags,
    )
# endregion

# region run_filter
def run_filter(node: type[io.ComfyNode], image: torch.Tensor, effect: Callable[..., torch.Tensor],
               **settings: Any) -> io.NodeOutput:
    """``effect`` on every picture of ``image``, each shown beside the one it came from.

    A node that moved from the older API may take more than ``execute`` names: a link can bring a list where one value
    belongs (``normalize_list_to_value``), and a saved graph can still link an input that is gone (``**_``).
    """

    compared: list[dict] = []
    pictures = process_and_save_image(normalize_input_image(image), effect, settings, compared)
    batches, image_list = normalize_output_image(pictures)
    return io.NodeOutput(batches[0], image_list, ui=show(node, {"dataset": {"nodes": compared}}))
# endregion
