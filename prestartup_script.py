"""ComfyUI runs this before it builds its nodes: LF Nodes' preview cache leaves the input folder.

Every widget preview is kept there and shown by a link of type ``input``. ComfyUI's dataset nodes walk every folder under
input while it starts and again for each node list, and other packs' nodes do too: 12,250 cache folders on a USB disk
kept it silent for minutes. Nothing walks the output folder. The links stay as they are, since saved workflows and
history hold them: ``modules/utils/preview_cache.py`` says where they lead.
"""

import logging
import os

import folder_paths

PREVIEW_CACHE = "_lf_external_previews"
"""modules/utils/preview_cache.py's PREVIEW_CACHE_SUBDIR, which cannot be imported this early; a test holds them equal."""


def move_preview_cache() -> None:
    """One rename, or none: the cache stays under input, still in use there, where it cannot be renamed (another disk,
    a file held open) or where the output folder already has one."""
    old = os.path.join(folder_paths.get_input_directory(), PREVIEW_CACHE)
    new = os.path.join(folder_paths.get_output_directory(), PREVIEW_CACHE)
    if not os.path.isdir(old):
        return
    try:
        if os.path.exists(new):
            raise FileExistsError(f"{new} exists too")
        os.makedirs(os.path.dirname(new), exist_ok=True)
        os.rename(old, new)
    except OSError as error:
        logging.warning("LF Nodes: the preview cache stays in %s, which slows ComfyUI's start and node list (%s). "
                        "Clearing it in LF Nodes' settings moves it.", old, error)
    else:
        logging.info("LF Nodes: moved the preview cache to %s; its links still work.", new)


move_preview_cache()
