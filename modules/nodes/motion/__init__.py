"""What the motion nodes share: their category, and what they say of a path or a body."""

from ...utils.constants import CATEGORY_PREFIX

CATEGORY = f"{CATEGORY_PREFIX}/Motion"
BODIES = ["female", "neutral", "male"]
# How every tooltip that asks for a file ends.
WHERE_PATHS_LIVE = ("relative to ComfyUI's input folder, or an absolute path inside ComfyUI's input, output, temp, user "
                    "or model folders or a folder listed in lf_nodes_roots.txt beside ComfyUI's main.py.")
