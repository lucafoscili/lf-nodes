from pathlib import Path
from typing import Any

from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX
from ...utils.helpers.comfy import get_comfy_dir, resolve_filepath
from ...utils.node import lf_schema, ui_widget

CATEGORY = f"{CATEGORY_PREFIX}/IO Operations"

# region saver_schema
def saver_schema(node_id: str, display_name: str, content: io.Input, noun: str, *settings: io.Input, widget: str,
                 output: io.Output) -> io.Schema:
    """The schema of a node that saves what it is given: ``content``, where to save it and its ``settings`` in, the
    widget that shows the files, ``output`` out, and the end of a graph.

    ``noun`` names the content where the path's tooltip speaks of it: "Markdown", "SVG".
    """

    return lf_schema(
        node_id, display_name, CATEGORY,
        inputs=[
            content,
            io.String.Input("filename_prefix", default="",
                            tooltip=f"Path and filename for saving the {noun}. Use slashes to set directories."),
            io.Boolean.Input("add_timestamp", default=True, tooltip="Add timestamp to the filename as a suffix."),
            *settings,
            ui_widget(widget),
        ],
        outputs=[output],
        is_output_node=True,
    )
# endregion

# region counter_input
def counter_input() -> io.Input:
    return io.Boolean.Input("add_counter", default=True, tooltip="Add a counter to the filename to avoid overwriting.")
# endregion

# region new_output_file
def new_output_file(label: str, **words: Any) -> tuple[Path, str]:
    """The path ``resolve_filepath`` gives under ComfyUI's output for ``words``, and its name relative to that folder.

    ``label`` names the file in the refusal of a path that leaves the folder.
    """

    output_root = Path(get_comfy_dir("output")).resolve(strict=False)
    resolved, _, _ = resolve_filepath(base_output_path=str(output_root), **words)
    path = Path(resolved).resolve(strict=False)
    try:
        return path, path.relative_to(output_root).as_posix()
    except ValueError as error:
        raise ValueError(f"Resolved {label} output path must remain inside ComfyUI's output directory.") from error
# endregion

# region file_payload
def file_payload(schema: str, name: str, byte_length: int, icon: str, message: str) -> dict[str, Any]:
    """What a node says of the one file it leaves in output: the widget's tree, the file's name and its receipt."""

    file_node = {"description": f"{byte_length} bytes", "icon": icon, "id": name, "value": name}
    return {
        "dataset": {"nodes": [{"children": [file_node], "icon": "check", "id": "root", "value": message}]},
        "file_names": [name],
        "receipt": {"schema": schema, "file_name": name, "storage_type": "output", "byte_length": byte_length},
    }
# endregion
