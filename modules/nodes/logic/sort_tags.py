from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.helpers.torch import get_clip_tokens
from ...utils.node import lf_schema, tell, ui_widget

# region _split_tags
def _split_tags(caption: str) -> list[str]:
    """The tags of a comma-separated caption, trimmed, the empty ones left out."""

    if not caption:
        return []
    return [tag.strip() for tag in caption.split(',') if tag.strip()]
# endregion

# region _log_entry
def _log_entry(original: str, sorted_caption: str, clip, clip_limit: int) -> str:
    """One caption as it came and as it is sorted, with its CLIP tokens and whether they are over ``clip_limit``."""

    token_count, token_list = get_clip_tokens(clip, sorted_caption)
    over = token_count > clip_limit
    warn = "⚠️ **TRUNCATES**" if over else "✅ within limit"
    token_lines = "\n".join(f"{i+1:02d}: {tok}" for i, tok in enumerate(token_list))
    return (
        f"### Original\n`{original}`\n\n"
        f"### Sorted\n`{sorted_caption}`\n\n"
        f"**CLIP tokens:** {token_count} / {clip_limit} {warn}\n\n---\n"
        f"<details><summary>Show tokens</summary>\n\n"
        f"{token_lines}\n\n</details>"
    )
# endregion

# region LF_SortTags
class LF_SortTags(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SortTags", "Sort tags", CATEGORY,
            inputs=[
                io.Clip.Input("clip", tooltip="CLIP model to use for tokenization."),
                io.String.Input("caption",
                                tooltip="The caption(s) whose tags need re-ordering. One per line or comma-separated."),
                io.String.Input("desired_order", default="masterpiece, best quality",
                                tooltip="Comma-separated list indicating the desired leading order."),
                io.Int.Input("clip_limit", default=75, step=1,
                             tooltip="Maximum number of CLIP tokens allowed. Exceeding this will display a warning in the output widget."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.String.Output(display_name="string", tooltip="Final sorted caption string."),
                io.String.Output(display_name="string_list", tooltip="List of all sorted caption strings (if any).",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, clip, caption, desired_order, clip_limit, **_) -> io.NodeOutput:
        clip, caption, desired_order, clip_limit = map(normalize_list_to_value,
                                                       (clip, caption, desired_order, clip_limit))

        order_tags = _split_tags(desired_order)
        out_lines: list[str] = []
        logs: list[str] = []

        for line in caption.splitlines():
            original = line.strip()
            tags = _split_tags(original)
            leading = [tag for tag in order_tags if tag in tags]
            trailing = [tag for tag in tags if tag not in order_tags]
            sorted_caption = ', '.join(leading + trailing)

            out_lines.append(sorted_caption)
            logs.append(_log_entry(original, sorted_caption, clip, clip_limit))

        tell(cls, {"value": "\n".join(logs)})

        result = "\n".join(out_lines)
        return io.NodeOutput(result, [result])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SortTags": LF_SortTags,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SortTags": "Sort tags",
}
# endregion
