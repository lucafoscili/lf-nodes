"""ArcFace identity cosine between Face Align crops; InsightFace ONNX packs from ComfyUI's models."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.face.face_align import face_identity
from ...utils.helpers.face.insightface_onnx import available_packs
from ...utils.helpers.logic import normalize_input_image, normalize_json_input, normalize_list_to_value
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_FaceIdentity(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            'LF_FaceIdentity', 'Face Identity', CATEGORY,
            inputs=[
                io.Image.Input('image', tooltip='Aligned crops from Face Align, in its order.'),
                JSON.Input('metadata', tooltip='The metadata output of the same Face Align.'),
                io.Combo.Input('model_pack', options=available_packs(), tooltip=(
                    'InsightFace pack whose ArcFace model embeds the faces (antelopev2: glintr100; buffalo_l: w600k_r50).')),
                io.Int.Input('reference_index', default=0, min=0, max=4096,
                             tooltip='The face every other face is scored against.'),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                JSON.Output(display_name='identity', tooltip=(
                    'ArcFace cosine of each face against the reference (1 = same embedding), and the full matrix.')),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image=None, metadata=None, model_pack=None, reference_index=0, **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        document = normalize_json_input(normalize_list_to_value(metadata))
        identity = face_identity(images, document, normalize_list_to_value(model_pack),
                                 int(normalize_list_to_value(reference_index)))
        nodes = [{'id': str(pair['image']),
                  'value': f"image {pair['image']} vs {pair['reference']}: cosine {pair['cosine']:.4f}"}
                 for pair in identity['pairs']]
        payload = {'identity': identity, 'dataset': {'nodes': nodes}}
        return io.NodeOutput(identity, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {'LF_FaceIdentity': LF_FaceIdentity}
NODE_DISPLAY_NAME_MAPPINGS = {'LF_FaceIdentity': 'Face Identity'}
