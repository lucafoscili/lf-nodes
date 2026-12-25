from comfy_api.latest import io

from . import LazySwitch, switch_schema, switched
from ...utils.helpers.logic import normalize_output_mask

# region LF_SwitchMask
class LF_SwitchMask(LazySwitch, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return switch_schema(
            "LF_SwitchMask", "Switch Mask", io.Mask, lazy=True,
            outputs=[
                io.Mask.Output(display_name="mask", tooltip="Final output mask."),
                io.Mask.Output(display_name="mask_list", tooltip="List of all output masks (if any).",
                               is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, boolean, on_true=None, on_false=None, **_) -> io.NodeOutput:
        value = switched(cls, boolean, on_true, on_false)
        mask_batches, mask_list = normalize_output_mask(value)

        return io.NodeOutput(mask_batches[0], mask_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SwitchMask": LF_SwitchMask,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SwitchMask": "Switch Mask",
}
# endregion
