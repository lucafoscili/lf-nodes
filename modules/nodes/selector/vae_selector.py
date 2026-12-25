import comfy.sd
import comfy.utils
import folder_paths
import torch

from comfy_api.latest import io

from . import (
    CATEGORY,
    choice_input,
    filter_input,
    history_input,
    history_nodes,
    loaded_models,
    narrowed,
    picked,
    randomize_input,
    seed_input,
    tell_history,
)
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_list
from ...utils.helpers.logic import build_is_changed_tuple, normalize_list_to_value, register_selector_list
from ...utils.node import choice_output, lf_schema, ui_widget

# The tiny autoencoders ComfyUI offers beside its VAE files, each with the scale and shift of its latents.
_TAESD_LATENTS = {
    "taesd": (0.18215, 0.0),
    "taesdxl": (0.13025, 0.0),
    "taesd3": (1.5305, 0.0609),
    "taef1": (0.3611, 0.1159),
}

# region LF_VAESelector
class LF_VAESelector(io.ComfyNode):
    initial_list: list[str] = []
    _CACHE = loaded_models()

    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_VAESelector", "VAE selector", CATEGORY,
            inputs=[
                choice_input("vae", cls.initial_list, "VAE used to generate the image."),
                history_input(),
                randomize_input("Selects a VAE randomly."),
                filter_input("When randomization is active, this field can be used to filter VAE names. Supports wildcards (*)."),
                seed_input(),
                ui_widget(Input.LF_HISTORY),
            ],
            outputs=[
                choice_output("combo", cls.initial_list, tooltip="Combo list of VAEs."),
                io.String.Output(display_name="string", tooltip="Selected VAE item as a string."),
                io.Vae.Output(display_name="vae", tooltip="Loaded VAE model."),
            ],
        )

    @classmethod
    def execute(cls, vae, enable_history, randomize, filter, seed, ui_widget="{}", **_) -> io.NodeOutput:
        vae, enable_history, randomize, filter, seed = map(
            normalize_list_to_value, (vae, enable_history, randomize, filter, seed))
        nodes = history_nodes(ui_widget)

        if randomize:
            vae = picked(narrowed(get_comfy_list("vae"), filter), seed)

        vae_model = cls.load_vae(vae) if vae and vae != "None" else None
        tell_history(cls, vae, enable_history, nodes)

        return io.NodeOutput(vae, vae, vae_model)

    @classmethod
    def fingerprint_inputs(cls, vae, enable_history, randomize, filter, seed, **_):
        return build_is_changed_tuple(
            normalize_list_to_value(randomize),
            normalize_list_to_value(seed),
            normalize_list_to_value(filter),
            normalize_list_to_value(vae),
            normalize_list_to_value(enable_history),
        )

    @classmethod
    def load_vae(cls, name: str):
        if name in _TAESD_LATENTS:
            key, read = ("taesd-obj", name), lambda: cls.load_taesd(name)
        else:
            path = folder_paths.get_full_path_or_raise("vae", name)
            key, read = ("vae-obj", path), lambda: comfy.utils.load_torch_file(path)

        def build():
            model = comfy.sd.VAE(sd=read())
            model.throw_exception_if_invalid()
            return model

        return cls._CACHE.get_or_set(key, build)

    @staticmethod
    def load_taesd(name):
        sd = {}
        approx_vaes = folder_paths.get_filename_list("vae_approx")

        encoder = next(filter(lambda a: a.startswith("{}_encoder.".format(name)), approx_vaes))
        decoder = next(filter(lambda a: a.startswith("{}_decoder.".format(name)), approx_vaes))

        enc = comfy.utils.load_torch_file(folder_paths.get_full_path_or_raise("vae_approx", encoder))
        for k in enc:
            sd["taesd_encoder.{}".format(k)] = enc[k]

        dec = comfy.utils.load_torch_file(folder_paths.get_full_path_or_raise("vae_approx", decoder))
        for k in dec:
            sd["taesd_decoder.{}".format(k)] = dec[k]

        scale, shift = _TAESD_LATENTS[name]
        sd["vae_scale"] = torch.tensor(scale)
        sd["vae_shift"] = torch.tensor(shift)
        return sd
# endregion

_VAE_SELECTOR_LIST = register_selector_list(
    LF_VAESelector,
    lambda: get_comfy_list("vae"),
)

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_VAESelector": LF_VAESelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_VAESelector": "VAE selector",
}
# endregion
