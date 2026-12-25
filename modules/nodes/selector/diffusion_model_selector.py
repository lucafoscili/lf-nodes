import comfy.sd
import folder_paths
import torch

from comfy_api.latest import io

from . import (
    CATEGORY,
    choice_input,
    chosen,
    civitai_input,
    filter_input,
    loaded_models,
    ModelSelector,
    narrowed,
    picked,
    randomize_input,
    seed_input,
)
from ...utils.constants import Input, WEIGHT_DTYPE_COMBO
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import (
    build_is_changed_tuple,
    make_model_cache_key,
    normalize_list_to_value,
    register_selector_list,
)
from ...utils.node import choice_output, lf_schema, ui_widget

# region LF_DiffusionModelSelector
class LF_DiffusionModelSelector(ModelSelector, io.ComfyNode):
    initial_list: list[str] = []
    _CACHE = loaded_models()

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_DiffusionModelSelector", "Diffusion model selector", CATEGORY,
            inputs=[
                choice_input("diffusion_model", cls.initial_list,
                             "Diffusion model used to generate the image ('unet' folder)."),
                civitai_input(),
                randomize_input("Selects a checkpoint randomly from your checkpoints directory."),
                filter_input("When randomization is active, this field can be used to filter checkpoint file names. Supports wildcards (*)"),
                seed_input(),
                io.Combo.Input("weight_dtype", options=WEIGHT_DTYPE_COMBO, default="default",
                               tooltip="Weight data type for the diffusion model. 'default' will use the default data type for the model, while the others will force a specific data type."),
                ui_widget(Input.LF_CARD),
            ],
            outputs=[
                choice_output("combo", cls.initial_list, tooltip="Combo list of diffusion models."),
                io.String.Output(display_name="string", tooltip="Selected diffusion model item as a string."),
                io.String.Output(display_name="path", tooltip="Path to the selected diffusion model."),
                io.Image.Output(display_name="image", tooltip="Cover image of the selected diffusion model."),
                io.Model.Output(display_name="model", tooltip="Loaded diffusion model."),
            ],
        )

    @classmethod
    def execute(cls, diffusion_model, get_civitai_info, randomize, filter, seed, weight_dtype="default",
                **_) -> io.NodeOutput:
        diffusion_model, get_civitai_info, randomize, filter, seed, weight_dtype = map(
            normalize_list_to_value, (diffusion_model, get_civitai_info, randomize, filter, seed, weight_dtype))
        node_id = cls.hidden.unique_id
        diffusion_model = chosen(diffusion_model)

        if randomize:
            models = narrowed(get_comfy_list("unet"), filter)
            if not models:
                raise ValueError(
                    f"Diffusion model selector (node {node_id}): randomize is on, "
                    "but the 'unet' (diffusion_models) folder has no models."
                )
            diffusion_model = picked(models, seed)

        if not diffusion_model:
            raise ValueError(
                f"Diffusion model selector (node {node_id}): no diffusion model was selected "
                "(it received 'None'). Pick a model in the node, or turn on randomize."
            )

        model = cls.load_model(diffusion_model, weight_dtype)
        metadata = cls.show_card("diffusion_model", diffusion_model, "unet", get_civitai_info)

        return io.NodeOutput(
            diffusion_model,
            metadata.get("model_name") or diffusion_model,
            metadata.get("model_path"),
            metadata.get("model_cover"),
            model,
        )

    @classmethod
    def load_model(cls, name: str, weight_dtype: str):
        """The model from ComfyUI's folder for it, else from that folder's older name, else None."""

        options = {}
        if weight_dtype == "fp8_e4m3fn":
            options["dtype"] = torch.float8_e4m3fn
        elif weight_dtype == "fp8_e4m3fn_fast":
            options["dtype"] = torch.float8_e4m3fn
            options["fp8_optimizations"] = True
        elif weight_dtype == "fp8_e5m2":
            options["dtype"] = torch.float8_e5m2

        def load(folder: str):
            path = folder_paths.get_full_path_or_raise(folder, name)
            key = make_model_cache_key(
                path,
                dtype=options.get("dtype"),
                fp8_opt=options.get("fp8_optimizations", False),
            )
            return cls._CACHE.get_or_set(key, lambda: comfy.sd.load_diffusion_model(path, model_options=options))

        try:
            return load("diffusion_models")
        except Exception:
            try:
                return load("unet")
            except Exception as e:
                print(f"Failed to load diffusion model {name}: {e}")
                return None

    @classmethod
    def keeps_saved_card(cls, metadata: dict) -> bool:
        return False  # unlike its siblings, it asks CivitAI beside a saved card too

    @classmethod
    def fingerprint_inputs(cls, diffusion_model, get_civitai_info, randomize, filter, seed, weight_dtype, **_):
        return build_is_changed_tuple(
            normalize_list_to_value(randomize),
            normalize_list_to_value(seed),
            normalize_list_to_value(filter),
            normalize_list_to_value(diffusion_model),
            normalize_list_to_value(weight_dtype),
            normalize_list_to_value(get_civitai_info),
        )
# endregion

_DIFFUSION_MODEL_SELECTOR_LIST = register_selector_list(
    LF_DiffusionModelSelector,
    lambda: get_comfy_list("unet"),
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_DiffusionModelSelector": LF_DiffusionModelSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_DiffusionModelSelector": "Diffusion model selector",
}
# endregion
