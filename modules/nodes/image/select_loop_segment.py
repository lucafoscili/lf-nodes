from __future__ import annotations

import math
from typing import Any

import torch
from torch.nn import functional

from comfy_api.latest import io

from . import CATEGORY
from ._frames import show_frames
from .periodic_image_batch_sampler import periodic_sample_indices
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import JSON, lf_schema, ui_widget


LOOP_SEGMENT_RECEIPT_SCHEMA = "lf.select_loop_segment.receipt.v1"
_TOP_CANDIDATES = 5
_DEFAULT_ANALYSIS_MAX_EDGE = 96


def _positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive finite number.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive finite number.") from error
    if not math.isfinite(parsed) or parsed <= 0:
        raise ValueError(f"{name} must be a positive finite number.")
    return parsed


def _integer(value: Any, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer of at least {minimum}.")
    if value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}.")
    return value


def analysis_frames(image: torch.Tensor, max_edge: int) -> torch.Tensor:
    """Grey, area-downsampled copies scaled to 0..255 for cheap motion scoring."""

    if not isinstance(image, torch.Tensor) or image.ndim != 4:
        raise ValueError("image must be a batch shaped [frames, height, width, channels].")
    frames = image[..., :3].float().mean(dim=3)
    _count, height, width = frames.shape
    scale = min(1.0, float(max_edge) / float(max(height, width)))
    if scale < 1.0:
        size = (max(1, round(height * scale)), max(1, round(width * scale)))
        frames = functional.interpolate(frames.unsqueeze(1), size=size, mode="area").squeeze(1)
    return frames * 255.0


def score_loop_candidates(
    gray: torch.Tensor,
    *,
    min_period: int,
    max_period: int,
    motion_floor: float,
) -> dict[str, Any]:
    """Score every (start, period) by seam / in-segment motion.

    The frame that would follow the last looped frame must look like the first
    (small seam), and the segment must actually move (mean inter-frame step at
    least ``motion_floor`` times the whole shot's median), so a frozen stretch
    can never win on a trivially small seam.
    """

    count = int(gray.shape[0])
    if count < 3:
        raise ValueError("At least three frames are needed to find a loop.")
    step = (gray[1:] - gray[:-1]).abs().mean(dim=(1, 2))
    median_step = float(step.median())
    cumulative = torch.cat([torch.zeros(1, dtype=step.dtype), step.cumsum(0)])
    effective_max = min(max_period, count - 1)
    candidates: list[dict[str, float | int]] = []
    for period in range(min_period, effective_max + 1):
        starts = count - period
        seam = (gray[:starts] - gray[period : period + starts]).abs().mean(dim=(1, 2))
        motion = (cumulative[period : period + starts] - cumulative[:starts]) / float(period)
        keep = motion >= motion_floor * median_step
        if median_step <= 0.0 and motion_floor > 0.0:
            keep = torch.zeros_like(keep)
        for start in torch.nonzero(keep, as_tuple=False).flatten().tolist():
            seam_value = float(seam[start])
            motion_value = float(motion[start])
            candidates.append(
                {
                    "start": int(start),
                    "period": int(period),
                    "seam": seam_value,
                    "motion": motion_value,
                    "ratio": seam_value / max(motion_value, 1e-6),
                }
            )
    # Ties (an exactly periodic shot scores every multiple the same) keep the shortest cycle.
    candidates.sort(key=lambda item: (item["ratio"], item["period"], item["start"]))
    return {
        "median_step": median_step,
        "effective_max_period": effective_max,
        "candidates": candidates,
    }


def select_loop_segment(
    image: torch.Tensor,
    *,
    source_fps: float,
    target_count: int,
    min_period_frames: int,
    max_period_frames: int,
    motion_floor: float = 0.6,
    analysis_max_edge: int = _DEFAULT_ANALYSIS_MAX_EDGE,
) -> tuple[torch.Tensor, dict[str, Any]]:
    source_fps = _positive_float(source_fps, "source_fps")
    target_count = _integer(target_count, "target_count", minimum=0)
    min_period_frames = _integer(min_period_frames, "min_period_frames", minimum=2)
    max_period_frames = _integer(max_period_frames, "max_period_frames", minimum=min_period_frames)
    analysis_max_edge = _integer(analysis_max_edge, "analysis_max_edge", minimum=8)
    if isinstance(motion_floor, bool) or not isinstance(motion_floor, (int, float)):
        raise ValueError("motion_floor must be a number between 0 and 4.")
    motion_floor = float(motion_floor)
    if not math.isfinite(motion_floor) or motion_floor < 0.0 or motion_floor > 4.0:
        raise ValueError("motion_floor must be a number between 0 and 4.")

    gray = analysis_frames(image, analysis_max_edge)
    scored = score_loop_candidates(
        gray,
        min_period=min_period_frames,
        max_period=max_period_frames,
        motion_floor=motion_floor,
    )
    usable = [item for item in scored["candidates"] if item["period"] >= target_count]
    if not usable:
        raise ValueError(
            "No loop segment satisfies the constraints: need a period between "
            f"{min_period_frames} and {scored['effective_max_period']} frames, at least "
            f"{target_count} frames long, moving at least {motion_floor:.2f} x the median "
            "inter-frame step. Lower motion_floor, widen the period range, or shorten the target."
        )
    best = usable[0]
    start = int(best["start"])
    period = int(best["period"])
    # a target of 0 keeps every source frame of the cycle, played at the source's own rate
    every_frame = target_count == 0
    offsets = (
        list(range(period))
        if every_frame
        else periodic_sample_indices(period + 1, target_count, "exclude_final_endpoint")
    )
    indices = [start + offset for offset in offsets]
    sampled = image[indices].contiguous()
    cycle_seconds = float(period) / source_fps
    receipt = {
        "schema": LOOP_SEGMENT_RECEIPT_SCHEMA,
        "sourceFrameCount": int(image.shape[0]),
        "sourceFps": source_fps,
        "analysisMaxEdge": analysis_max_edge,
        "medianStep": scored["median_step"],
        "motionFloor": motion_floor,
        "minPeriodFrames": min_period_frames,
        "maxPeriodFrames": scored["effective_max_period"],
        "candidateCount": len(usable),
        "selected": {
            "start": start,
            "periodFrames": period,
            "seam": float(best["seam"]),
            "motion": float(best["motion"]),
            "ratio": float(best["ratio"]),
            "cycleSeconds": cycle_seconds,
        },
        "topCandidates": [
            {
                "start": int(item["start"]),
                "periodFrames": int(item["period"]),
                "seam": float(item["seam"]),
                "motion": float(item["motion"]),
                "ratio": float(item["ratio"]),
            }
            for item in usable[:_TOP_CANDIDATES]
        ],
        "targetCount": len(indices),
        "everyFrame": every_frame,
        "intendedFps": float(len(indices)) / cycle_seconds,
        "sampledSourceIndices": indices,
    }
    return sampled, receipt


class LF_SelectLoopSegment(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SelectLoopSegment", "Select loop segment", CATEGORY,
            inputs=[
                io.Image.Input(
                    "image",
                    tooltip=(
                        "Ordered frames of one shot (for example a decoded video). The "
                        "best self-closing segment is chosen and resampled to target_count "
                        "frames, excluding the final endpoint so the loop closes."
                    ),
                ),
                io.Float.Input("source_fps", default=24.0, min=0.01, max=1000.0, step=0.01,
                               tooltip="Frame rate of the source frames; derives cycle seconds."),
                io.Int.Input(
                    "target_count", default=24, min=0, max=4096, step=1,
                    tooltip=(
                        "Frames in the output loop. Periods shorter than this are ignored. "
                        "0 keeps every source frame of the chosen cycle, at the source's own rate."
                    ),
                ),
                io.Int.Input("min_period_frames", default=12, min=2, max=4096, step=1,
                             tooltip="Shortest cycle to consider, in source frames."),
                io.Int.Input("max_period_frames", default=96, min=2, max=4096, step=1,
                             tooltip="Longest cycle to consider, in source frames (clamped to the shot)."),
                io.Float.Input(
                    "motion_floor", default=0.6, min=0.0, max=4.0, step=0.05,
                    tooltip=(
                        "Minimum mean inter-frame motion inside a candidate, as a "
                        "multiple of the shot's median step. Keeps frozen stretches from winning."
                    ),
                ),
                io.Int.Input("analysis_max_edge", optional=True, default=_DEFAULT_ANALYSIS_MAX_EDGE, min=8, max=1024,
                             step=1, tooltip="Longest edge of the grey analysis copies."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.Image.Output(display_name="image",
                                tooltip="Sampled loop frames as one batch, in playback order; pixels are unchanged."),
                JSON.Output(display_name="receipt",
                            tooltip="Loop-selection receipt: chosen start/period, seam and motion scores, "
                                    "sampled indices."),
                io.Image.Output(display_name="image_list", tooltip="The same sampled frames as an authoritative list.",
                                is_output_list=True),
            ],
            description=(
                "Pick the best self-closing loop out of a shot by seam versus motion, then "
                "resample it to a fixed frame count for a sprite atlas, or keep every frame of it."
            ),
        )

    @classmethod
    def execute(cls, image, source_fps, target_count, min_period_frames, max_period_frames, motion_floor,
                analysis_max_edge=_DEFAULT_ANALYSIS_MAX_EDGE, **_) -> io.NodeOutput:
        sampled, receipt = select_loop_segment(
            image,
            source_fps=normalize_list_to_value(source_fps),
            target_count=normalize_list_to_value(target_count),
            min_period_frames=normalize_list_to_value(min_period_frames),
            max_period_frames=normalize_list_to_value(max_period_frames),
            motion_floor=normalize_list_to_value(motion_floor),
            analysis_max_edge=normalize_list_to_value(analysis_max_edge),
        )
        return show_frames(cls, sampled, receipt, label="Loop frame",
                           indices_key="displayedOutputFrameIndices", total_key="totalOutputFrameCount")


NODE_CLASS_MAPPINGS = {
    "LF_SelectLoopSegment": LF_SelectLoopSegment,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SelectLoopSegment": "Select loop segment",
}
