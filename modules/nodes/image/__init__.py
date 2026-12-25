from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX, Input
from ...utils.helpers.logic import normalize_output_image
from ...utils.helpers.ui import create_resize_node
from ...utils.node import lf_schema, show, ui_widget

CATEGORY = f"{CATEGORY_PREFIX}/Image"

# region viewer_schema
def viewer_schema(node_id: str, display_name: str, widget: str, **flags) -> io.Schema:
    """A viewer's schema: pictures in, the same pictures out, the widget of kind ``widget`` that shows them, and the end
    of a graph.

    ``flags`` are the schema's own, as ``lf_schema`` takes them.
    """

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[
            io.Image.Input("image", tooltip="Input image tensor or a list of image tensors."),
            ui_widget(widget),
        ],
        outputs=[
            io.Image.Output(display_name="image", tooltip="Pass-through image tensor."),
            io.Image.Output(display_name="image_list", tooltip="List of pass-through image tensors.",
                            is_output_list=True),
        ],
        is_output_node=True,
        **flags,
    )
# endregion

# region viewer_output
def viewer_output(node: type[io.ComfyNode], images: list, cells: list[dict]) -> io.NodeOutput:
    """A viewer's two outputs for ``images``, and its widget shown ``cells``, one a picture."""

    batches, image_list = normalize_output_image(images)
    return io.NodeOutput(batches[0], image_list, ui=show(node, {"dataset": {"nodes": cells}}))
# endregion

# region resize_schema
def resize_schema(node_id: str, display_name: str, *settings: io.Input) -> io.Schema:
    """A resize's schema: pictures and its settings in; the pictures, their count and a tree of their sizes out."""

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[
            io.Image.Input("image", tooltip="Input image tensor or a list of image tensors."),
            *settings,
            ui_widget(Input.LF_TREE),
        ],
        outputs=[
            io.Image.Output(display_name="image", tooltip="Resized image tensor."),
            io.Image.Output(display_name="image_list", tooltip="List of resized image tensors.", is_output_list=True),
            io.Int.Output(display_name="count", tooltip="Count of resized images."),
        ],
        is_input_list=True,
    )
# endregion

# region resize_output
def resize_output(node: type[io.ComfyNode], images: list, resized: list) -> io.NodeOutput:
    """A resize's three outputs for ``resized``, and its widget shown each picture's size before and after."""

    count = len(resized)
    summary = f"Resized {count} {'image' if count == 1 else 'images'}"
    sizes = [create_resize_node(*before.shape[1:3], *after.shape[1:3], index)
             for index, (before, after) in enumerate(zip(images, resized))]
    root = {"children": sizes, "icon": "hexagon-info", "id": summary, "value": summary}

    batches, image_list = normalize_output_image(resized)
    return io.NodeOutput(batches[0], image_list, count, ui=show(node, {"dataset": {"nodes": [root]}}))
# endregion
