"""Landmark-aligned face crops with region masks; InsightFace ONNX packs from ComfyUI's models."""
from comfy_api.latest import io

from . import CATEGORY
from ._faces import detector_inputs
from ...utils.constants import Input
from ...utils.helpers.detection.build_overlay import outline_region_masks
from ...utils.helpers.face.face_align import SELECT_POLICIES, align_faces, mask_items
from ...utils.helpers.face.insightface_onnx import available_packs
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_output_image
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_FaceAlign(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_FaceAlign", "Face Align", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="One or more images; one face is aligned from each."),
                io.Combo.Input("model_pack", options=available_packs(),
                               tooltip="InsightFace pack folder under models/insightface (detector, 1k3d68 landmarks, ArcFace)."),
                io.Combo.Input("select", options=list(SELECT_POLICIES), default="center",
                               tooltip="Which face when several are found: nearest the centre, largest or most confident."),
                io.Int.Input("crop_size", default=512, min=64, max=4096, step=16,
                             tooltip="Side of the square aligned crop."),
                io.Float.Input("face_scale", default=0.5, min=0.1, max=1.0, step=0.01,
                               tooltip="ArcFace's 112 template as a share of the crop; lower keeps more hair."),
                *detector_inputs(640),
                io.Mask.Input("extra_masks", optional=True,
                              tooltip="Workflow masks at source size, region-major (all images for region 0, then 1...), warped with the face."),
                io.String.Input("extra_ids", optional=True, default="hair",
                                tooltip="Comma-separated IDs, one per extra mask region."),
                io.Float.Input("extra_priority", optional=True, default=35, min=-1000, max=1000, step=1,
                               tooltip="Overlap priority of extra regions: skin 0, brows 30, eyes and lips 40."),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Aligned square crops, one per input image."),
                io.Mask.Output(display_name="masks",
                               tooltip="Disjoint region masks on the crops, image-major then region-table order."),
                JSON.Output(display_name="metadata",
                            tooltip="lf.text-region-masks.v1 document with a face_alignment block (boxes, points, transforms)."),
                io.Image.Output(display_name="image_list", tooltip="Aligned crops as an ordered list.",
                                is_output_list=True),
                io.Mask.Output(display_name="mask_list", tooltip="Region masks as ordered [1,H,W] items.",
                               is_output_list=True),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image=None, model_pack=None, select="center", crop_size=512, face_scale=0.5, det_size=640,
                score_threshold=0.5, extra_masks=None, extra_ids="hair", extra_priority=35, **_) -> io.NodeOutput:
        images = normalize_input_image(image)
        if not images:
            raise ValueError("Face Align requires at least one image.")
        extras = mask_items(extra_masks)
        crops, masks, metadata, mask_list = align_faces(
            images, normalize_list_to_value(model_pack),
            crop_size=int(normalize_list_to_value(crop_size)), face_scale=float(normalize_list_to_value(face_scale)),
            select=normalize_list_to_value(select), det_size=int(normalize_list_to_value(det_size)),
            score_threshold=float(normalize_list_to_value(score_threshold)), extra_masks=extras,
            extra_ids=normalize_list_to_value(extra_ids) or "", extra_priority=float(normalize_list_to_value(extra_priority)))
        regions = len(metadata["regions"])
        nodes = []
        for index, crop in enumerate(crops):
            face = metadata["face_alignment"]["faces"][index]
            outlined = outline_region_masks(crop, masks[index * regions:(index + 1) * regions])
            nodes.append(create_cached_compare_node(
                crop, outlined, index=index,
                title=f"image {index} | score {face['score']:.3f} | {face['faces_found']} face(s) found"))
        batches, image_list = normalize_output_image(crops)
        return io.NodeOutput(batches[0], masks, metadata, image_list, mask_list,
                             ui=show(cls, {"dataset": {"nodes": nodes}, "metadata": metadata}))


NODE_CLASS_MAPPINGS = {"LF_FaceAlign": LF_FaceAlign}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_FaceAlign": "Face Align"}
