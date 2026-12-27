"""Edge padding: fill a texture outside its mask from the pixels inside it."""
from comfy_api.latest import io

from . import texture_output, texture_schema
from ...utils.helpers.torch.texture_maps import EDGE_PADDING_METHOD, MASK_THRESHOLD, edge_pad
from ...utils.texture_nodes import PREVIEW_LIMIT, compare_entry, mask_preview, paired_masks, texture_images

SCHEMA = "lf.edge-padding.v1"


class LF_EdgePadding(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return texture_schema(
            "LF_EdgePadding", "Edge padding",
            "Fill every pixel outside the mask from the nearest pixels inside it (push-pull), so mipmaps and "
            "filtering never blend the background into the border of a baked texture or atlas island.",
            io.Image.Input("image", tooltip="Texture(s) to pad. Every channel, alpha included, is filled."),
            io.Mask.Input("mask", tooltip="Pixels to keep (above 0.5), such as a bake's UV coverage. One mask for all images or one per image, same H,W."),
            image_tooltip="Padded texture batch; pixels inside the mask are unchanged.",
            receipt_name="receipt",
            receipt_tooltip="lf.edge-padding.v1: covered and padded pixel counts per image.",
            list_tooltip="The same padded textures as an authoritative list.",
        )

    @classmethod
    def execute(cls, image, mask, **_) -> io.NodeOutput:
        images = texture_images(image, "image")
        masks = paired_masks(mask, len(images), "mask")
        results, rows, nodes = [], [], []
        for index, (item, item_mask) in enumerate(zip(images, masks)):
            padded, row = edge_pad(item, item_mask)
            results.append(padded)
            rows.append({"index": index, **row})
            if index < PREVIEW_LIMIT:
                title = (f"Image {index + 1} | kept {row['covered_pixels']} px ({row['covered_share']:.1%}) "
                         f"| padded {row['padded_pixels']} px")
                nodes.append(compare_entry(item, padded, index, title, debug=mask_preview(item_mask)))
        receipt = {"schema": SCHEMA, "method": EDGE_PADDING_METHOD, "mask_membership": f"value > {MASK_THRESHOLD}",
                   "image_count": len(images), "images": rows}
        return texture_output(cls, results, receipt, nodes)


NODE_CLASS_MAPPINGS = {"LF_EdgePadding": LF_EdgePadding}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_EdgePadding": "Edge padding"}
