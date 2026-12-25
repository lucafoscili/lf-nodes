import os
import re

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import allowed_path, allowed_walk
from ...utils.helpers.logic import normalize_json_input, normalize_list_to_value
from ...utils.helpers.ui import create_history_node
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region find_missing_references
def find_missing_references(code):
    """
    Identify constants and helper functions that are used but not defined in the code region.
    """
    # Patterns for constants (uppercase words) and function calls
    constant_pattern = r'\b([A-Z_][A-Z0-9_]*)\b'
    function_pattern = r'\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\('

    # All defined names within the region
    defined_names = set(re.findall(r'\bdef ([a-zA-Z_][a-zA-Z0-9_]*)\b|\b([A-Z_][A-Z0-9_]*)\b\s*=', code))
    defined_functions = {name[0] for name in defined_names if name[0]}
    defined_constants = {name[1] for name in defined_names if name[1]}

    # Find all constants and functions used in the code
    used_constants = set(re.findall(constant_pattern, code))
    used_functions = set(re.findall(function_pattern, code))

    # Missing constants and functions
    missing_constants = list(used_constants - defined_constants)
    missing_functions = list(used_functions - defined_functions)

    return missing_constants, missing_functions
# endregion

# region LF_RegionExtractor
class LF_RegionExtractor(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_RegionExtractor", "Extract region from sources", CATEGORY,
            inputs=[
                io.String.Input("dir", tooltip=(
                    "Folder or file of the sources: relative to ComfyUI's input folder, or an absolute path inside "
                    "ComfyUI's input, output, temp, user or model folders, or a folder listed in lf_nodes_roots.txt "
                    "beside ComfyUI's main.py.")),
                io.Boolean.Input("subdir", default=False,
                                 tooltip="Whether to load Python files from subdirectories as well."),
                io.Boolean.Input("enable_history", default=True,
                                 tooltip="Tracks extracted regions to avoid reprocessing."),
                io.String.Input("extension", default="py", tooltip="Extension of the files that will be read."),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                JSON.Output(display_name="regions", tooltip="Extracted code regions."),
                JSON.Output(display_name="regions_list", tooltip="List of all extracted code regions.",
                            is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, dir, subdir, enable_history, extension, ui_widget="", **_) -> io.NodeOutput:
        dir_path = str(allowed_path(normalize_list_to_value(dir), what="dir"))
        subdir, enable_history, extension = map(normalize_list_to_value, (subdir, enable_history, extension))
        ui_widget = normalize_json_input(ui_widget)

        if not extension.startswith("."):
            extension = f".{extension}"

        files: list[str] = []
        if os.path.isfile(dir_path):
            # 'dir' is actually a file
            if dir_path.endswith(extension):
                files.append(dir_path)
            else:
                # The file does not have the correct extension
                print(f"The file {dir_path} does not have the '{extension}' extension.")
                return io.NodeOutput({}, [])
        elif os.path.isdir(dir_path):
            # 'dir' is a directory
            # Never through a link out of the folders LF Nodes may read (allowed_walk).
            for root, f in allowed_walk(dir_path, recursive=subdir):
                files.extend([os.path.join(root, file) for file in f if file.endswith(extension)])
        else:
            print(f"The path {dir_path} is neither a file nor a directory.")
            return io.NodeOutput({}, [])

        regions_list: list[dict] = []
        nodes: list[dict] = ui_widget.get("nodes", [])

        for file_path in files:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                code = f.read()

                if enable_history and ui_widget.get(file_path):
                    continue

                pattern = r"# region (.+?)\n(.*?)# endregion"
                matches = re.findall(pattern, code, re.DOTALL)

                for match in matches:
                    name = match[0].strip()
                    code_region = match[1].strip()

                    constants, helper_functions = find_missing_references(code_region)

                    if enable_history:
                        create_history_node(name, nodes)

                    regions_list.append({
                        "file": file_path,
                        "name": name,
                        "code": code_region,
                        "constants": constants,
                        "helperFunctions": helper_functions
                    })

        tell(cls, {"dataset": {"nodes": nodes}})

        return io.NodeOutput(regions_list, regions_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_RegionExtractor": LF_RegionExtractor,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_RegionExtractor": "Extract region from sources",
}
# endregion
