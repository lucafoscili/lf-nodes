"""What the selectors share: the choice, the filter and the random pick, a model's card, a history and the caches.

A selector gives one of the choices it offers, picked by the user or by a seed. One of a model file shows that file's
card (:class:`ModelSelector`); the others show a history of what they gave (:func:`tell_history`).
"""

import random
from collections.abc import Callable
from typing import Any

from comfy_api.latest import io

from ...utils.constants import CATEGORY_PREFIX, INT_MAX
from ...utils.helpers.api import process_model_async
from ...utils.helpers.comfy import get_current_client_id, safe_send_sync
from ...utils.helpers.logic import (
    dataset_from_metadata,
    filter_list,
    is_none,
    LazyCache,
    normalize_json_input,
    register_cache,
)
from ...utils.helpers.ui import create_history_node
from ...utils.node import tell

CATEGORY = f"{CATEGORY_PREFIX}/Selectors"

# What each selector of a model file gave last, at each place in a graph: by the node's id and the place's.
_LAST_SELECTION: dict[tuple[str, str], Any] = {}

# region inputs
def choice_input(name: str, choices: list, tooltip: str) -> io.Input:
    """The dropdown a selector picks from, "None" first."""

    return io.Combo.Input(name, options=["None"] + choices, default="None", tooltip=tooltip)


def civitai_input(tooltip: str = "Attempts to retrieve more info about the model from CivitAI.") -> io.Input:
    return io.Boolean.Input("get_civitai_info", default=True, tooltip=tooltip)


def history_input(tooltip: str = "Enables history, saving the execution value and date of the widget.") -> io.Input:
    return io.Boolean.Input("enable_history", default=True, tooltip=tooltip)


def weight_input(tooltip: str) -> io.Input:
    return io.Float.Input("weight", default=1.0, min=-3.0, max=3.0, tooltip=tooltip)


def randomize_input(tooltip: str) -> io.Input:
    return io.Boolean.Input("randomize", default=False, tooltip=tooltip)


def filter_input(tooltip: str) -> io.Input:
    return io.String.Input("filter", default="", tooltip=tooltip)


def seed_input(**words: Any) -> io.Input:
    return io.Int.Input("seed", default=42, min=0, max=INT_MAX,
                        tooltip="Seed value for when randomization is active.", **words)


def stack_input(name: str, tooltip: str) -> io.Input:
    """A socket for what an earlier selector wrote, which this one writes before."""

    return io.String.Input(name, optional=True, default="", force_input=True, tooltip=tooltip)
# endregion

# region pick
def chosen(value: Any) -> Any:
    """The dropdown's value, or None where nothing was chosen."""

    return None if is_none(value) else value


def narrowed(choices: list[str], filter: str) -> list[str]:
    """``choices``, or those of them that ``filter`` matches where there is one."""

    if not filter:
        return choices
    matching = filter_list(filter, choices)
    if not matching:
        raise ValueError(f"Not found a model with the specified filter: {filter}")
    return matching


def picked(choices: list[str], seed: int) -> str:
    random.seed(seed)
    return random.choice(choices)
# endregion

# region loaded_models
def loaded_models() -> LazyCache:
    """A cache for what a selector loads, emptied with the pack's other caches."""

    cache = LazyCache()
    register_cache(cache)
    return cache
# endregion

# region ModelSelector
class ModelSelector:
    """What a selector of model files adds to its node: the card its widget shows of the file it gave.

    A card holds the file's cover, hash and CivitAI page. It is sent at once, and again when a hash that was not yet
    worked out is. It stands before ``io.ComfyNode`` among the bases, so that its ``validate_inputs`` is the one ComfyUI
    finds: it takes any choice, a file that has come since the page was loaded too.
    """

    @classmethod
    def validate_inputs(cls, **kwargs):
        return True

    @classmethod
    def keeps_saved_card(cls, metadata: dict) -> bool:
        """Whether a card saved beside the file stands, and CivitAI is not asked."""

        return bool(metadata.get("saved_info"))

    @classmethod
    def asks_civitai(cls, metadata: dict, hash_value: str, wanted: bool) -> bool:
        """Whether the page is to fetch the card from CivitAI, which takes the file's hash."""

        return (wanted and not cls.keeps_saved_card(metadata) and not metadata.get("metadata_pending", False)
                and bool(hash_value) and hash_value != "Unknown")

    @classmethod
    def card(cls, metadata: dict, wanted: bool) -> dict:
        """The widget's payload for one file."""

        dataset, hash_value = dataset_from_metadata(metadata)
        return {
            "datasets": [dataset],
            "hashes": [hash_value if hash_value != "Unknown" else ""],
            "apiFlags": [cls.asks_civitai(metadata, hash_value, wanted)],
            "paths": [metadata.get("model_path") or ""],
        }

    @classmethod
    def show_card(cls, model_type: str, name: str, folder: str, get_civitai_info: bool) -> dict:
        """The metadata of the file a selector gives, its card shown."""

        wanted = bool(get_civitai_info)
        on_complete = None
        if cls.hidden.unique_id and name:
            send = cls.later_sender()

            def on_complete(ready: dict) -> None:
                # The node may have given another file while this one was hashed.
                path = ready.get("model_path")
                if path and cls.remembered() == path:
                    send(cls.card(ready, wanted))

        metadata = process_model_async(model_type, name, folder, on_complete=on_complete)
        cls.remember(metadata.get("model_path"))
        tell(cls, cls.card(metadata, wanted))
        return metadata

    @classmethod
    def show_no_card(cls) -> None:
        """For a run that chose nothing: the widget fetches nothing, and a card still to come is not shown."""

        tell(cls, {"apiFlags": [False]})
        cls.remember(None)

    @classmethod
    def later_sender(cls) -> Callable[[dict], None]:
        """A send to the widget for a thread that outlives the run: to the client that asked for the run."""

        event = cls.SCHEMA.node_id.removeprefix("LF_").lower()
        node_id, client_id = cls.hidden.unique_id, get_current_client_id()
        return lambda payload: safe_send_sync(event, payload, node_id, target_client_id=client_id)

    @classmethod
    def remember(cls, selection: Any) -> None:
        """Keep what the node gave at its place in the graph, or forget it where that is nothing."""

        if not cls.hidden.unique_id:
            return
        place = (cls.SCHEMA.node_id, cls.hidden.unique_id)
        if selection:
            _LAST_SELECTION[place] = selection
        else:
            _LAST_SELECTION.pop(place, None)

    @classmethod
    def remembered(cls) -> Any:
        return _LAST_SELECTION.get((cls.SCHEMA.node_id, cls.hidden.unique_id))
# endregion

# region history
def history_nodes(ui_widget: Any) -> list[dict]:
    """The history the widget holds, which a run adds to."""

    return normalize_json_input(ui_widget).get("nodes", [])


def tell_history(node: type[io.ComfyNode], value: str, enable_history: bool, nodes: list[dict]) -> None:
    """Add ``value`` to the history, where the node keeps one, and show it in the widget."""

    if enable_history:
        create_history_node(value, nodes)
    tell(node, {"dataset": {"nodes": nodes}})
# endregion
