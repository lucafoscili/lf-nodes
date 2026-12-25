from __future__ import annotations

import pytest

from modules.nodes.configuration import civitai_metadata_setup
from modules.nodes.selector.checkpoint_selector import LF_CheckpointSelector
from modules.nodes.selector.diffusion_model_selector import LF_DiffusionModelSelector
from modules.nodes.selector.sampler_selector import LF_SamplerSelector
from modules.nodes.selector.scheduler_selector import LF_SchedulerSelector
from modules.nodes.selector.upscale_model_selector import LF_UpscaleModelSelector
from modules.nodes.selector.vae_selector import LF_VAESelector
from modules.tests.page import heard  # noqa: F401  (a fixture)
from modules.tests.run_node import run_node
from modules.utils.constants import Input


@pytest.mark.parametrize(
    ("name", "expected_options"),
    (
        ("checkpoint", civitai_metadata_setup.CHECKPOINT_VALUES),
        ("unet", civitai_metadata_setup.UNET_VALUES),
        ("vae", civitai_metadata_setup.VAE_VALUES),
        ("sampler", civitai_metadata_setup.SAMPLERS),
        ("scheduler", civitai_metadata_setup.SCHEDULERS),
        ("hires_upscaler", civitai_metadata_setup.UPSCALER_VALUES),
    ),
)
def test_optional_combos_publish_none_as_a_real_option(name: str, expected_options: list[str]) -> None:
    inputs = civitai_metadata_setup.LF_CivitAIMetadataSetup.INPUT_TYPES()["optional"]

    input_type, config = inputs[name]
    assert input_type == Input.COMBO
    assert config["default"] == "None"
    assert config["options"] == [
        "None",
        *(option for option in expected_options if option != "None"),
    ]


def test_combo_outputs_remain_legacy_lists_for_core_receiver_compatibility() -> None:
    output_types = civitai_metadata_setup.LF_CivitAIMetadataSetup.RETURN_TYPES

    assert output_types[1] is civitai_metadata_setup.CHECKPOINT_VALUES
    assert output_types[2] is civitai_metadata_setup.UNET_VALUES
    assert output_types[3] is civitai_metadata_setup.VAE_VALUES
    assert output_types[4] is civitai_metadata_setup.SAMPLERS
    assert output_types[5] is civitai_metadata_setup.SCHEDULERS
    assert output_types[17] is civitai_metadata_setup.UPSCALER_VALUES

    for selector in (
        LF_CheckpointSelector,
        LF_DiffusionModelSelector,
        LF_VAESelector,
        LF_SamplerSelector,
        LF_SchedulerSelector,
        LF_UpscaleModelSelector,
    ):
        assert isinstance(selector.RETURN_TYPES[0], list)


def test_consumers_accept_every_concrete_producer_option_list() -> None:
    inputs = civitai_metadata_setup.LF_CivitAIMetadataSetup.INPUT_TYPES()["optional"]
    pairs = (
        (LF_CheckpointSelector.RETURN_TYPES[0], "checkpoint"),
        (LF_DiffusionModelSelector.RETURN_TYPES[0], "unet"),
        (LF_VAESelector.RETURN_TYPES[0], "vae"),
        (LF_SamplerSelector.RETURN_TYPES[0], "sampler"),
        (LF_SchedulerSelector.RETURN_TYPES[0], "scheduler"),
        (LF_UpscaleModelSelector.RETURN_TYPES[0], "hires_upscaler"),
    )

    for producer_options, input_name in pairs:
        input_type, config = inputs[input_name]
        assert isinstance(producer_options, list)
        assert input_type == Input.COMBO
        assert config["options"] == [
            "None",
            *(option for option in producer_options if option != "None"),
        ]


def test_none_sentinels_do_not_trigger_hashes_or_resource_receipts(
    monkeypatch: pytest.MonkeyPatch,
    heard,
) -> None:
    monkeypatch.setattr(
        civitai_metadata_setup,
        "get_sha256",
        lambda _path: pytest.fail("None must not be hashed"),
    )

    result = run_node(
        civitai_metadata_setup.LF_CivitAIMetadataSetup,
        model_type="none",
        checkpoint="None",
        unet="None",
        vae="None",
        sampler="None",
        scheduler="None",
        embeddings="",
        lora_tags="",
        positive_prompt="",
        negative_prompt="",
        steps=30,
        denoising=1.0,
        clip_skip=-1,
        cfg=7.0,
        seed=0,
        width=1024,
        height=1024,
        hires_upscaler="None",
        hires_upscale=1.5,
    )

    assert "VAE hash: Unknown" in result[0]
    assert "Hires upscaler: Latent" in result[0]
    assert result[-1] == {"nodes": []}


@pytest.mark.parametrize(("model_type", "model", "folder"), (
    ("checkpoint", "ck.safetensors", "checkpoints"),
    ("unet", "un.safetensors", "unet"),
))
def test_the_chosen_resources_are_hashed_and_written_out(heard, monkeypatch, model_type, model, folder) -> None:
    monkeypatch.setattr(civitai_metadata_setup, "get_full_path_or_raise", lambda where, name: f"{where}/{name}")
    monkeypatch.setattr(civitai_metadata_setup, "get_sha256", lambda path: f"<{path}>")
    for name in ("get_embedding_hashes", "get_lora_hashes"):
        monkeypatch.setattr(civitai_metadata_setup, name, lambda text, _dataset: [f"{text}: hashed"])

    result = run_node(
        civitai_metadata_setup.LF_CivitAIMetadataSetup, node_id="3", model_type=model_type, checkpoint="ck.safetensors",
        unet="un.safetensors", vae="v.safetensors", sampler="euler", scheduler="karras", embeddings="embedding:e",
        lora_tags="<lora:l.safetensors:1.0>", positive_prompt="a cat", negative_prompt="", steps=20, denoising=0.0,
        clip_skip=-2, cfg=4.5, seed=0, width=64, height=32, hires_upscale=2.0, hires_upscaler="up.pth",
    )

    # a seed or a denoising of 0 is written as nothing, and the weights' extension is cut out wherever it stands
    text = (
        "e, a cat, <lora:l:1.0>\n"
        "Negative prompt: \n"
        "Steps: 20, Sampler: euler, Schedule type: karras, CFG scale: 4.5, Seed: , Size: 64x32, "
        "Denoising strength: , Clip skip: 2, VAE hash: <vae/v>, "
        f"Model hash: <{folder}/{model.removesuffix('.safetensors')}>, Model: {model.removesuffix('.safetensors')}, "
        "Hires upscale: 2.0, Hires upscaler: up.pth, "
        "Lora hashes: \"<lora:l:1.0>: hashed\", TI hashes: \"e: hashed\", Version: ComfyUI.LF Nodes"
    )
    chosen = ((folder, model), ("samplers", "euler"), ("schedulers", "karras"),
              ("upscale_models", "up.pth"), ("vaes", "v.safetensors"))
    assert result == (
        text, "ck.safetensors" if model_type == "checkpoint" else "None",
        "un.safetensors" if model_type == "unet" else "None", "v.safetensors", "euler", "karras", "embedding:e",
        "<lora:l.safetensors:1.0>", "embedding:e, a cat", "", 20, 0.0, -2, 4.5, 0, 64, 32, "up.pth", 2.0,
        {"nodes": [{"children": [{"id": value, "value": value}], "id": category} for category, value in chosen]},
    )
    assert heard == [("lf-civitaimetadatasetup", {"value": text, "node": "3"})]
