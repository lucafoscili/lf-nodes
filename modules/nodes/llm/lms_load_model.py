"""A workflow dependency that loads one LM Studio LLM."""

from comfy_api.latest import io

from . import CATEGORY
from ._lm_studio import Residency, timeout_input, url_input
from ...utils.helpers.api.lm_studio_lifecycle import lifecycle_scalar, load_lm_studio_model


# region LF_LMSLoadModel
class LF_LMSLoadModel(Residency, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_LMSLoadModel",
            display_name="LMS Load Model",
            category=CATEGORY,
            is_input_list=True,
            inputs=[
                io.String.Input("model", default="",
                                tooltip="Exact downloaded LM Studio model key. Reuses its sole loaded instance."),
                url_input("LM Studio native chat URL; uses the matching models/load endpoint."),
                timeout_input(),
            ],
            outputs=[
                io.String.Output(display_name="instance_id",
                                 tooltip="Exact loaded instance ID. Connect to Prompt Maker model and LMS Unload Model "
                                         "instance_id."),
            ],
        )

    @classmethod
    def execute(cls, model, url, timeout=120, **_) -> io.NodeOutput:
        instance_id = load_lm_studio_model(
            lifecycle_scalar(model, "model"),
            lifecycle_scalar(url, "url"),
            lifecycle_scalar(timeout, "timeout"),
        )
        return io.NodeOutput(instance_id)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LMSLoadModel": LF_LMSLoadModel,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LMSLoadModel": "LMS Load Model",
}
# endregion
