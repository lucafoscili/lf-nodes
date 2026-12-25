"""One existing GLB plus one texture, returned in memory for stock 3D viewers."""
from io import BytesIO
from pathlib import Path
import hashlib

import folder_paths
import torch
from comfy_api.latest import Types, io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.glb_texture import apply_texture_to_glb
from ...utils.helpers.comfy import allowed_path
from ...utils.helpers.logic.normalize_input_image import normalize_input_image
from ...utils.helpers.conversion.tensor_to_pil import tensor_to_pil


def _single(value, name):
    while isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise ValueError(f'{name} requires exactly one value; lists are not supported.')
        value = value[0]
    return value


def _source_path(source):
    source = _single(source, 'source_glb')
    if not isinstance(source, str) or not source.strip():
        raise ValueError('source_glb requires an existing GLB filepath.')
    # An absolute path is the read-only LF file-input seam; a relative name uses Core's annotation rules. Either is
    # kept inside the folders LF Nodes may read.
    path = Path(source)
    if not path.is_absolute():
        path = Path(folder_paths.get_annotated_filepath(source))
    path = allowed_path(path, what='source_glb')
    if path.suffix.lower() != '.glb' or not path.is_file():
        raise ValueError('source_glb must identify an existing .glb file.')
    return path


# region LF_ApplyTextureToGLB
class LF_ApplyTextureToGLB(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_ApplyTextureToGLB",
            display_name="Apply Texture to GLB",
            category=CATEGORY,
            inputs=[
                io.String.Input("source_glb", default="", tooltip=(
                    "Existing GLB: a Comfy input filename, or an absolute path inside ComfyUI's input, output, temp, "
                    "user or model folders or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py. "
                    "Read only; no source copies.")),
                io.Image.Input("texture", tooltip=(
                    "Exactly one RGB/RGBA texture. Preserves supplied alpha and material alpha mode.")),
                io.Int.Input("material_index", default=0, min=0, tooltip=(
                    "Replace only this material base-color map; shared maps on other materials stay unchanged.")),
            ],
            outputs=[
                io.Custom(Input.FILE_3D_GLB).Output(display_name="glb", tooltip=(
                    "In-memory GLB with the selected base-color texture; geometry, UVs, skins and animations "
                    "retained.")),
            ],
            is_input_list=True,
        )

    @classmethod
    def fingerprint_inputs(cls, source_glb, **_) -> str:
        return hashlib.sha256(_source_path(source_glb).read_bytes()).hexdigest()

    @classmethod
    def execute(cls, source_glb, texture, material_index=0, **_) -> io.NodeOutput:
        source = _single(source_glb, "source_glb")
        material = _single(material_index, "material_index")
        images = normalize_input_image(texture)
        if len(images) != 1:
            raise ValueError("texture requires exactly one image; batches/lists are not supported.")
        if type(material) is not int or material < 0:
            raise ValueError("material_index must be a non-negative integer.")
        path = _source_path(source)
        image = images[0].detach().to(dtype=torch.float32)
        if not torch.isfinite(image).all():
            raise ValueError("texture pixels must be finite.")
        result = apply_texture_to_glb(path.read_bytes(), tensor_to_pil(image), material)
        return io.NodeOutput(Types.File3D(BytesIO(result), file_format="glb"))
# endregion


NODE_CLASS_MAPPINGS = {"LF_ApplyTextureToGLB": LF_ApplyTextureToGLB}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_ApplyTextureToGLB": "Apply Texture to GLB"}
