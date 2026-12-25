import json
from urllib.parse import unquote

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import allowed_path
from ...utils.helpers.logic import normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_LoadLocalJSON
class LF_LoadLocalJSON(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadLocalJSON", "Load JSON from disk", CATEGORY,
            inputs=[
                io.String.Input("url", default="", tooltip=(
                    "The JSON file, as a path or a file:// URL (i.e.: file://C:/ComfyUI/input/myjson.json): relative "
                    "to ComfyUI's input folder, or inside ComfyUI's input, output, temp, user or model folders, or a "
                    "folder listed in lf_nodes_roots.txt beside ComfyUI's main.py.")),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[JSON.Output(display_name="json", tooltip="Loaded JSON data.")],
        )

    @classmethod
    def execute(cls, url, **_) -> io.NodeOutput:
        url = normalize_list_to_value(url)

        if not url.startswith("file://"):
            url = f"file://{url}"

        file_path = allowed_path(unquote(url[7:]), what="url")
        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)

        url_node = {"description": url, "icon": "json", "id": url, "value": url}
        root = {"children": [url_node], "icon": "check", "id": "root", "value": "JSON loaded successfully!"}
        tell(cls, {"dataset": {"nodes": [root]}})

        return io.NodeOutput(data)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadLocalJSON": LF_LoadLocalJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadLocalJSON": "Load JSON from disk",
}
# endregion
