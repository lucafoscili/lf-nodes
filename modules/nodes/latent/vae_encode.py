from comfy_api.latest import io

from . import CATEGORY
from ._report import compression_lines, distinct_shapes
from ...utils.constants import Input
from ...utils.helpers.logic import (
    normalize_input_image_batches,
    normalize_list_to_value,
    normalize_output_latents,
)
from ...utils.node import lf_schema, tell, ui_widget

# region LF_VAEEncode
class LF_VAEEncode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VAEEncode", "VAE Encode", CATEGORY,
            inputs=[
                io.Image.Input("pixels", tooltip="The image to be encoded into latent space."),
                io.Vae.Input("vae", tooltip="The VAE model used for encoding the image."),
                ui_widget(Input.LF_CODE),
            ],
            outputs=[
                io.Latent.Output(display_name="latent", tooltip="Encoded latent representation."),
                io.Latent.Output(display_name="latent_list", tooltip="List of encoded latent representations.",
                                 is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, pixels, vae, **_) -> io.NodeOutput:
        vae = normalize_list_to_value(vae)
        if vae is None:
            raise RuntimeError("VAE is required for encoding.")

        image_batches = normalize_input_image_batches(pixels)
        if not image_batches:
            raise RuntimeError("No valid images provided for encoding.")

        total = sum(int(image.shape[0]) for image in image_batches)
        tell(cls, {"value": f"## VAE Encode\n\n- Starting encode for `{total}` image(s)…"})

        encoded_latents = [{"samples": vae.encode(image[:, :, :, :3])} for image in image_batches]
        latent_batch, latent_list = normalize_output_latents(encoded_latents)
        b, c, h, w = latent_batch["samples"].shape

        log_lines = [
            "## VAE Encode\n\n",
            f"- Input image count: `{total}`",
            f"- Primary compatible latent batch: `{b}x{c}x{h}x{w}`",
            f"- Per-item latent shapes: `{distinct_shapes(latent['samples'] for latent in latent_list)}`",
            f"- Completed encoding `{total}` image(s).",
            *compression_lines(vae, "encode"),
        ]
        tell(cls, {"value": "\n".join(log_lines)})

        return io.NodeOutput(latent_batch, latent_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_VAEEncode": LF_VAEEncode,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_VAEEncode": "VAE Encode",
}
# endregion
