"""Render a portable LF motion file using a locally registered SMPL-X body."""

import json
from pathlib import Path

import folder_paths
import torch

from comfy_api.latest import io

from . import BODIES, CATEGORY, WHERE_PATHS_LIVE
from ...utils.constants import Input, USER_FOLDER
from ...utils.helpers.comfy import allowed_path, resolve_filepath
from ...utils.helpers.motion.render import DEFAULT_BETAS, DEFAULT_IMAGE_FRAME_LIMIT, render_motion, resolve_body_model
from ...utils.node import lf_schema, show, ui_widget


class LF_MotionToVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_MotionToVideo", "Motion to video", CATEGORY,
            inputs=[
                io.String.Input("motion_file", default="",
                                tooltip=f"Path to an lf.motion.v1 JSON file: {WHERE_PATHS_LIVE}"),
                io.Combo.Input("body", options=BODIES, default="female"),
                io.String.Input("betas", default=DEFAULT_BETAS,
                                tooltip="1 to 10 SMPL-X shape coefficients; remaining coefficients are zero."),
                io.Int.Input("width", default=320, min=64, max=2048, step=2, tooltip="Width of each view."),
                io.Int.Input("height", default=560, min=64, max=2048, step=2, tooltip="Height of the preview."),
                io.String.Input("source_video", optional=True, default="",
                                tooltip=f"Optional source video path for a synchronized comparison: {WHERE_PATHS_LIVE}"),
                ui_widget(Input.LF_CODE, ""),
                io.Int.Input("image_frame_limit", optional=True, default=DEFAULT_IMAGE_FRAME_LIMIT, min=0,
                             tooltip="Maximum evenly spaced IMAGE frames, including first and last when at least two are selected. 0 requests all. Combined uint8/float32 selection is limited to 256 MiB; MP4 always retains every frame."),
                io.String.Input("body_glb", optional=True, default="",
                                tooltip=f"Optional GLB from LF_RetargetMotion, replacing the sample body: {WHERE_PATHS_LIVE} A failed override raises."),
                # A socket, not a widget: a widget added here would take an older workflow's saved ui_widget value.
                io.Boolean.Input("ground", optional=True, default=False, force_input=True,
                                 tooltip="Draw the level floor as a disc under the body's feet, and keep the turned view level with it when the camera looks down or up. Off when unconnected: no floor, and the turned view goes around the camera's own vertical."),
            ],
            outputs=[
                io.String.Output(display_name="video_file", tooltip="Saved MP4 path."),
                io.Image.Output(display_name="frames",
                                tooltip="Selected preview frames as one RGB IMAGE batch with shared geometry; MP4 retains every frame."),
                io.Image.Output(display_name="frame_list",
                                tooltip="Selected individual preview frames [1,H,W,3] in playback order, sharing batch storage.",
                                is_output_list=True),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, motion_file, body="female", betas=DEFAULT_BETAS, width=320, height=560, source_video="",
                image_frame_limit=DEFAULT_IMAGE_FRAME_LIMIT, body_glb="", ground=False, **_) -> io.NodeOutput:
        motion_file = str(allowed_path(motion_file, what="motion_file"))
        if isinstance(source_video, str) and source_video.strip():
            source_video = str(allowed_path(source_video, what="source_video"))
        if isinstance(body_glb, str) and body_glb.strip():
            body_glb = str(allowed_path(body_glb, what="body_glb"))
        model_path = resolve_body_model(body)
        output_root = Path(folder_paths.get_output_directory()).resolve()
        output_file, _count, _name = resolve_filepath(
            filename_prefix=f"{USER_FOLDER}/Motion/preview", base_output_path=str(output_root),
            extension="mp4", add_counter=True,
        )
        frames, timing = render_motion(
            motion_file, model_path, body, betas, width, height, output_file, source_video, image_frame_limit, body_glb, ground,
        )
        batch = torch.from_numpy(frames).to(dtype=torch.float32).div_(255)
        frame_list = [batch[index:index + 1] for index in range(len(batch))]
        relative = Path(output_file).resolve().relative_to(output_root).as_posix()
        summary = {"video_file": relative, **timing, "body": body, "betas": betas}
        if body_glb:
            summary["body_glb"] = str(body_glb)
        payload = {"value": json.dumps(summary), "json": summary, "file_names": [relative]}
        return io.NodeOutput(str(output_file), batch, frame_list, ui=show(cls, payload))


NODE_CLASS_MAPPINGS = {"LF_MotionToVideo": LF_MotionToVideo}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_MotionToVideo": "Motion to video"}
