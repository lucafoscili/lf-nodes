import os
from typing import Tuple

from ...allowed_path import allowed_path
from .sanitize_filename import sanitize_filename

__all__ = ["resolve_uploaded_filepath"]

# region resolve_uploaded_filepath
def resolve_uploaded_filepath(directory: str, file_name: str) -> Tuple[str, str]:
    """
    Resolve an uploaded filename to the path actually present on disk.

    The frontend saves uploaded files using a sanitized filename. This helper
    tries the sanitized name first, then the original name, and returns the
    first path that exists. If neither exists it returns the sanitized path
    (where the frontend most likely wrote the file).

    Returns a tuple (file_path, actual_filename) where actual_filename is the
    basename found on disk (or the sanitized candidate if not found).

    Raises:
        PathOutsideRoots: ``file_name``, or the candidate found or returned, is absolute or climbs (by ``..`` or a
            link) out of ``directory``.
    """

    def confined(name: str) -> str:
        allowed_path(name, base=directory, within=directory, what="file_name")
        return os.path.join(directory, name)

    confined(file_name)
    sanitized_name = sanitize_filename(file_name) or file_name

    for name in (sanitized_name, file_name):
        path = os.path.join(directory, name)
        if os.path.exists(path):
            return confined(name), os.path.basename(path)

    return confined(sanitized_name), sanitized_name
# endregion
