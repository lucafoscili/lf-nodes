import json
from urllib.parse import unquote

from . import CATEGORY
from ...utils.constants import FUNCTION, Input
from ...utils.helpers.comfy import allowed_path, safe_send_sync
from ...utils.helpers.logic import normalize_list_to_value

# region LF_LoadLocalJSON
class LF_LoadLocalJSON:
    @classmethod
    def INPUT_TYPES(self):
        return {
            "required": {
                "url": (Input.STRING, {
                    "default": "",
                    "tooltip": "The JSON file, as a path or a file:// URL (i.e.: file://C:/ComfyUI/input/myjson.json): relative to ComfyUI's input folder, or inside ComfyUI's input, output, temp, user or model folders, or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py."
                }),
            },
            "optional": {
                "ui_widget": (Input.LF_TREE, {
                    "default": {}
                }),
            },
            "hidden": {
                "node_id": "UNIQUE_ID",
            }
        }

    CATEGORY = CATEGORY
    FUNCTION = FUNCTION
    OUTPUT_TOOLTIPS = (
        "Loaded JSON data.",
    )
    RETURN_NAMES = ("json",)
    RETURN_TYPES = (Input.JSON,)

    def on_exec(self, **kwargs: dict):
        url: str = normalize_list_to_value(kwargs.get("url"))

        if not url.startswith("file://"):
            url = f"file://{url}"

        file_path = allowed_path(unquote(url[7:]), what="url")
        with open(file_path, 'r', encoding='utf-8') as file:
            data = json.load(file)

        nodes: list[dict] = []
        root: dict = { "children": nodes, "icon":"check", "id": "root", "value": "JSON loaded successfully!" }
        dataset: dict = { "nodes": [root] }
        nodes.append({ "description": url, "icon": "json", "id": url, "value": url })

        safe_send_sync("loadlocaljson", {
            "dataset": dataset,
        }, kwargs.get("node_id"))

        return (data,)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadLocalJSON": LF_LoadLocalJSON,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadLocalJSON": "Load JSON from disk",
}
# endregion
