"""Atomic MiniMax H3 prompt authoring with a local multimodal LLM."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, TypeVar
from urllib.parse import urlsplit

from comfy_api.latest import io

from . import CATEGORY
from ._lm_studio import LM_STUDIO_CHAT_URL
from ...utils.constants import Input
from ...utils.helpers.api import (
    request_local_chat_completion,
    resolve_loaded_lm_studio_llm,
)
from ...utils.helpers.logic import normalize_input_image
from ...utils.helpers.llm.h3_prompt import (
    H3_PROMPT_MODES,
    build_authoring_system,
    build_authoring_user,
)
from ...utils.node import JSON, advanced, lf_schema, show, tell, ui_widget


_T = TypeVar("_T")
# Reasoning and final prose share the provider's output budget.
_MAX_TOKENS = 32768
_TIMEOUT_SECONDS = 600
_MAX_INTENT_CHARACTERS = 24_000
_LM_STUDIO_NATIVE_CHAT_PATH = "/api/v1/chat"
_MODES = ["auto", *H3_PROMPT_MODES]
_REASONING_PROFILES = ["vision", "off", "auto", "on"]
_FIXED_REFERENCE_COUNTS = {
    "t2va": 0,
    "i2va": 1,
    "fl2va": 2,
    "l2va": 1,
}
_PROGRESS_MESSAGES = {
    "model": "Resolving the loaded local model...",
    "writer": "Writing the scene from your idea and references...",
    "review": "Reviewing the prompt against your idea and references...",
}


def _scalar(value: Any, name: str) -> Any:
    """Normalize one list-wrapped control without hiding cardinality errors."""

    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise ValueError(f"{name} must contain exactly one value")
        return value[0]
    return value


def _uses_lm_studio_native_chat(url: str) -> bool:
    return urlsplit(url).path.rstrip("/").endswith(
        _LM_STUDIO_NATIVE_CHAT_PATH
    )


def _run_stage(stage: str, operation: Callable[[], _T]) -> _T:
    try:
        return operation()
    except (TypeError, ValueError) as error:
        raise ValueError(f"{stage} stage failed: {error}") from error


def _publish_progress(node: type[io.ComfyNode], stage: str) -> None:
    tell(node, {"status": "running", "stage": stage, "value": _PROGRESS_MESSAGES[stage]})


def _validated_inputs(kwargs: dict[str, Any]) -> tuple[
    str,
    str,
    float,
    str,
    str,
    float,
    str,
    list[Any],
    bool,
]:
    intent = _scalar(kwargs.get("intent", ""), "intent")
    mode = _scalar(kwargs.get("mode", "auto"), "mode")
    duration_seconds = _scalar(
        kwargs.get("duration_seconds", 6.0),
        "duration_seconds",
    )
    url = _scalar(kwargs.get("url", ""), "url")
    model = _scalar(kwargs.get("model", ""), "model")
    temperature = _scalar(
        kwargs.get("temperature", 0.2),
        "temperature",
    )
    reasoning = _scalar(kwargs.get("reasoning", "vision"), "reasoning")
    review = _scalar(kwargs.get("review", True), "review")
    images = normalize_input_image(kwargs.get("image"))
    for index in range(2, 10):
        images.extend(normalize_input_image(kwargs.get(f"image_{index}")))

    if not isinstance(review, bool):
        raise TypeError("review must be a boolean")

    if not isinstance(intent, str):
        raise TypeError("intent must be a string")
    intent = intent.strip()
    if not intent:
        raise ValueError("intent must not be blank")
    if len(intent) > _MAX_INTENT_CHARACTERS:
        raise ValueError(
            f"intent cannot exceed {_MAX_INTENT_CHARACTERS} characters"
        )

    if not isinstance(mode, str):
        raise TypeError("mode must be a string")
    mode = mode.strip().lower()
    if mode not in _MODES:
        raise ValueError("mode must be one of: " + ", ".join(_MODES))
    if mode == "auto":
        mode = "ref2va" if images else "t2va"

    if isinstance(duration_seconds, bool) or not isinstance(
        duration_seconds,
        (int, float),
    ):
        raise TypeError("duration_seconds must be a finite number")
    duration_seconds = float(duration_seconds)
    if (
        not math.isfinite(duration_seconds)
        or duration_seconds <= 0
        or duration_seconds >= 6000
    ):
        raise ValueError(
            "duration_seconds must be greater than 0 and less than 6000"
        )

    if not isinstance(url, str):
        raise TypeError("url must be a string")
    url = url.strip()
    if not url:
        raise ValueError("url must not be blank")
    if not isinstance(model, str):
        raise TypeError("model must be a string")
    model = model.strip()

    if isinstance(temperature, bool):
        raise TypeError("temperature must be a finite number between 0 and 1")
    try:
        temperature = float(temperature)
    except (TypeError, ValueError, OverflowError) as error:
        raise TypeError(
            "temperature must be a finite number between 0 and 1"
        ) from error
    if not math.isfinite(temperature) or not 0 <= temperature <= 1:
        raise ValueError("temperature must be a finite number between 0 and 1")

    if not isinstance(reasoning, str):
        raise TypeError("reasoning must be a string")
    reasoning = reasoning.strip().lower()
    if reasoning not in _REASONING_PROFILES:
        raise ValueError(
            "reasoning must be one of: " + ", ".join(_REASONING_PROFILES)
        )

    reference_image_count = len(images)
    if mode == "ref2va":
        if not 1 <= reference_image_count <= 9:
            raise ValueError(
                "ref2va requires between 1 and 9 reference images"
            )
    else:
        expected = _FIXED_REFERENCE_COUNTS[mode]
        if reference_image_count != expected:
            raise ValueError(
                f"{mode} requires exactly {expected} reference image"
                + ("" if expected == 1 else "s")
            )

    return (
        intent,
        mode,
        duration_seconds,
        url,
        model,
        temperature,
        reasoning,
        images,
        review,
    )


def _reasoning_modes(profile: str) -> tuple[str, str]:
    if profile == "vision":
        return "on", "off"
    return profile, profile


# region LF_H3PromptMaker
class LF_H3PromptMaker(io.ComfyNode):
    """Turn a short idea and ordered references into a reviewed H3 prompt."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_H3PromptMaker", "MiniMax H3 prompt maker", CATEGORY,
            is_input_list=True,
            inputs=[
                io.String.Input(
                    "intent", default="", multiline=True,
                    tooltip=(
                        "A short idea is enough, e.g. walking from behind in a "
                        "medieval town. Add reference roles or constraints only "
                        "when you want to override the automatic choices."
                    ),
                ),
                advanced(io.Combo.Input(
                    "mode", options=_MODES, default="auto",
                    tooltip=(
                        "Auto uses text generation without images and reusable "
                        "references with images. Choose i2va/fl2va/l2va only "
                        "for fixed first/last frames."
                    ),
                )),
                io.Float.Input(
                    "duration_seconds", default=6.0, min=0.001, max=5_999.999, step=0.001,
                    tooltip="Exact target video duration in seconds.",
                ),
                advanced(io.String.Input(
                    "url", default=LM_STUDIO_CHAT_URL,
                    tooltip=(
                        "LM Studio native /api/v1/chat endpoint. This route "
                        "supports blank-model discovery, vision, and the "
                        "pipeline reasoning profiles."
                    ),
                )),
                io.Image.Input(
                    "image", optional=True,
                    tooltip=(
                        "Picture 1 (or an ordered image list). Connect more "
                        "references below; different sizes are preserved."
                    ),
                ),
                advanced(io.String.Input(
                    "model", optional=True, default="",
                    tooltip=(
                        "Optional model identifier. A blank native LM Studio "
                        "request uses its sole loaded LLM instance."
                    ),
                )),
                advanced(io.Float.Input(
                    "temperature", optional=True, default=0.2, min=0.0, max=1.0, step=0.1,
                    tooltip="Response randomness shared by every stage.",
                )),
                advanced(io.Combo.Input(
                    "reasoning", optional=True, options=_REASONING_PROFILES, default="vision",
                    tooltip=(
                        "Vision reasons while inspecting or reviewing pixels; other "
                        "profiles apply to every stage."
                    ),
                )),
                ui_widget(Input.LF_CODE, ""),
                io.Boolean.Input(
                    "review", optional=True, default=True,
                    tooltip=(
                        "Review the completed prompt against your idea and "
                        "images. Off returns the writer's prose directly."
                    ),
                ),
                *(
                    io.Image.Input(f"image_{index}", optional=True,
                                   tooltip="Next ordered Picture reference; no shared size required.")
                    for index in range(2, 10)
                ),
                advanced(io.String.Input(
                    "instructions", optional=True, default="", multiline=True,
                    tooltip="Optional authoring direction alongside the H3 writing guidance.",
                )),
            ],
            outputs=[
                io.String.Output(
                    display_name="prompt",
                    tooltip="Prompt prose returned by the writer or optional reviewer, without schema compilation.",
                ),
                JSON.Output(
                    display_name="validation_report",
                    tooltip="Authoring status on the legacy report socket; no format validation is performed.",
                ),
                JSON.Output(
                    display_name="visual_inventory",
                    tooltip="Ordered reference receipt; images are read directly without an intermediate facts ledger.",
                ),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs: Any):
        """Do not cache results whose model identity is discovered at runtime."""

        model = kwargs.get("model", "")
        if isinstance(model, (list, tuple)):
            if len(model) == 1:
                model = model[0]
            elif not model:
                model = ""
            else:
                return float("NaN")
        if model is None or (isinstance(model, str) and not model.strip()):
            return float("NaN")
        return None

    @classmethod
    def execute(cls, **kwargs: Any) -> io.NodeOutput:
        (
            intent, mode, duration_seconds, url, model, temperature,
            reasoning, images, review,
        ) = _run_stage("Input validation", lambda: _validated_inputs(kwargs))
        instructions = _scalar(kwargs.get("instructions", ""), "instructions")
        if not isinstance(instructions, str):
            raise TypeError("instructions must be a string")
        reference_image_count = len(images)
        vision_reasoning, text_reasoning = _reasoning_modes(reasoning)
        stage_reasoning = vision_reasoning if images else text_reasoning

        if not model and _uses_lm_studio_native_chat(url):
            _publish_progress(cls, "model")
            model = _run_stage(
                "Model resolution",
                lambda: resolve_loaded_lm_studio_llm(url, _TIMEOUT_SECONDS),
            )

        calls: list[str] = []

        def request(stage: str, prompt: str, *, reviewing: bool = False) -> str:
            _publish_progress(cls, stage)
            system = build_authoring_system(
                mode, duration_seconds, reference_image_count,
                review=reviewing, instructions=instructions,
            )
            text, _response = _run_stage(
                stage.capitalize(),
                lambda: request_local_chat_completion(
                    prompt=prompt, url=url, system_message=system, images=images,
                    model=model, temperature=temperature,
                    max_tokens=_MAX_TOKENS,
                    reasoning=stage_reasoning,
                    timeout=_TIMEOUT_SECONDS,
                ),
            )
            calls.append(stage)
            return text

        prompt = request("writer", build_authoring_user(
            intent, mode, duration_seconds, reference_image_count,
        ))
        if review:
            prompt = request(
                "review",
                build_authoring_user(
                    intent, mode, duration_seconds, reference_image_count, draft=prompt,
                ),
                reviewing=True,
            )

        # Preserve saved output connections, without claiming prose was validated.
        validation_report = {
            "valid": None,
            "validation": "not_performed",
            "mode": mode,
            "referenceImageCount": reference_image_count,
            "review": {
                "enabled": review,
                "status": "completed" if review else "skipped",
            },
            "authoring": {"method": "prose", "stages": calls},
        }
        # Keep the published socket and pictures/facts containers. An empty ledger
        # is explicit: no claims were extracted by a separate inventory model.
        visual_inventory = {
            "pictures": [
                {"picture": index, "facts": []}
                for index in range(1, reference_image_count + 1)
            ],
            "method": "direct_vision",
            "inventoryPerformed": False,
        }
        final_payload = {
            "status": "complete", "stage": "complete", "value": prompt,
            "validation_report": validation_report,
            "visual_inventory": visual_inventory,
        }
        return io.NodeOutput(prompt, validation_report, visual_inventory, ui=show(cls, final_payload))


# endregion


# region Mappings
NODE_CLASS_MAPPINGS = {"LF_H3PromptMaker": LF_H3PromptMaker}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_H3PromptMaker": "MiniMax H3 prompt maker",
}
# endregion
