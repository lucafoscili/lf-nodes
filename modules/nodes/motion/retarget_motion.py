"""Retarget LF motion onto an explicitly mapped rigged GLB."""

import json
from pathlib import Path

import folder_paths

from comfy_api.latest import io

from . import BODIES, CATEGORY, WHERE_PATHS_LIVE
from ...utils.constants import Input, USER_FOLDER
from ...utils.helpers.comfy import allowed_path, resolve_filepath
from ...utils.helpers.motion.render import DEFAULT_BETAS, resolve_body_model
from ...utils.helpers.motion.retarget_smplx import retarget_motion
from ...utils.node import JSON, lf_schema, show, ui_widget


def _policy_names(value, name):
    try:
        names = json.loads(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a JSON array of target bone names.") from error
    if not isinstance(names, list) or any(not isinstance(item, str) or not item.strip() for item in names):
        raise ValueError(f"{name} must be a JSON array of target bone names.")
    return tuple(names)


class LF_RetargetMotion(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RetargetMotion", "Retarget motion", CATEGORY,
            inputs=[
                io.String.Input("motion_file", default="",
                                tooltip=f"Path to an lf.motion.v1 JSON file: {WHERE_PATHS_LIVE}"),
                io.Combo.Input("body", options=BODIES, default="female"),
                io.String.Input("betas", default=DEFAULT_BETAS,
                                tooltip="1 to 10 source SMPL-X shape coefficients; remaining coefficients are zero."),
                io.String.Input("glb_path", default="",
                                tooltip=f"Path to a rigged GLB with embedded skin and mesh data: {WHERE_PATHS_LIVE}"),
                io.String.Input("bone_map_path", default="",
                                tooltip=f"Path to the explicit SMPL-X to target bone map JSON: {WHERE_PATHS_LIVE}"),
                io.String.Input("keep_rest_facing", optional=True, default="[]",
                                tooltip="JSON array of target bone names whose rest facing is preserved."),
                io.String.Input("flatten_slope", optional=True, default="[]",
                                tooltip="JSON array of target bone names whose rest slope is flattened."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="glb_file", tooltip="Saved animated GLB path under ComfyUI output."),
                JSON.Output(display_name="report",
                            tooltip="Retarget coverage and validation report, including output-relative GLB and report filenames."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, motion_file, body="female", betas=DEFAULT_BETAS, glb_path="", bone_map_path="",
                keep_rest_facing="[]", flatten_slope="[]", **_) -> io.NodeOutput:
        facing = _policy_names(keep_rest_facing, "keep_rest_facing")
        slope = _policy_names(flatten_slope, "flatten_slope")
        motion_file = str(allowed_path(motion_file, what="motion_file"))
        if not isinstance(glb_path, (bytes, bytearray, memoryview)):  # a GLB's bytes are no path
            glb_path = str(allowed_path(glb_path, what="glb_path"))
        bone_map_path = str(allowed_path(bone_map_path, what="bone_map_path"))
        model_path = resolve_body_model(body)
        blob, report = retarget_motion(
            motion_file, model_path, body, betas, glb_path, bone_map_path,
            keep_rest_facing=facing, flatten_slope=slope,
        )
        output_root = Path(folder_paths.get_output_directory()).resolve()
        output_file, _count, _name = resolve_filepath(
            filename_prefix=f"{USER_FOLDER}/Motion/retarget", base_output_path=str(output_root),
            extension="glb", add_counter=True,
        )
        output = Path(output_file).resolve()
        report_file = output.with_suffix(".json")
        relative = output.relative_to(output_root).as_posix()
        relative_report = report_file.relative_to(output_root).as_posix()
        summary = {**report, "glb_file": relative, "report_file": relative_report}
        encoded_report = json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2)
        # Publish the event only after both durable artifacts are complete.
        output.write_bytes(blob)
        report_file.write_text(encoded_report + "\n", encoding="utf-8", newline="\n")
        payload = {"value": encoded_report, "json": summary, "file_names": [relative, relative_report]}
        return io.NodeOutput(str(output), summary, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_RetargetMotion": LF_RetargetMotion}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_RetargetMotion": "Retarget motion"}
