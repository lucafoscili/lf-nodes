"""Label precomputed detector masks without owning model execution."""
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.detection.build_overlay import region_mask_preview
from ...utils.helpers.detection.region_masks import text_region_masks
from ...utils.helpers.logic import normalize_input_image
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_TextRegionMasks(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_TextRegionMasks", "Text Region Masks", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Source image(s), all with the same spatial size."),
                io.Mask.Input("masks", tooltip="Exactly N images × R regions, region-major: all images for each table row. SAM3 Detect: individual_masks=false."),
                JSON.Input("regions", tooltip="Ordered JSON array [{id,prompt,priority}]. Higher priority wins; ties retain earlier rows."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Mask.Output(display_name="masks",
                               tooltip="Disjoint binary masks in image-major, then original region-table order."),
                JSON.Output(display_name="metadata",
                            tooltip="Source size, region rows, image sets, areas, overlap losses and empty warnings."),
                io.Mask.Output(display_name="mask_list",
                               tooltip="All masks as ordered [1,H,W] list items, including empty regions.",
                               is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image=None, masks=None, regions=None, **_) -> io.NodeOutput:
        result = text_region_masks(image, masks, regions)
        batch, metadata, _ = result
        images = normalize_input_image(image)
        nodes = []
        for entry in metadata["mask_sets"]:
            source = images[entry["image_index"]]
            for record in entry["regions"]:
                index = len(nodes)
                label = f"{record['id']} | image {entry['image_index']} | area {record['area']} px"
                if record["empty"]:
                    label += f" | N/A: {record['warning']}"
                nodes.append(create_cached_compare_node(
                    region_mask_preview(source, batch[index]), source,
                    index=index, title=label))
        return io.NodeOutput(*result, ui=show(cls, {"dataset": {"nodes": nodes}, "metadata": metadata}))


NODE_CLASS_MAPPINGS = {"LF_TextRegionMasks": LF_TextRegionMasks}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_TextRegionMasks": "Text Region Masks"}
