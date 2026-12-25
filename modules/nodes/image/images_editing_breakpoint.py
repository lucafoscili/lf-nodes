from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.comfy import get_current_client_id
from ...utils.helpers.editing import (
    EditingSession,
    apply_editor_config_to_dataset,
    build_editor_config_from_dataset,
    normalize_editor_image_entries,
)
from ...utils.helpers.logic import (
    normalize_conditioning,
    normalize_input_image,
    normalize_json_input,
    normalize_list_to_value,
    normalize_output_image,
)
from ...utils.helpers.temp_cache import TempFileCache
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_ImagesEditingBreakpoint
class LF_ImagesEditingBreakpoint(io.ComfyNode):
    _temp_caches: dict[str, TempFileCache] = {}  # one for each node of a graph: what its last run left goes at its next

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_ImagesEditingBreakpoint", "Images editing breakpoint", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Batch of images."),
                io.Model.Input("model", optional=True, tooltip="Optional diffusion model reused by inpaint edits."),
                io.Clip.Input("clip", optional=True, tooltip="Optional CLIP encoder reused by inpaint edits."),
                io.Vae.Input("vae", optional=True, tooltip="Optional VAE reused by inpaint edits."),
                io.Conditioning.Input("positive_conditioning", optional=True,
                                      tooltip="Optional positive conditioning to reuse during inpaint edits."),
                io.Conditioning.Input("negative_conditioning", optional=True,
                                      tooltip="Optional negative conditioning to reuse during inpaint edits."),
                io.Custom(Input.TAGGER).Input("wd14_tagger", optional=True,
                                              tooltip="Optional WD14 tagger (HF or ONNX) reused by inpaint edits."),
                JSON.Input("config", optional=True,
                           tooltip="Optional image editor configuration JSON (navigation/defaults/selection)."),
                ui_widget(Input.LF_IMAGE_EDITOR),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Edited image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of edited image tensors.", is_output_list=True),
                io.Image.Output(display_name="orig_image", tooltip="Original image tensor."),
                io.Image.Output(display_name="orig_image_list", tooltip="List of original image tensors.",
                                is_output_list=True),
                JSON.Output(display_name="config",
                            tooltip="Image editor configuration JSON (navigation/defaults/selection)."),
            ],
        )

    @classmethod
    def execute(cls, image, model=None, clip=None, vae=None, positive_conditioning=None, negative_conditioning=None,
                wd14_tagger=None, config=None, ui_widget=None, **_) -> io.NodeOutput:
        node_id = cls.hidden.unique_id
        temp_cache = cls._temp_caches.setdefault(node_id, TempFileCache())
        temp_cache.cleanup()

        session = EditingSession(
            node_id=node_id,
            temp_cache=temp_cache,
            owner_client_id=get_current_client_id(),
        )

        model_value = normalize_list_to_value(model)
        clip_value = normalize_list_to_value(clip)
        vae_value = normalize_list_to_value(vae)

        positive_conditioning_value = normalize_conditioning(positive_conditioning)
        negative_conditioning_value = normalize_conditioning(negative_conditioning)

        wd14_tagger_value = normalize_list_to_value(wd14_tagger)

        try:
            config_value = normalize_json_input(config) if config is not None else None
        except TypeError:
            config_value = None

        try:
            ui_state_value = normalize_json_input(ui_widget) if ui_widget is not None else None
        except TypeError:
            ui_state_value = None

        if config_value is None and isinstance(ui_state_value, dict):
            config_value = build_editor_config_from_dataset(ui_state_value)

        image = normalize_input_image(image)
        if isinstance(config_value, dict) and "image_entries" in config_value:
            normalize_editor_image_entries(config_value["image_entries"], len(image))

        dataset = session.build_dataset(image, filename_prefix="edit_breakpoint")

        if isinstance(config_value, dict):
            apply_editor_config_to_dataset(dataset, config_value)

        session.register_context(
            dataset,
            # It waits for its editor below, so its model filters run while the graph is held.
            holds_graph=True,
            model=model_value,
            clip=clip_value,
            vae=vae_value,
            positive_conditioning=positive_conditioning_value,
            negative_conditioning=negative_conditioning_value,
            wd14_tagger=wd14_tagger_value,
            node_event="imageseditingbreakpoint",
        )

        try:
            tell(cls, {"value": dataset.get("context_id")})
            dataset = session.wait_for_completion(dataset)
        except Exception:
            session.cleanup(dataset)
            raise

        batch_list, image_list = normalize_output_image(image)
        try:
            results = session.collect_results(dataset)
            edited_batch_list, edited_image_list = results.batch_list, results.image_list
            config_out = build_editor_config_from_dataset(dataset)
        finally:
            session.cleanup(dataset)

        return io.NodeOutput(edited_batch_list[0], edited_image_list, batch_list[0], image_list, config_out)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_ImagesEditingBreakpoint": LF_ImagesEditingBreakpoint,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_ImagesEditingBreakpoint": "Images editing breakpoint",
}
# endregion
