from comfy_api.latest import io

from ._inpaint import conditioning_inputs, inpaint_schema, prompt_settings, run_inpaint, sampler_inputs
from ...utils.helpers.logic import normalize_list_to_value

# region LF_Inpaint
class LF_Inpaint(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return inpaint_schema(
            "LF_Inpaint", "Inpaint",
            io.Int.Input("steps", default=16, min=1, max=10000, tooltip="Number of diffusion steps to use."),
            io.Float.Input("denoise_percentage", default=40.0, min=0.0, max=100.0, step=1.0,
                           tooltip="Percentage of denoising to apply."),
            io.Float.Input("cfg", default=7.0, min=0.0, max=100.0, step=0.1,
                           tooltip="Classifier-free guidance scale."),
            io.String.Input("positive_prompt", optional=True, default="",
                            tooltip="The prompt to guide the inpainting process."),
            io.String.Input("negative_prompt", optional=True, default="",
                            tooltip="The prompt to discourage certain elements in the inpainting process."),
            *conditioning_inputs(),
            io.Int.Input("upsample_target", optional=True, default=1024, min=0, max=16384,
                         tooltip="If greater than 0, the image and mask will be upsampled to this size before inpainting."),
            *sampler_inputs(optional=True),
        )

    @classmethod
    def execute(cls, image, mask, model, clip, vae, steps, denoise_percentage, cfg, positive_prompt="",
                negative_prompt="", positive_conditioning=None, negative_conditioning=None, upsample_target=0,
                sampler=None, scheduler=None, **_) -> io.NodeOutput:
        denoise = float(normalize_list_to_value(denoise_percentage)) / 100.0
        return run_inpaint(cls, image, mask, model, clip, vae, {
            "steps": int(normalize_list_to_value(steps)),
            "denoise": max(0.0, min(1.0, denoise)),
            "cfg": float(normalize_list_to_value(cfg)),
            "sampler": normalize_list_to_value(sampler) if sampler is not None else "dpmpp_2m",
            "scheduler": normalize_list_to_value(scheduler) if scheduler is not None else "karras",
            **prompt_settings(positive_prompt, negative_prompt, positive_conditioning, negative_conditioning),
            # Left out, it is 0 here, though the widget's own default is 1024.
            "upsample_target": int(normalize_list_to_value(upsample_target)),
        })
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Inpaint": LF_Inpaint,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Inpaint": "Inpaint",
}
# endregion
