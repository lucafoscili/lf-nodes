"""Facial zones (forehead, under-eyes, cheeks, folds, chin) at the source size, for shading reads."""
from comfy_api.latest import io

from . import CATEGORY
from ._faces import detector_inputs
from ...utils.constants import Input
from ...utils.helpers.detection.build_overlay import outline_region_masks, region_mask_preview
from ...utils.helpers.face.face_align import SELECT_POLICIES
from ...utils.helpers.face.face_zones import face_zones
from ...utils.helpers.face.insightface_onnx import available_packs
from ...utils.helpers.logic import normalize_output_image
from ...utils.helpers.ui import create_cached_compare_node
from ...utils.image_regions import single_image
from ...utils.node import JSON, lf_schema, show, ui_widget


class LF_FaceZones(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_FaceZones", "Face Zones", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Exactly one image; one face in it is zoned."),
                io.Combo.Input("model_pack", options=available_packs(),
                               tooltip="InsightFace pack folder under models/insightface (detector and 1k3d68 landmarks)."),
                io.Combo.Input("select", options=list(SELECT_POLICIES), default="largest",
                               tooltip="Which face when several are found: largest, nearest the centre or most confident."),
                *detector_inputs(1280),
                ui_widget(Input.LF_COMPARE),
            ],
            outputs=[
                io.Mask.Output(display_name="masks",
                               tooltip="Disjoint zone masks at the source size: under_eyes, cheeks, folds, forehead, chin."),
                JSON.Output(display_name="metadata",
                            tooltip="lf.text-region-masks.v1 document with a face_zones block (box, score, landmarks)."),
                io.Image.Output(display_name="overlay", tooltip="The image with the zones outlined."),
            ],
        )

    @classmethod
    def execute(cls, image=None, model_pack=None, select="largest", det_size=1280, score_threshold=0.5,
                **_) -> io.NodeOutput:
        source = single_image(image, "image")
        masks, document = face_zones(source, model_pack, select=select, det_size=int(det_size),
                                     score_threshold=float(score_threshold))
        overlay = outline_region_masks(source, masks)
        nodes = [create_cached_compare_node(source, overlay, index=0,
                                            title=f"{document['face_zones']['faces_found']} face(s) found | "
                                                  f"score {document['face_zones']['score']:.3f}")]
        for index, record in enumerate(document["mask_sets"][0]["regions"]):
            nodes.append(create_cached_compare_node(region_mask_preview(source, masks[index]), source,
                                                    index=index + 1, title=f"{record['id']} | {record['area']} px"))
        return io.NodeOutput(masks, document, normalize_output_image([overlay])[0][0],
                             ui=show(cls, {"dataset": {"nodes": nodes}, "metadata": document}))


NODE_CLASS_MAPPINGS = {"LF_FaceZones": LF_FaceZones}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_FaceZones": "Face Zones"}
