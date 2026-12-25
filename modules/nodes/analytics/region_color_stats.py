"""Registered-image regional color comparison with durable diagnostic previews."""
import logging

from comfy_api.latest import io

from . import CATEGORY
from ..image.side_by_side import compose_side_by_side
from ...utils.constants import Input
from ...utils.helpers.detection.build_overlay import outline_region_masks, region_mask_preview
from ...utils.helpers.detection.region_masks import region_mask_sets
from ...utils.helpers.logic import normalize_output_image
from ...utils.helpers.torch.region_color_stats import region_color_measurements
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.image_regions import single_image
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_RegionColorStats(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RegionColorStats", "Region color stats", CATEGORY,
            inputs=[
                io.Image.Input("image_a", tooltip="Exactly one RGB/RGBA reference sRGB image."),
                io.Image.Input("image_b", tooltip="Exactly one registered RGB/RGBA sRGB image, same H,W as A."),
                io.Mask.Input("masks", tooltip="One shared region-mask set or two image-major A/B sets."),
                JSON.Input("metadata", tooltip="Matching lf.text-region-masks.v1 metadata; region IDs and order must agree."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                JSON.Output(display_name="stats", tooltip="lf.region-color-stats.v1: full-region Lab mean/median/std, B-A deltas, matched CIEDE2000, banding and row-profile heuristics."),
                io.Image.Output(display_name="overlay", tooltip="A and B with exact region outlines, side by side at their original shared resolution."),
                io.Image.Output(display_name="overlay_list", tooltip="Single-item list containing the side-by-side diagnostic image.",
                                is_output_list=True),
            ],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image_a=None, image_b=None, masks=None, metadata=None, **_) -> io.NodeOutput:
        a, b = single_image(image_a, "image_a"), single_image(image_b, "image_b")
        if a.shape[-1] not in (3, 4) or b.shape[-1] not in (3, 4):
            raise ValueError("image_a and image_b must use RGB or RGBA channels.")
        if a.shape[1:3] != b.shape[1:3]:
            raise ValueError("image_a and image_b must have exactly the same H,W; resizing is not supported.")
        mask_sets, document = region_mask_sets(masks, metadata)
        if len(mask_sets) not in (1, 2):
            raise ValueError("masks must contain one shared set or exactly two image_a/image_b sets.")
        height, width = a.shape[1:3]
        if document["source_size"] != [width, height] or tuple(mask_sets.shape[-2:]) != (height, width):
            raise ValueError("masks and metadata source_size must match image_a/image_b H,W.")
        stats = region_color_measurements(a, b, mask_sets, document)
        for region in stats["regions"]:
            if region["warnings"]:
                logging.warning("LF_RegionColorStats region %s: %s", region["id"], " ".join(region["warnings"]))
        outlined_a = outline_region_masks(a, mask_sets[0])
        outlined_b = outline_region_masks(b, mask_sets[-1])
        overlay = compose_side_by_side(outlined_a, outlined_b, gap_px=8)
        batches, image_list = normalize_output_image([overlay])
        dataset = {"nodes": [create_cached_compare_node(
            outlined_a, outlined_b, index=0, title="Region outlines: A / B", debug=overlay)]}
        for index, row in enumerate(stats['regions']):
            distance = row['ciede2000']['mean'] if row['ciede2000'] is not None else None
            distance_label = f"{distance:.3f}" if distance is not None else 'N/A'
            means = ['N/A' if row[side]['lab_mean'] is None else
                     ','.join(f'{value:.2f}' for value in row[side]['lab_mean']) for side in ('a', 'b')]
            delta = row['delta_b_minus_a']['lab_mean']
            delta_label = 'N/A' if delta is None else ','.join(f'{value:+.2f}' for value in delta)
            label = (f"{row['id']} | DE00 {distance_label} | Lab A [{means[0]}] B [{means[1]}] "
                     f"| B-A [{delta_label}]")
            if row['warnings']:
                label += ' | ' + ' '.join(row['warnings'])
            dataset['nodes'].append(create_cached_compare_node(
                region_mask_preview(a, mask_sets[0, index], isolate=True),
                region_mask_preview(b, mask_sets[-1, index], isolate=True),
                index=index + 1, title=label))
        payload = {"dataset": dataset, "stats": stats}
        return io.NodeOutput(stats, batches[0], image_list, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_RegionColorStats": LF_RegionColorStats}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_RegionColorStats": "Region color stats"}
