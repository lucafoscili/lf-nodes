"""What the two nodes that read uploaded files share: the type of the upload and the folder it went to."""

from comfy_api.latest import io

from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_dir

UPLOAD = io.Custom(Input.LF_UPLOAD)

# region upload_dir_input
def upload_dir_input() -> io.Input:
    return io.Combo.Input("upload_dir", optional=True, options=["input", "output", "temp"], default="temp",
                          tooltip="Directory where the files are uploaded.")
# endregion

# region upload_directory
def upload_directory(upload_dir: str) -> str:
    """The folder ``upload_dir`` names: temp for anything but input and output."""

    return get_comfy_dir(upload_dir if upload_dir in ("input", "output") else "temp")
# endregion
