"""Load a PNG as its stored values: 8 or 16 bits, alpha a plain channel."""
import os

import torch

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import allowed_path
from ...utils.helpers.ui import create_cached_masonry_node
from ...utils.node import JSON, lf_schema, show, ui_widget
from ...utils.stored_png import ROUNDING, read_png, sha256, to_tensor

SCHEMA = "lf.load-png.v1"


def _folder_paths():
    import folder_paths  # Comfy's own resolver for "name.png [input]" references.

    return folder_paths


def _input_pngs() -> list[str]:
    try:
        directory = _folder_paths().get_input_directory()
        names = os.listdir(directory)
    except (OSError, TypeError):
        return []
    return sorted(name for name in names
                  if name.lower().endswith(".png") and os.path.isfile(os.path.join(directory, name)))


def _resolve(image: str) -> str:
    """A Comfy reference (``name.png``, ``sub/name.png [output]``) or an absolute file path, kept inside the folders
    LF Nodes may read (:func:`allowed_path`)."""
    if not isinstance(image, str) or not image.strip():
        raise ValueError(f"Invalid image file: {image}")
    path = allowed_path(image if os.path.isabs(image) else _folder_paths().get_annotated_filepath(image), what="image")
    if not path.is_file():
        raise ValueError(f"Invalid image file: {image}")
    return str(path)


# region LF_LoadPNG
class LF_LoadPNG(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadPNG", "Load PNG (stored values)", CATEGORY,
            description=("Load a PNG without changing its values: 8 or 16-bit, alpha kept as the image's fourth "
                         "channel (and as an uninverted mask), no colour management, orientation or gamma."),
            inputs=[
                io.Combo.Input("image", options=_input_pngs(), upload=io.UploadType.image, tooltip=(
                    "PNG to load from ComfyUI's input (or an annotated temp/output reference, or an absolute "
                    "path inside ComfyUI's input, output, temp, user or model folders or a folder listed "
                    "in lf_nodes_roots.txt beside ComfyUI's main.py). Its stored values are kept: 8 or 16 "
                    "bits, alpha as a channel.")),
                ui_widget(Input.LF_MASONRY),
                # A socket, not a widget: a widget here would take an older workflow's saved ui_widget value, since
                # LF's widget comes after a node's own widgets in its saved values.
                io.Boolean.Input("preview", optional=True, default=True, force_input=True, tooltip=(
                    "Show the PNG in the node and keep it in the run's output history (on when "
                    "unconnected). Connect False where a workflow loads many pictures, so its outputs "
                    "hold only what it makes.")),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip=(
                    "The image in 0..1: RGB, or RGBA when the file stores alpha; grey is widened to RGB.")),
                io.Mask.Output(display_name="alpha", tooltip=(
                    "The stored alpha as a mask, not inverted (1 is opaque); all ones when the file has no alpha.")),
                io.Int.Output(display_name="bit_depth", tooltip=(
                    "The file's bit depth, 8 or 16: wire it into Save PNG to write the same depth back.")),
                JSON.Output(display_name="receipt", tooltip=(
                    "lf.load-png.v1: the file, its size, colour type, bit depth and sha256.")),
                io.Image.Output(display_name="image_list", tooltip="The same image as a one-item list.",
                                is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, image: str, preview: bool = True, **_) -> io.NodeOutput:
        path = _resolve(image)
        with open(path, "rb") as stream:
            data = stream.read()
        pixels, header = read_png(data)
        tensor = to_tensor(pixels)
        has_alpha = pixels.shape[2] in (2, 4)
        alpha = tensor[..., 3].clone() if has_alpha else torch.ones(tensor.shape[:3], dtype=torch.float32)
        bit_depth = 16 if pixels.dtype.itemsize == 2 else 8
        receipt = {
            "schema": SCHEMA,
            "file": image,
            "width": header["width"],
            "height": header["height"],
            "color_type": header["color_type"],
            "file_bit_depth": header["bit_depth"],
            "bit_depth": bit_depth,
            "channels": int(tensor.shape[-1]),
            "alpha": has_alpha,
            "scale": 255 if bit_depth == 8 else 65535,
            "rounding_on_save": ROUNDING,
            "sha256": sha256(data),
        }
        result = (tensor, alpha, bit_depth, receipt, [tensor])
        if not preview:
            return io.NodeOutput(*result)
        title = (f"{os.path.basename(path)} | {header['width']} x {header['height']} | {bit_depth}-bit "
                 f"{header['color_type']}")
        dataset = {"nodes": [create_cached_masonry_node(tensor, index=0, label=title)]}
        return io.NodeOutput(*result, ui=show(cls, {"dataset": dataset, "receipt": receipt}))

    @classmethod
    def fingerprint_inputs(cls, image, **_kwargs):
        with open(_resolve(image), "rb") as stream:
            return sha256(stream.read())

    @classmethod
    def validate_inputs(cls, image, **_kwargs):
        try:
            _resolve(image)
        except ValueError as error:
            return str(error)
        return True
# endregion


NODE_CLASS_MAPPINGS = {"LF_LoadPNG": LF_LoadPNG}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_LoadPNG": "Load PNG (stored values)"}
