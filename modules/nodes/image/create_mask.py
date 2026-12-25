import torch
import torch.nn.functional as F

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input, MASK_THRESHOLD_COMBO
from ...utils.helpers.comfy import get_tokenizer_from_clip
from ...utils.helpers.conversion import tensor_to_pil
from ...utils.helpers.logic import (
    get_otsu_threshold,
    normalize_input_image,
    normalize_list_to_value,
    normalize_output_image,
    normalize_output_mask,
)
from ...utils.helpers.torch import encode_text_for_sdclip, get_text_encoder_from_clip
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.node import lf_schema, show, ui_widget

# region LF_CreateMask
class LF_CreateMask(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_CreateMask", "Create Mask", CATEGORY,
            inputs=[
                io.Custom(Input.CLIP_PROCESSOR).Input(
                    "processor", tooltip="CLIPSegProcessor from LF_LoadHFModel (segmentation model)."),
                io.Custom(Input.CLIP_MODEL).Input(
                    "model", tooltip="CLIPSegForImageSegmentation from LF_LoadHFModel (segmentation model)."),
                io.Image.Input("image", tooltip="Image tensor to segment."),
                io.String.Input("prompt", tooltip="Text prompt for mask."),
                io.Combo.Input("threshold_mode", options=MASK_THRESHOLD_COMBO, default="otsu", tooltip=(
                    "Thresholding mode: 'fixed' uses the exact threshold value; "
                    "'relative' scales threshold by max probability; 'otsu' auto-computes."
                )),
                io.Clip.Input("clip", optional=True, tooltip=(
                    "Optional Stable-Diffusion CLIP model:\n "
                    "⚠️ Embeddings from this CLIP will not perfectly match the segmentation head—"
                    "expect degraded mask accuracy unless you fine-tune or insert an adapter."
                )),
                io.Float.Input("threshold", default=0.5, min=0.0, max=1.0, step=0.01, optional=True,
                               tooltip="Binarization threshold on mask probabilities (0→1). Lower to include more pixels."),
                io.Float.Input("relative_scale", default=0.5, min=0.0, max=1.0, step=0.01, optional=True,
                               tooltip="Fraction of peak probability to use when in 'relative' mode."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Mask.Output(display_name="mask", tooltip="Generated mask tensor."),
                io.Mask.Output(display_name="mask_list", tooltip="List of generated mask tensors.", is_output_list=True),
                io.Image.Output(display_name="image", tooltip="Original image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of original image tensors.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, processor, model, image, prompt, threshold_mode="otsu", clip=None, threshold=0.5,
                relative_scale=0.5, **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        proc = normalize_list_to_value(processor)
        seg_model = normalize_list_to_value(model)
        prompt = normalize_list_to_value(prompt)
        clip = normalize_list_to_value(clip)
        mode = normalize_list_to_value(threshold_mode)
        fixed_thresh = normalize_list_to_value(threshold)
        rel_scale = normalize_list_to_value(relative_scale)

        seg_model.eval()
        device = next(seg_model.parameters()).device

        mask_images, mask_tensors, nodes = [], [], []

        for idx, img_tensor in enumerate(images):
            pil_img = tensor_to_pil(img_tensor)

            if clip is not None:
                text_encoder = get_text_encoder_from_clip(clip)
                tokenizer   = get_tokenizer_from_clip(clip)
                _, token_ids, attn_mask = encode_text_for_sdclip(
                    text_encoder, tokenizer, prompt, device
                )

                img_inputs   = proc(images=pil_img, return_tensors="pt")
                pixel_values = img_inputs.pixel_values.to(device)

                with torch.no_grad():
                    outputs = seg_model(
                        pixel_values=pixel_values,
                        input_ids=token_ids,
                        attention_mask=attn_mask
                    )
            else:
                inputs = proc(text=prompt, images=pil_img, return_tensors="pt")
                inputs = {k:v.to(device) for k,v in inputs.items()}
                with torch.no_grad():
                    outputs = seg_model(**inputs)

            probs = torch.sigmoid(outputs.logits)
            mask_prob = probs[0,0] if probs.ndim==4 else probs[0]

            if mode == "relative":
                thresh = mask_prob.max().item() * rel_scale
            elif mode == "otsu":
                prob_map = mask_prob.cpu().numpy()
                thresh = get_otsu_threshold(prob_map)
            else:
                thresh = fixed_thresh

            binary = (mask_prob >= thresh).float().unsqueeze(0).unsqueeze(0)
            binary = binary.to(device)
            H, W = img_tensor.shape[1], img_tensor.shape[2]
            up = F.interpolate(binary, size=(H, W), mode="nearest")
            mask_image = up.permute(0, 2, 3, 1)
            mask_rgb = mask_image.repeat(1, 1, 1, 3)
            mask_images.append(mask_rgb)
            mask_tensors.append(up[:, 0])

            nodes.append(
                create_cached_compare_node(
                    img_tensor,
                    mask_rgb,
                    index=idx,
                )
            )

        ui = show(cls, {"dataset": {"nodes": nodes}})

        image_batch, image_list = normalize_output_image(mask_images)
        mask_batch, mask_list = normalize_output_mask(mask_tensors)

        return io.NodeOutput(mask_batch[0], mask_list, image_batch[0], image_list, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_CreateMask": LF_CreateMask,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_CreateMask": "Create Mask",
}
# endregion
