"""Capture local video motion using a separately installed RGB MoCap runtime."""

import json
from pathlib import Path

import folder_paths

from comfy_api.latest import io

from . import CATEGORY, WHERE_PATHS_LIVE
from ...utils.constants import Input
from ...utils.helpers.comfy import allowed_path
from ...utils.helpers.motion.rgb_mocap import run_video_to_motion
from ...utils.node import lf_schema, show, tell, ui_widget

# The files the capture hands back, told to the page by their place under ComfyUI's output.
FILE_KEYS = ("motion_file", "bvh_file", "fbx_file")


class LF_VideoToMotion(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VideoToMotion", "Video to motion", CATEGORY,
            inputs=[
                io.String.Input("video_path", default="",
                                tooltip=f"Existing local video file with a visible full body: {WHERE_PATHS_LIVE}"),
                io.Combo.Input("engine", options=["ExMR"], default="ExMR",
                               tooltip="Uses the installed RGB MoCap ExMR runtime and registered models."),
                io.Boolean.Input("static_camera", default=True,
                                 tooltip="Use a fixed camera; disable for ExMR SimpleVO camera estimation."),
                io.Boolean.Input("smoothing", default=True, tooltip="Apply ExMR global motion smoothing."),
                io.Int.Input("gpu_index", default=0, min=0, max=31,
                             tooltip="Physical CUDA device visible to the isolated worker."),
                io.Boolean.Input("include_shape", optional=True, default=False,
                                 tooltip="Include inferred body shape in JSON and BVH/FBX. Off uses a neutral export skeleton and pose/root/hand motion only."),
                ui_widget(Input.LF_CODE, ""),
                io.Float.Input("stage_timeout_seconds", optional=True, default=0.0, min=0.0, max=86400.0, step=1.0,
                               tooltip="Time limit for each worker stage. 0 derives limits from clip duration; a positive value overrides every stage. Timeout stops the worker and its children, retains logs, and does not retry."),
                io.Boolean.Input("motion_correction", optional=True, default=True,
                                 tooltip="Run RGB MoCap's Motion Correction after the engine, with the app's defaults: one flat floor found automatically, and each foot held on it while it stands, so a foot on tiptoe keeps its toes on the floor. The JSON, BVH and FBX carry the corrected motion. Off returns the engine's motion as it came."),
                io.Boolean.Input("ground_feet", optional=True, default=True,
                                 tooltip="With Motion Correction: before the correction solves the legs, take the camera's drift along the floor out of the motion (read off the planted feet), keep the pelvis over the feet when the camera pushes in or pulls out, and set a standing foot that rests on its heel with its toes up flat on the floor. Off keeps the app's correction as it comes."),
                io.Combo.Input("push_in", options=["auto", "yes", "no"], optional=True, default="auto",
                               tooltip="Whether the camera pushes in or pulls out during the clip. auto reads it from the drift along the camera's view (over 15 cm); yes or no overrides the reading."),
                io.String.Input("planted_seconds", optional=True, default="",
                                tooltip="Seconds where both feet stay planted whatever the capture's foot confidence says, as spans such as 1.65-2.3, 4-5. Empty leaves the contacts to the capture."),
            ],
            outputs=[
                io.String.Output(display_name="motion_file",
                                 tooltip="Versioned lf.motion.v1 pose, root and hand motion JSON under ComfyUI output."),
                io.String.Output(display_name="bvh_file",
                                 tooltip="RGB MoCap BVH motion export under ComfyUI output."),
                io.String.Output(display_name="fbx_file",
                                 tooltip="RGB MoCap FBX motion export under ComfyUI output."),
                io.String.Output(display_name="project_dir",
                                 tooltip="RGB MoCap model project containing inference artifacts and stage diagnostics."),
            ],
            description="Capture ExMR body, root and finger motion from a local video using isolated RGB MoCap workers, then ground it with the app's Motion Correction (on by default). Requires RGB_MOCAP_PATH and installed registered models; never installs or downloads dependencies.",
        )

    @classmethod
    def execute(cls, video_path, engine="ExMR", static_camera=True, smoothing=True, gpu_index=0, include_shape=False,
                stage_timeout_seconds=0.0, motion_correction=True, ground_feet=True, push_in="auto",
                planted_seconds="", **_) -> io.NodeOutput:
        def progress(event):
            if event.get("type") == "progress":
                tell(cls, {"value": event.get("message", "Processing motion...")})

        video_path = str(allowed_path(video_path, what="video_path"))
        output = run_video_to_motion(video_path, folder_paths.get_output_directory(), engine=engine,
            static_camera=static_camera, smoothing=smoothing, gpu_index=gpu_index,
            include_shape=include_shape, progress=progress, stage_timeout_seconds=stage_timeout_seconds,
            motion_correction=motion_correction, ground_feet=ground_feet, push_in=push_in,
            planted_seconds=planted_seconds)
        root = Path(folder_paths.get_output_directory()).resolve()
        files = [Path(output[key]).resolve().relative_to(root).as_posix() for key in FILE_KEYS]
        payload = {"value": json.dumps(output, indent=2), "json": output, "file_names": files}
        return io.NodeOutput(*(output[key] for key in (*FILE_KEYS, "project_dir")), ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_VideoToMotion": LF_VideoToMotion}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_VideoToMotion": "Video to motion"}
