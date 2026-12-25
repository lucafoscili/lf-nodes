"""Region comparison of core CLIPVisionEncode outputs; never loads a model."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.torch.region_feature_similarity import compare_region_features, render_patch_map
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_RegionFeatureSimilarity(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            'LF_RegionFeatureSimilarity', 'Region Feature Similarity', CATEGORY,
            inputs=[
                io.ClipVisionOutput.Input('features_a', tooltip=(
                    'Core CLIPVisionEncode output for A; pooled-only outputs must encode ordered region crops.')),
                io.ClipVisionOutput.Input('features_b', tooltip=(
                    'Core CLIPVisionEncode output for B using the same model and crop setting.')),
                io.Mask.Input('masks', tooltip='Text Region Masks batch/list: one shared set or two sets in A/B order.'),
                JSON.Input('metadata', tooltip='Matching lf.text-region-masks.v1 metadata, in the same order as masks.'),
                io.String.Input('model_file', default='dino_v3_vit_h.safetensors',
                                tooltip='Filename selected by CLIPVisionLoader, recorded as supplied by the workflow.'),
                io.Combo.Input('crop', options=['none', 'center'], default='none', tooltip=(
                    'Must match both CLIPVisionEncode crop controls; none retains the full image.')),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                JSON.Output(display_name='similarity',
                            tooltip='Per-region feature cosine similarity, model filename and pooling method.'),
                io.Image.Output(display_name='patch_map', tooltip=(
                    'Per-patch A/B cosine at the encoded size: black 1.0, brighter lower, white 0.8 or less. '
                    'Patch outputs only; meaningful for registered or aligned inputs.')),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, features_a=None, features_b=None, masks=None, metadata=None,
                model_file='dino_v3_vit_h.safetensors', crop='none', **_) -> io.NodeOutput:
        similarity, patch_map = compare_region_features(features_a, features_b, masks, metadata,
                                                        model_file, crop, return_map=True)
        details = []
        for index, row in enumerate(similarity['regions']):
            score = row['similarity']
            label = f"{row['id']}: cosine {score:.4f}" if score is not None else f"{row['id']}: N/A"
            if row.get('patch_cosine') is not None:
                label += f" | patch cosine {row['patch_cosine']:.4f}"
            if row.get('warning'):
                label += f" | {row['warning']}"
            details.append({'id': str(index), 'value': label, 'children': [
                {'id': f'{index}_{key}', 'value': f'{key}: {value}'}
                for key, value in row.items()]})
        payload = {'similarity': similarity, 'dataset': {'nodes': details}}
        # The widget is told before the map is drawn, so it has the numbers even where drawing fails.
        ui = show(cls, payload)
        return io.NodeOutput(similarity, render_patch_map(patch_map, similarity), ui=ui)


NODE_CLASS_MAPPINGS = {'LF_RegionFeatureSimilarity': LF_RegionFeatureSimilarity}
NODE_DISPLAY_NAME_MAPPINGS = {'LF_RegionFeatureSimilarity': 'Region Feature Similarity'}
