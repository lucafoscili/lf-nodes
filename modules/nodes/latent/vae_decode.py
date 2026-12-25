from comfy_api.latest import io

from . import CATEGORY
from ._report import compression_lines, distinct_shapes
from ...utils.constants import Input
from ...utils.helpers.logic import (
    normalize_input_latent_batches,
    normalize_list_to_value,
    normalize_output_image,
)
from ...utils.node import lf_schema, tell, ui_widget

# region LF_VAEDecode
class LF_VAEDecode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VAEDecode", "VAE Decode", CATEGORY,
            inputs=[
                io.Latent.Input("samples", tooltip="The latent to be decoded."),
                io.Vae.Input("vae", tooltip="The VAE model used for decoding the latent."),
                ui_widget(Input.LF_CODE),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Decoded image."),
                io.Image.Output(display_name="image_list", tooltip="List of decoded images.", is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, samples, vae, **_) -> io.NodeOutput:
        vae = normalize_list_to_value(vae)
        if vae is None:
            raise RuntimeError("VAE is required for decoding.")

        latent_batches = normalize_input_latent_batches(samples)
        total = sum(int(latent["samples"].shape[0]) for latent in latent_batches)
        tell(cls, {"value": f"## VAE Decode\n\n- Starting decode for `{total}` sample(s)…"})

        decoded_images = []
        for latent in latent_batches:
            images = vae.decode(latent["samples"])
            if hasattr(images, "dim") and images.dim() == 5:  # a video's batches of frames, one after the other
                images = images.reshape(-1, *images.shape[-3:])
            _, single_images = normalize_output_image(images)
            decoded_images.extend(single_images)

        batch_groups, image_list = normalize_output_image(decoded_images)
        primary_batch = batch_groups[0]
        b, h, w, c = primary_batch.shape

        log_lines = [
            "## VAE Decode\n\n",
            f"- Input latent keys: `{list(latent_batches[0].keys())}`",
            f"- Primary compatible image batch: `{b}x{h}x{w}x{c}`",
            f"- Per-item image shapes: `{distinct_shapes(image_list)}`",
            f"- Completed decoding `{total}` sample(s).",
            *compression_lines(vae, "decode"),
        ]
        tell(cls, {"value": "\n".join(log_lines)})

        return io.NodeOutput(primary_batch, image_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_VAEDecode": LF_VAEDecode,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_VAEDecode": "VAE Decode",
}
# endregion
