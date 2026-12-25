"""Scale a selected group of GLB skin joints, preserving animation tracks."""
from io import BytesIO

from comfy_api.latest import Types, io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.glb_transform import scale_glb_nodes
from ...utils.node import JSON

GLB = io.Custom(Input.FILE_3D_GLB)  # io.File3DGLB is newer than 0.3.48, the oldest ComfyUI the pack loads in


def _single(value, name):
    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise ValueError(f'{name} requires exactly one value; batches/lists are not supported.')
        value = value[0]
    return value


# region LF_ScaleGLBNodes
class LF_ScaleGLBNodes(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_ScaleGLBNodes",
            display_name="Scale GLB Nodes",
            category=CATEGORY,
            inputs=[
                GLB.Input("glb", tooltip="Exactly one self-contained GLB. Source files are read only."),
                JSON.Input("targets", tooltip=(
                    "Object with nodes selectors (nodeIndex, optional nodeName/anchorLocal) and optional "
                    "minPercent/maxPercent.")),
                io.Float.Input("percent", default=100.0, min=1.0, max=200.0, step=1.0,
                               tooltip="Uniform scale for this group. 100 preserves the original GLB bytes."),
            ],
            outputs=[
                GLB.Output(display_name="glb", tooltip=(
                    "In-memory GLB with scaled joint subtrees; original animation tracks and embedded resources "
                    "preserved.")),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, glb, targets, percent=100.0, **_) -> io.NodeOutput:
        glb, targets, percent = (_single(glb, "glb"), _single(targets, "targets"), _single(percent, "percent"))
        if not isinstance(glb, Types.File3D) or glb.format != "glb":
            raise ValueError("glb requires a FILE_3D_GLB File3D input.")
        result = scale_glb_nodes(glb.get_bytes(), targets, percent)
        return io.NodeOutput(Types.File3D(BytesIO(result), file_format="glb"))
# endregion


NODE_CLASS_MAPPINGS = {"LF_ScaleGLBNodes": LF_ScaleGLBNodes}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_ScaleGLBNodes": "Scale GLB Nodes"}
