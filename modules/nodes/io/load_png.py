"""Load a PNG as its stored values: 8 or 16 bits, alpha a plain channel."""
import os

import torch

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import allowed_path, safe_send_sync
from ...utils.helpers.ui import create_cached_masonry_node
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
class LF_LoadPNG:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": (_input_pngs(), {
                    "image_upload": True,
                    "tooltip": ("PNG to load from ComfyUI's input (or an annotated temp/output reference, or an absolute "
                                "path inside ComfyUI's input, output, temp, user or model folders or a folder listed "
                                "under lf_nodes_roots in extra_model_paths.yaml). Its stored values are kept: 8 or 16 "
                                "bits, alpha as a channel."),
                }),
            },
            "optional": {
                "ui_widget": (Input.LF_MASONRY, {"default": {}}),
                # A socket, not a widget: a widget here would take an older workflow's saved ui_widget value, since
                # LF's widget comes after a node's own widgets in its saved values.
                "preview": (Input.BOOLEAN, {
                    "default": True,
                    "forceInput": True,
                    "tooltip": ("Show the PNG in the node and keep it in the run's output history (on when "
                                "unconnected). Connect False where a workflow loads many pictures, so its outputs "
                                "hold only what it makes."),
                }),
            },
            "hidden": {"node_id": "UNIQUE_ID"},
        }

    CATEGORY = CATEGORY
    DESCRIPTION = ("Load a PNG without changing its values: 8 or 16-bit, alpha kept as the image's fourth channel "
                   "(and as an uninverted mask), no colour management, orientation or gamma.")
    FUNCTION = FUNCTION
    OUTPUT_IS_LIST = (False, False, False, False, True)
    RETURN_NAMES = ("image", "alpha", "bit_depth", "receipt", "image_list")
    RETURN_TYPES = (Input.IMAGE, Input.MASK, Input.INTEGER, Input.JSON, Input.IMAGE)
    OUTPUT_TOOLTIPS = (
        "The image in 0..1: RGB, or RGBA when the file stores alpha; grey is widened to RGB.",
        "The stored alpha as a mask, not inverted (1 is opaque); all ones when the file has no alpha.",
        "The file's bit depth, 8 or 16: wire it into Save PNG to write the same depth back.",
        "lf.load-png.v1: the file, its size, colour type, bit depth and sha256.",
        "The same image as a one-item list.",
    )

    def on_exec(self, image: str, preview: bool = True, **kwargs):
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
            return {"result": result}
        title = (f"{os.path.basename(path)} | {header['width']} x {header['height']} | {bit_depth}-bit "
                 f"{header['color_type']}")
        dataset = {"nodes": [create_cached_masonry_node(tensor, index=0, label=title)]}
        payload = {"dataset": dataset, "receipt": receipt}
        safe_send_sync("loadpng", payload, kwargs.get("node_id"))
        return {"ui": {"lf_output": [payload]}, "result": result}

    @classmethod
    def IS_CHANGED(cls, image, **_kwargs):
        with open(_resolve(image), "rb") as stream:
            return sha256(stream.read())

    @classmethod
    def VALIDATE_INPUTS(cls, image, **_kwargs):
        try:
            _resolve(image)
        except ValueError as error:
            return str(error)
        return True
# endregion


NODE_CLASS_MAPPINGS = {"LF_LoadPNG": LF_LoadPNG}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_LoadPNG": "Load PNG (stored values)"}
