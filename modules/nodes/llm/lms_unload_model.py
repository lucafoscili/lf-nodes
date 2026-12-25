"""A workflow dependency that releases one LM Studio LLM."""

from comfy_api.latest import io

from . import CATEGORY
from ._lm_studio import Residency, timeout_input, url_input
from ...utils.helpers.api.lm_studio_lifecycle import lifecycle_scalar, unload_lm_studio_model


# region LF_LMSUnloadModel
class LF_LMSUnloadModel(Residency, io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_LMSUnloadModel",
            display_name="LMS Unload Model",
            category=CATEGORY,
            is_input_list=True,
            inputs=[
                io.String.Input("prompt", force_input=True,
                                tooltip="Completed prompt. Connect the output prompt onward to order downstream "
                                        "generation after unload."),
                io.String.Input("instance_id", force_input=True,
                                tooltip="Exact instance ID from LMS Load Model. Only this instance is unloaded."),
                url_input("Same LM Studio native chat URL used by LMS Load Model."),
                timeout_input(),
            ],
            outputs=[
                io.String.Output(display_name="prompt",
                                 tooltip="Unchanged prompt, available only after the exact instance is unloaded."),
            ],
        )

    @classmethod
    def execute(cls, prompt, instance_id, url, timeout=120, **_) -> io.NodeOutput:
        completed_prompt = lifecycle_scalar(prompt, "prompt")
        if not isinstance(completed_prompt, str):
            raise ValueError("prompt must be a string.")
        unload_lm_studio_model(
            lifecycle_scalar(instance_id, "instance_id"),
            lifecycle_scalar(url, "url"),
            lifecycle_scalar(timeout, "timeout"),
        )
        return io.NodeOutput(completed_prompt)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LMSUnloadModel": LF_LMSUnloadModel,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LMSUnloadModel": "LMS Unload Model",
}
# endregion
