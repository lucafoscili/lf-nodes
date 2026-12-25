import fnmatch
import os

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import allowed_path, allowed_walk
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.helpers.ui import create_history_node
from ...utils.node import lf_schema, tell, ui_widget

FILE_BLOB = io.Custom(Input.FILE_BLOB)

# region LF_LoadFileOnce
class LF_LoadFileOnce(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadFileOnce", "Load file from disk once", CATEGORY,
            inputs=[
                io.String.Input("dir", tooltip=(
                    "Folder of the files to load: relative to ComfyUI's input folder, or an absolute path inside "
                    "ComfyUI's input, output, temp, user or model folders, or a folder listed in lf_nodes_roots.txt "
                    "beside ComfyUI's main.py.")),
                io.Boolean.Input("subdir", default=False,
                                 tooltip="Indicates whether to also load images from subdirectories."),
                io.Boolean.Input("strip_ext", default=True,
                                 tooltip="Whether to remove file extensions from filenames."),
                io.Boolean.Input("enable_history", default=True, tooltip=(
                    "Enables history, saving the execution value and date of the widget to prevent the same "
                    "filename to be loaded twice.")),
                io.String.Input("filter", optional=True, default="",
                                tooltip="This field can be used to filter file names. Supports wildcards (*)."),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                FILE_BLOB.Output(display_name="file_blob", tooltip="File-blob of the loaded file."),
                io.String.Output(display_name="file_content", tooltip="Content of the loaded file as string."),
                io.String.Output(display_name="name", tooltip="Name of the loaded file."),
                FILE_BLOB.Output(display_name="file_blob_list", tooltip="List of file-blobs of the loaded files.",
                                 is_output_list=True),
                io.String.Output(display_name="file_content_list",
                                 tooltip="List of contents of the loaded files as strings.", is_output_list=True),
                io.String.Output(display_name="name_list", tooltip="List of names of the loaded files.",
                                 is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, dir, subdir, strip_ext, enable_history, filter=None, ui_widget="", **_) -> io.NodeOutput:
        dir = str(allowed_path(normalize_list_to_value(dir), what="dir"))
        subdir, strip_ext, enable_history = map(normalize_list_to_value, (subdir, strip_ext, enable_history))
        filter = normalize_list_to_value(filter).strip()
        ui_widget = normalize_json_input(ui_widget)

        nodes: list[dict] = ui_widget.get("nodes", [])
        previous_files = {node["value"] for node in nodes} if nodes else set()

        data, file_name, text = None, None, None

        # Never through a link out of the folders LF Nodes may read (allowed_walk).
        for root, filenames in allowed_walk(dir, recursive=subdir):
            if filter and os.sep in filter and filter not in os.path.join(root, ''):
                continue

            for filename in filenames:
                if filter and os.sep not in filter:
                    if not fnmatch.fnmatch(filename, filter):
                        continue

                file_name_stripped = os.path.splitext(filename)[0] if strip_ext else filename
                if file_name_stripped in previous_files:
                    continue

                file_path = os.path.join(root, filename)
                with open(file_path, "rb") as f:
                    data = f.read()
                try:
                    text = data.decode("utf-8")
                except UnicodeDecodeError:
                    text = ""

                file_name = file_name_stripped

                if enable_history:
                    create_history_node(file_name_stripped, nodes)
                break

        tell(cls, {"dataset": {"nodes": nodes}})

        return io.NodeOutput(data, text, file_name, [data], [text], [file_name])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadFileOnce": LF_LoadFileOnce,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadFileOnce": "Load file from disk once",
}
# endregion
