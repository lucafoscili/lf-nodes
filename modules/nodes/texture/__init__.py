"""What the texture nodes share: their schema, and what they give and send."""

import torch

from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX, Input
from ...utils.helpers.logic import normalize_output_image
from ...utils.node import JSON, lf_schema, show, ui_widget

CATEGORY = f"{CATEGORY_PREFIX}/Texture"

# region texture_schema
def texture_schema(node_id: str, display_name: str, description: str, *inputs: io.Input, image_tooltip: str,
                   receipt_tooltip: str, list_tooltip: str, receipt_name: str = "report") -> io.Schema:
    """A texture node's schema: lists in, a compare widget, and out the pictures with a receipt of what was done."""

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[*inputs, ui_widget(Input.LF_COMPARE)],
        outputs=[
            io.Image.Output(display_name="image", tooltip=image_tooltip),
            JSON.Output(display_name=receipt_name, tooltip=receipt_tooltip),
            io.Image.Output(display_name="image_list", tooltip=list_tooltip, is_output_list=True),
        ],
        description=description,
        is_input_list=True,
    )
# endregion

# region texture_output
def texture_output(node: type[io.ComfyNode], results: list[torch.Tensor], receipt: dict,
                   compared: list[dict]) -> io.NodeOutput:
    """The first image batch, its receipt and the authoritative list; ``compared`` are the rows of the node's widget."""

    batches, image_list = normalize_output_image([image[None] for image in results])
    payload = {"dataset": {"nodes": compared}, "receipt": receipt}
    return io.NodeOutput(batches[0], receipt, image_list, ui=show(node, payload))
# endregion
