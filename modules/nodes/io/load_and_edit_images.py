import copy
import torch

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import get_current_client_id
from ...utils.helpers.editing import (
    EditingSession,
    apply_editor_config_to_dataset,
    build_editor_config_from_dataset,
    ensure_dataset_context,
    extract_dataset_entries,
    resolve_image_selection,
)
from ...utils.helpers.logic import normalize_conditioning, normalize_json_input, normalize_list_to_value
from ...utils.helpers.torch import create_dummy_image_tensor
from ...utils.node import JSON, lf_schema, tell, ui_widget

TAGGER = io.Custom(Input.TAGGER)

# region _prepare_dataset
def _prepare_dataset(session: EditingSession, ui_dataset: dict) -> dict:
    if isinstance(ui_dataset, dict) and ui_dataset:
        dataset = copy.deepcopy(ui_dataset)
        default_status = "completed"
    else:
        dataset = {"nodes": [], "prefix": "load_and_edit"}
        default_status = "pending"

    dataset["prefix"] = "load_and_edit"
    session.bind_dataset_context(dataset, default_status=default_status)

    nodes = dataset.get("nodes")
    if not isinstance(nodes, list):
        dataset["nodes"] = []

    ensure_dataset_context(dataset)

    return dataset
# endregion

# region LF_LoadAndEditImages
class LF_LoadAndEditImages(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadAndEditImages", "Load and edit images", CATEGORY,
            inputs=[
                io.Model.Input("model", optional=True, tooltip="Optional diffusion model reused by inpaint edits."),
                io.Clip.Input("clip", optional=True, tooltip="Optional CLIP encoder reused by inpaint edits."),
                io.Vae.Input("vae", optional=True, tooltip="Optional VAE reused by inpaint edits."),
                io.Conditioning.Input("positive_conditioning", optional=True,
                                      tooltip="Optional positive conditioning to reuse during inpaint edits."),
                io.Conditioning.Input("negative_conditioning", optional=True,
                                      tooltip="Optional negative conditioning to reuse during inpaint edits."),
                TAGGER.Input("wd14_tagger", optional=True,
                             tooltip="Optional WD14 tagger (HF or ONNX) reused by inpaint edits."),
                JSON.Input("config", optional=True,
                           tooltip="Optional image editor configuration JSON (navigation/defaults/selection)."),
                ui_widget(Input.LF_IMAGE_EDITOR),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Edited image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of edited image tensors.",
                                is_output_list=True),
                io.String.Output(display_name="name", tooltip="Names of the images.", is_output_list=True),
                io.String.Output(display_name="creation_date", tooltip="Creation dates of the images.",
                                 is_output_list=True),
                io.Int.Output(display_name="nr", tooltip="Count of edited images."),
                io.Image.Output(display_name="selected_image", tooltip="Selected image tensor."),
                io.Int.Output(display_name="selected_index", tooltip="Index of the selected image."),
                io.String.Output(display_name="selected_name", tooltip="Name of the selected image."),
                JSON.Output(display_name="metadata", tooltip="Metadata of the images."),
                JSON.Output(display_name="dataset", tooltip="Dataset for visualization."),
                JSON.Output(display_name="config",
                            tooltip="Reusable image editor configuration derived from the dataset."),
            ],
        )

    @classmethod
    def execute(cls, model=None, clip=None, vae=None, positive_conditioning=None, negative_conditioning=None,
                wd14_tagger=None, config=None, ui_widget=None, **_) -> io.NodeOutput:
        session = EditingSession(
            node_id=cls.hidden.unique_id,
            owner_client_id=get_current_client_id(),
        )

        model_value, clip_value, vae_value = map(normalize_list_to_value, (model, clip, vae))

        positive_conditioning_value = normalize_conditioning(positive_conditioning)
        negative_conditioning_value = normalize_conditioning(negative_conditioning)

        wd14_tagger_value = normalize_list_to_value(wd14_tagger)

        try:
            config_value = normalize_json_input(config) if config is not None else None
        except TypeError:
            config_value = None

        ui_dataset = normalize_json_input(ui_widget) or {}
        previous_context_id = (
            ui_dataset.get("context_id") if isinstance(ui_dataset, dict) else None
        )
        dataset = _prepare_dataset(session, ui_dataset)

        if config_value is None and isinstance(ui_dataset, dict):
            config_value = build_editor_config_from_dataset(ui_dataset)

        if isinstance(config_value, dict):
            apply_editor_config_to_dataset(dataset, config_value)

        # Applying a reusable config intentionally strips its old transactional
        # context. Rebind the selection before persisting or publishing this
        # fresh session.
        ensure_dataset_context(dataset, dataset.get("context_id"))

        session.register_context(
            dataset,
            # It returns at once: its editor's model filters wait for an empty queue.
            holds_graph=False,
            model=model_value,
            clip=clip_value,
            vae=vae_value,
            seed=None,
            positive_conditioning=positive_conditioning_value,
            negative_conditioning=negative_conditioning_value,
            wd14_tagger=wd14_tagger_value,
            node_event="loadandeditimages",
        )
        session.retire_owned_context(
            previous_context_id,
            except_context_id=dataset.get("context_id"),
        )

        tell(cls, {"value": dataset.get("context_id")})

        results = session.collect_results(dataset)
        image_batch = list(results.batch_list or [])
        image_list = list(results.image_list or [])

        context_id = ensure_dataset_context(dataset)

        names, urls, node_ids, metadata_entries = extract_dataset_entries(
            dataset,
            fallback_count=len(image_list),
            context_id=context_id,
        )

        creation_dates = ["" for _ in names]
        image_count = len(names) if names else len(image_list)

        raw_selection = results.selected_entry or dataset.get("selection") or {}
        selection = dict(raw_selection) if isinstance(raw_selection, dict) else {}

        sel_idx_raw = selection.get("index") if isinstance(selection.get("index"), int) else None
        sel_name_raw = selection.get("name") if isinstance(selection.get("name"), str) else None
        sel_node_id_raw = selection.get("node_id") if isinstance(selection.get("node_id"), str) else None
        sel_url_raw = selection.get("url") if isinstance(selection.get("url"), str) else None

        selected_image_tensor, selected_index, selected_name = resolve_image_selection(
            image_list,
            names,
            selection_index=sel_idx_raw,
            selection_name=sel_name_raw,
            selection_node_id=sel_node_id_raw,
            selection_url=sel_url_raw,
            node_ids=node_ids,
            urls=urls,
        )

        if selected_index is not None:
            selection["index"] = selected_index

        if selected_name:
            selection["name"] = selected_name

        if selected_index is not None and 0 <= selected_index < len(node_ids):
            node_id_value = node_ids[selected_index]
            if node_id_value:
                selection.setdefault("node_id", node_id_value)
            if selected_index < len(urls):
                url_value = urls[selected_index]
                if url_value:
                    selection.setdefault("url", url_value)

        if context_id:
            selection["context_id"] = context_id

        dataset["selection"] = selection

        metadata_list = []
        for entry in metadata_entries:
            metadata_list.append({k: v for k, v in entry.items() if v is not None})

        entry_count = len(image_list)
        entry_cardinalities = {
            len(names),
            len(urls),
            len(node_ids),
            len(metadata_list),
            entry_count,
        }
        if len(entry_cardinalities) != 1:
            raise ValueError(
                "Editing dataset metadata and image cardinality do not match."
            )

        if image_batch:
            primary_image = image_batch[0]
        elif isinstance(selected_image_tensor, torch.Tensor):
            primary_image = selected_image_tensor
        elif image_list:
            primary_image = image_list[0]
        else:
            primary_image = create_dummy_image_tensor()

        if not isinstance(selected_image_tensor, torch.Tensor):
            selected_image_tensor = primary_image if isinstance(primary_image, torch.Tensor) else create_dummy_image_tensor()

        ensure_dataset_context(dataset, context_id)
        dataset_output = copy.deepcopy(dataset)
        config_output = build_editor_config_from_dataset(dataset_output)

        return io.NodeOutput(
            primary_image,
            image_list,
            names,
            creation_dates,
            image_count,
            selected_image_tensor,
            selected_index,
            selected_name,
            metadata_list,
            dataset_output,
            config_output,
        )
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadAndEditImages": LF_LoadAndEditImages,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadAndEditImages": "Load and edit images",
}
# endregion
