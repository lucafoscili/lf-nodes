"""CLIPVisionEncode drop-in for DINOv3, whose core encode path raises; never loads a model."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.torch.vision_patch_encode import CROPS, encode_vision_patches, vision_encoding_preview
from ...utils.node import lf_schema, show, ui_widget


class LF_VisionPatchEncode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            'LF_VisionPatchEncode', 'Vision Patch Encode', CATEGORY,
            inputs=[
                io.ClipVision.Input('clip_vision',
                                    tooltip='Model from core CLIPVisionLoader, e.g. dino_v3_vit_h.safetensors.'),
                io.Image.Input('image', tooltip='Image or batch to encode.'),
                io.Combo.Input('crop', options=list(CROPS), tooltip=(
                    'As core CLIPVisionEncode: center crops the square, none stretches the full image.')),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.ClipVisionOutput.Output(display_name='clip_vision_output', tooltip=(
                    'Core CLIP_VISION_OUTPUT with patch tokens (last_hidden_state), image_embeds and image_sizes.')),
            ],
        )

    @classmethod
    def execute(cls, clip_vision=None, image=None, crop='center', **_) -> io.NodeOutput:
        output, encoded = encode_vision_patches(clip_vision, image, crop, return_preview=True)
        payload = vision_encoding_preview(clip_vision, image, crop, output, encoded)
        return io.NodeOutput(output, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {'LF_VisionPatchEncode': LF_VisionPatchEncode}
NODE_DISPLAY_NAME_MAPPINGS = {'LF_VisionPatchEncode': 'Vision Patch Encode'}
