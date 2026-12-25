"""What the nodes that read a JSON object share."""

from collections.abc import Callable
from typing import Any

# region unwrap_object
def unwrap_object(value: Any) -> Any:
    """``value``, or the object in it when a list holds that object and no more."""

    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        return value[0]
    return value
# endregion

# region reorder_keys
def reorder_keys(value: Any, reorder: Callable[[list], object], *, in_place: bool) -> Any:
    """The object in ``value`` with its keys as ``reorder`` leaves them, in a list where it came in one.

    ``in_place`` writes into what was handed in, which is the giver's own result in ComfyUI's cache: whoever else reads
    it sees the new order too. A value that holds no object comes back itself.
    """

    target = unwrap_object(value)
    if not isinstance(target, dict):
        return value

    keys = list(target)
    reorder(keys)
    ordered = {key: target[key] for key in keys}
    if in_place:
        target.clear()
        target.update(ordered)
        return value
    return ordered if target is value else [ordered]
# endregion
