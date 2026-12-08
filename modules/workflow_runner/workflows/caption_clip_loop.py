"""Caption a clip and loop it: one folder of a clip's frames in, a slow animated loop of them, a sentence saying what
happens over the clip and a name of a few words out.

The frames play as one looping cell of LF Animated Grid (an animated WebP, or a GIF), at a slow pace by default so a
few frames sampled over a whole clip read as a flipbook. The same frames, laid row by row on one sheet by LF Image
Grid, are read by a vision model through LM Studio's native chat endpoint (WORKFLOW_RUNNER_LMS_ENDPOINT) and said in
a sentence or two; a second call, which never reasons, names the clip from that sentence. A named model is loaded
once and let go after the name unless the caller keeps it for its next clip; with none named, the model LM Studio
holds loaded says it.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict

from ...utils.constants import IMAGE_FILE_EXTENSIONS
from ..services.registry import InputValidationError, WorkflowCardPresentation, WorkflowCell, WorkflowNode
from .utils import resolve_upload_paths

MOST_FRAMES = 16  # a sheet past four rows of four shrinks each frame past what a vision model reads
SHEET_LONGEST = 512  # a sheet cell's longer side, in pixels
DEFAULT_FPS = 4.0
MAX_FPS = 50.0  # the most a WebP or GIF frame's whole milliseconds play (LF Animated Grid's own bound)
DEFAULT_COLUMNS = 4
LOOP_FORMATS = ("webp", "gif")
REASONING = ("off", "on", "auto")


def _endpoint() -> str:
    """LM Studio's native chat endpoint, as the writer blocks read it: a call without reasoning needs it."""
    from ..config import get_settings

    endpoint = str(getattr(get_settings(), "WORKFLOW_RUNNER_LMS_ENDPOINT", "") or "").strip()
    if not endpoint.endswith("/api/v1/chat"):
        raise ValueError("WORKFLOW_RUNNER_LMS_ENDPOINT names no LM Studio native chat endpoint (…/api/v1/chat), "
                         f"which a call without reasoning needs: {endpoint or 'unset'}")
    return endpoint


def sheet_dataset(count: int, columns: int) -> dict[str, Any]:
    """LF Image Grid's matrix for ``count`` frames, ``columns`` a row; a count that does not fill its rows is
    refused."""
    columns = min(columns, count)
    rows = math.ceil(count / columns)
    if rows * columns != count:
        raise ValueError(f"{count} frames do not fill rows of {columns}: give a multiple of {columns} frames, or "
                         "other columns")
    return {"columns": [{"id": f"frame_{n + 1}", "title": str(n + 1)} for n in range(columns)],
            "nodes": [{"id": f"row_{n + 1}", "value": ""} for n in range(rows)]}


def sheet_cell(first_frame: Path) -> tuple[int, int]:
    """A sheet cell the first frame's shape, ``SHEET_LONGEST`` pixels on its longer side."""
    from PIL import Image

    with Image.open(first_frame) as picture:
        width, height = picture.size
    scale = SHEET_LONGEST / max(width, height)
    return max(32, round(width * scale)), max(32, round(height * scale))


def _scalar(inputs: Dict[str, Any], field_id: str, default: Any) -> Any:
    raw = inputs.get(field_id, default)
    if isinstance(raw, list):
        raw = raw[0] if raw else default
    return default if raw is None or raw == "" else raw


def _number(inputs: Dict[str, Any], field_id: str, default: float, low: float, high: float) -> float:
    raw = _scalar(inputs, field_id, default)
    if isinstance(raw, bool):
        raise InputValidationError(field_id)
    try:
        value = float(str(raw).strip())
    except ValueError as error:
        raise InputValidationError(field_id) from error
    if not low <= value <= high:
        raise InputValidationError(field_id)
    return value


def _text(inputs: Dict[str, Any], field_id: str, default: str, *, blank: bool) -> str:
    raw = inputs.get(field_id, default)
    if not isinstance(raw, str) or (not blank and not raw.strip()):
        raise InputValidationError(field_id)
    return raw.strip()


def _choice(inputs: Dict[str, Any], field_id: str, options: tuple[str, ...]) -> str:
    value = _scalar(inputs, field_id, options[0])
    if value not in options:
        raise InputValidationError(field_id)
    return value


def _frames(inputs: Dict[str, Any]) -> tuple[Path, list[Path]]:
    """The clip's folder, inside the folders LF Nodes may read (a relative one in ComfyUI's input), and its frames as
    LF Load Images reads them: its own image extensions, so the sheet's matrix counts what it loads."""
    if not isinstance(inputs.get("dir"), str):
        raise InputValidationError("dir")
    folder = Path(resolve_upload_paths(inputs, "dir")[0])
    if not folder.is_dir():
        raise InputValidationError("dir")
    frames = sorted(path for path in folder.iterdir() if path.suffix.lower() in IMAGE_FILE_EXTENSIONS)
    if not 1 <= len(frames) <= MOST_FRAMES:
        raise ValueError(f"{folder} holds {len(frames)} frames: a clip's sheet takes 1 to {MOST_FRAMES}")
    return folder, frames


def _configure(prompt: Dict[str, Any], inputs: Dict[str, Any]) -> None:
    folder, frames = _frames(inputs)
    fps = _number(inputs, "fps", DEFAULT_FPS, 1.0, MAX_FPS)
    loop_format = _choice(inputs, "loop_format", LOOP_FORMATS)
    columns = _number(inputs, "columns", DEFAULT_COLUMNS, 1, MOST_FRAMES)
    if columns != int(columns):
        raise InputValidationError("columns")
    said = _text(inputs, "prompt", prompt["caption"]["inputs"]["prompt"], blank=False)
    naming = _text(inputs, "name_prompt", prompt["name"]["inputs"]["system_message"], blank=False)
    model = _text(inputs, "model", "", blank=True)
    release = inputs.get("release", True)
    if not isinstance(release, bool):
        raise InputValidationError("release")
    reasoning = _choice(inputs, "caption_reasoning", REASONING)
    endpoint = _endpoint()

    prompt["frames"]["inputs"]["dir"] = str(folder)
    prompt["loop"]["inputs"].update(fps=fps, save_webp=loop_format == "webp", save_gif=loop_format == "gif")
    width, height = sheet_cell(frames[0])
    prompt["sheet"]["inputs"].update(dataset=sheet_dataset(len(frames), int(columns)), cell_width=width,
                                     cell_height=height)
    prompt["caption"]["inputs"].update(url=endpoint, reasoning=reasoning,
                                       prompt=said.replace("{frames}", str(len(frames))))
    prompt["name"]["inputs"].update(url=endpoint, system_message=naming)
    if model:
        prompt["model"]["inputs"].update(model=model, url=endpoint)
    else:  # the model LM Studio holds says it: nothing to load or let go
        del prompt["model"]
        prompt["caption"]["inputs"]["model"] = prompt["name"]["inputs"]["model"] = ""
    if model and release:
        prompt["release"]["inputs"]["url"] = endpoint
    else:
        del prompt["release"]
        prompt["name_out"]["inputs"]["string"] = ["name", 0]


def _cell(field_id: str, node_id: str, label: str, description: str, value: Any, *, shape: str = "textfield",
          advanced: bool = False, props: Dict[str, Any] | None = None) -> WorkflowCell:
    return WorkflowCell(id=field_id, node_id=node_id, shape=shape, required=False, advanced=advanced, value=label,
                        description=description,
                        props={"lfLabel": label, "lfValue": value, "lfHelper": {"showWhenFocused": False,
                                                                                "value": description},
                               **(props or {})})


def _select(field_id: str, node_id: str, label: str, description: str, options: tuple[str, ...],
            advanced: bool) -> WorkflowCell:
    return WorkflowCell(id=field_id, node_id=node_id, shape="select", required=False, advanced=advanced, value=label,
                        description=description,
                        props={"lfValue": options[0], "lfTextfieldProps": {"lfLabel": label},
                               "lfDataset": {"nodes": [{"id": option, "value": option.upper() if len(option) < 5
                                                        else option.title(), "workflowValue": option}
                                                       for option in options]}})


def _build_workflow() -> WorkflowNode:
    graph_path = Path(__file__).resolve().with_suffix(".json")
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    inputs = [
        WorkflowCell(id="dir", node_id="frames", shape="textfield", value="The clip's frames",
                     description=f"A folder of one clip's frames ({', '.join(IMAGE_FILE_EXTENSIONS)}; 1 to "
                                 f"{MOST_FRAMES}, filling the sheet's rows, in the order Load Images reads them), "
                                 "inside ComfyUI's input, output or temp folders or one listed in lf_nodes_roots.txt; "
                                 "a relative path is read from the input folder.",
                     props={"lfLabel": "The clip's frames"}),
        _cell("fps", "loop", "Loop pace", "The loop's frames a second: slow by default, so a few frames sampled over "
              "a whole clip read as a flipbook.", str(DEFAULT_FPS),
              props={"lfHtmlAttributes": {"type": "number", "min": 1, "max": MAX_FPS, "step": 1}}),
        _select("loop_format", "loop", "Loop format", "An animated WebP keeps every shade; a GIF plays anywhere.",
                LOOP_FORMATS, advanced=False),
        _cell("columns", "sheet", "Sheet columns", "Frames a row of the sheet the model reads; the frames fill its "
              "rows.", str(DEFAULT_COLUMNS), advanced=True,
              props={"lfHtmlAttributes": {"type": "number", "min": 1, "max": MOST_FRAMES, "step": 1}}),
        _cell("prompt", "caption", "Caption instructions", "What the model is asked of the sheet; {frames} becomes "
              "the frames' count.", graph["caption"]["inputs"]["prompt"], advanced=True,
              props={"lfStyling": "textarea"}),
        _cell("name_prompt", "name", "Naming instructions", "How the second call names the clip from its caption; "
              "it never reasons.", graph["name"]["inputs"]["system_message"], advanced=True,
              props={"lfStyling": "textarea"}),
        _cell("model", "model", "Model", "An LM Studio vision model's key, loaded for the run; blank asks the model "
              "LM Studio holds loaded.", "", advanced=True),
        _cell("release", "release", "Let the model go", "Unload a named model after the name; keep it loaded to "
              "caption the next clip without loading it again.", True, shape="toggle", advanced=True),
        _select("caption_reasoning", "caption", "Reasoning while it looks", "Whether the model reasons before it "
                "says what happens; naming never reasons.", REASONING, advanced=True),
    ]
    outputs = [
        WorkflowCell(id="loop", node_id="loop", shape="masonry", description="The clip's frames as a slow loop."),
        WorkflowCell(id="caption", node_id="caption_out", shape="code", description="What happens over the clip."),
        WorkflowCell(id="name", node_id="name_out", shape="code", description="The clip's name, in a few words."),
        WorkflowCell(id="sheet", node_id="sheet", shape="masonry", description="The frames on the sheet the model "
                                                                                "read."),
    ]
    return WorkflowNode(
        id="caption_clip_loop",
        value="Caption Clip Loop",
        description="A clip's frames in: a slow animated loop of them, what happens over the clip said by a local "
                    "vision model, and a name of a few words out.",
        category="LLM",
        card=WorkflowCardPresentation(summary="Caption a clip from its frames and loop them slowly."),
        inputs=inputs,
        outputs=outputs,
        configure_prompt=_configure,
        workflow_path=graph_path,
    )


WORKFLOW = _build_workflow()

__all__ = ["WORKFLOW", "sheet_cell", "sheet_dataset"]
