from comfy_api.latest import io

from ._inpaint import conditioning_inputs, inpaint_schema, prompt_settings, run_inpaint, sampler_inputs
from ...utils.constants import INT_MAX
from ...utils.helpers.logic import normalize_list_to_value

# region LF_InpaintAdvanced
class LF_InpaintAdvanced(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return inpaint_schema(
            "LF_InpaintAdvanced", "Inpaint (adv.)",
            io.Int.Input("steps", default=20, min=1, max=10000, tooltip="Number of diffusion steps to use."),
            io.Float.Input("denoise", default=0.45, min=0.0, max=1.0, step=0.01,
                           tooltip="Denoising strength. Higher values produce more changes."),
            io.Float.Input("cfg", default=7.0, min=0.0, max=100.0, step=0.01,
                           tooltip="Classifier-Free Guidance scale. Higher values increase adherence to the prompt."),
            *sampler_inputs(),
            io.Int.Input("seed", default=-1, min=-1, max=INT_MAX,
                         tooltip="Seed for the random number generator. Use -1 for a random seed."),
            io.String.Input("positive_prompt", optional=True, default="",
                            tooltip="Prompt to guide the inpainting process."),
            io.String.Input("negative_prompt", optional=True, default="",
                            tooltip="Prompt to discourage certain elements in the inpainting process."),
            *conditioning_inputs(),
            io.Boolean.Input("roi_auto", optional=True, default=True,
                             tooltip="Whether to automatically determine the ROI."),
            io.Int.Input("roi_padding", optional=True, default=32, min=0, max=2048,
                         tooltip="Padding to apply to the ROI."),
            io.Int.Input("roi_align", optional=True, default=8, min=1, max=128, tooltip="Alignment for the ROI."),
            io.Boolean.Input("roi_align_auto", optional=True, default=False,
                             tooltip="Whether to automatically determine the ROI alignment."),
            io.Int.Input("roi_min_size", optional=True, default=64, min=1, max=4096,
                         tooltip="Minimum size for the ROI."),
            io.Int.Input("dilate", optional=True, default=0, min=0, max=256, tooltip="Amount to dilate the ROI."),
            io.Int.Input("feather", optional=True, default=0, min=0, max=256, tooltip="Amount to feather the ROI."),
            io.Int.Input("upsample_target", optional=True, default=0, min=0, max=16384,
                         tooltip="Target size for upsampling."),
        )

    @classmethod
    def execute(cls, image, mask, model, clip, vae, steps, denoise, cfg, sampler, scheduler, seed, positive_prompt="",
                negative_prompt="", positive_conditioning=None, negative_conditioning=None, roi_auto=True,
                roi_padding=32, roi_align=8, roi_align_auto=False, roi_min_size=64, dilate=0, feather=0,
                upsample_target=0, **_) -> io.NodeOutput:
        # Asked for ahead of the models, so that a graph lacking both hears of the mask.
        if mask is None:
            raise ValueError("Mask is required for inpaint filter node.")

        return run_inpaint(cls, image, mask, model, clip, vae, {
            "steps": int(normalize_list_to_value(steps)),
            "denoise": float(normalize_list_to_value(denoise)),
            "cfg": float(normalize_list_to_value(cfg)),
            "sampler": normalize_list_to_value(sampler),
            "scheduler": normalize_list_to_value(scheduler),
            "seed": int(normalize_list_to_value(seed)),
            **prompt_settings(positive_prompt, negative_prompt, positive_conditioning, negative_conditioning),
            "roi_auto": bool(normalize_list_to_value(roi_auto)),
            "roi_padding": int(normalize_list_to_value(roi_padding)),
            "roi_align": int(normalize_list_to_value(roi_align)),
            "roi_align_auto": bool(normalize_list_to_value(roi_align_auto)),
            "roi_min_size": int(normalize_list_to_value(roi_min_size)),
            "dilate": int(normalize_list_to_value(dilate)),
            "feather": int(normalize_list_to_value(feather)),
            "upsample_target": int(normalize_list_to_value(upsample_target)),
        })
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_InpaintAdvanced": LF_InpaintAdvanced,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_InpaintAdvanced": "Inpaint (adv.)",
}
# endregion
