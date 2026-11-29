from __future__ import annotations

import logging
import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from PIL import Image

from modules.utils.helpers.detection import rmbg3


class Fibo2:
    """Stands in for Core's Fibo 2.0 model class, which the helper checks by name."""


class Fibo2Tokenizer:
    """Stands in for Core's Fibo 2.0 tokenizer class, which the helper checks by name."""


class _TextEncoder:
    def __init__(self, events):
        self.events = events
        self.tokenizer = Fibo2Tokenizer()

    def tokenize(self, text, images=()):
        return {"text": text, "images": list(images)}

    def encode_from_tokens_scheduled(self, tokens):
        shapes = [tuple(image.shape) for image in tokens["images"]]
        self.events.append(("encode", tokens["text"] == rmbg3.INSTRUCTION, shapes))
        return [[torch.zeros(1, 3, 8), {"tokens": tokens["text"][:12]}]]


class _Vae:
    latent_channels = 128

    def __init__(self, events, matte):
        self.events = events
        self.matte = matte

    def encode(self, pixels):
        self.events.append(("vae-encode", tuple(pixels.shape)))
        return torch.zeros(1, 128, pixels.shape[1] // 16, pixels.shape[2] // 16)

    def decode(self, latent):
        height, width = latent.shape[2] * 16, latent.shape[3] * 16
        self.events.append(("decode", (width, height)))
        red = self.matte(width, height)
        return torch.stack([red, torch.zeros_like(red), torch.ones_like(red)], dim=-1).unsqueeze(0)


def _model(events, channels=128):
    patcher = SimpleNamespace(model=Fibo2())
    patcher.get_model_object = lambda name: SimpleNamespace(latent_channels=channels)
    return patcher


@pytest.fixture
def host(monkeypatch):
    events = []

    def conditioning_set_values(conditioning, values, append=False):
        assert append is True
        out = []
        for tensor, extra in conditioning:
            extra = dict(extra)
            for key, value in values.items():
                extra[key] = extra.get(key, []) + value
            out.append([tensor, extra])
        return out

    def common_ksampler(model, seed, steps, cfg, sampler, scheduler, positive, negative, latent, denoise=1.0):
        references = positive[0][1]["reference_latents"]
        assert negative[0][1]["reference_latents"] == references
        assert negative[0][1]["tokens"] == ""
        events.append(("sample", (seed, steps, cfg, sampler, scheduler, denoise), tuple(latent["samples"].shape)))
        return ({"samples": torch.zeros_like(latent["samples"])},)

    helpers = types.ModuleType("node_helpers")
    helpers.conditioning_set_values = conditioning_set_values
    monkeypatch.setitem(sys.modules, "node_helpers", helpers)
    monkeypatch.setattr(sys.modules["nodes"], "common_ksampler", common_ksampler, raising=False)
    monkeypatch.setattr(
        sys.modules["comfy.model_management"], "intermediate_device", lambda: torch.device("cpu"), raising=False
    )
    return events


def _stripes(width, height):
    """A matte whose left half is opaque and right half clear, at any size."""
    red = torch.zeros(height, width)
    red[:, : width // 2] = 1.0
    return red


def test_matte_size_keeps_a_training_size_and_scales_any_other_to_a_megapixel():
    assert rmbg3.matte_size(832, 1216) == (832, 1216)
    assert rmbg3.matte_size(960, 960) == (1024, 1024)  # 12% under a megapixel: not a size Fibo 2.0 trained at
    assert rmbg3.matte_size(1024, 1024) == (1024, 1024)
    assert rmbg3.matte_size(100, 50) == (1456, 720)
    assert rmbg3.matte_size(2000, 2000) == (1024, 1024)
    assert rmbg3.matte_size(830, 1216) == (848, 1232)
    with pytest.raises(ValueError, match="0 x 5"):
        rmbg3.matte_size(0, 5)


def test_a_list_runs_in_phases_with_one_seed_and_returns_each_matte_at_its_own_size(host):
    vae = _Vae(host, _stripes)
    images = [Image.new("RGB", (832, 1216), (250, 250, 250)), Image.new("RGB", (100, 50), (10, 20, 30))]
    masks = rmbg3.rmbg3_masks(images, diffusion_model=_model(host), text_encoder=_TextEncoder(host), vae=vae)

    kinds = [event[0] for event in host]
    assert kinds == ["encode", "vae-encode", "encode", "vae-encode", "encode", "sample", "sample", "decode", "decode"]
    assert host[0] == ("encode", False, [])
    assert host[2] == ("encode", True, [(1, 1216, 832, 3)])
    assert host[4] == ("encode", True, [(1, 720, 1456, 3)])
    assert [event[1] for event in host if event[0] == "sample"] == [(42, 4, 1.0, "euler", "simple", 1.0)] * 2
    assert [event[2] for event in host if event[0] == "sample"] == [(1, 128, 76, 52), (1, 128, 45, 91)]

    assert [mask.mode for mask in masks] == ["L", "L"]
    assert [mask.size for mask in masks] == [(832, 1216), (100, 50)]
    first = np.asarray(masks[0])
    assert (first[:, :416] == 255).all() and (first[:, 416:] == 0).all()
    second = np.asarray(masks[1])
    assert (second[:, :45] == 255).all() and (second[:, 55:] == 0).all()


def test_its_log_line_names_the_devices_memory_in_use_not_torchs_own_peak(host, monkeypatch, caplog):
    # torch's allocator statistics miss weights a model manager keeps outside it (0.7 GB read against 19 GB in use)
    readings = iter([(20, 24), (5, 24), (6, 24), (10, 24)])  # GB free of 24: at the start and at each phase's end
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda *_: tuple(v * 2**30 for v in next(readings)))
    monkeypatch.setattr(torch.cuda, "reset_peak_memory_stats", lambda *_: None)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda *_: int(0.7 * 2**30))
    caplog.set_level(logging.INFO, logger=rmbg3.__name__)
    rmbg3.rmbg3_masks([Image.new("RGB", (64, 64))], diffusion_model=_model(host), text_encoder=_TextEncoder(host),
                      vae=_Vae(host, _stripes))
    line = caplog.records[-1].getMessage()
    assert "GPU memory in use 19.0 of 24.0 GB at most" in line, line
    assert "0.7 GB" not in line


def test_an_empty_list_loads_nothing(host):
    assert rmbg3.rmbg3_masks([], diffusion_model=_model(host), text_encoder=_TextEncoder(host),
                             vae=_Vae(host, _stripes)) == []
    assert host == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("model", "Fibo 2.0 model"),
        ("tokenizer", "type fibo2"),
        ("vae", "load flux2-vae"),
    ],
)
def test_models_that_are_not_rmbg3s_are_refused_by_name(host, change, message):
    model, text_encoder, vae = _model(host), _TextEncoder(host), _Vae(host, _stripes)
    if change == "model":
        model.model = object()
    elif change == "tokenizer":
        text_encoder.tokenizer = object()
    else:
        vae.latent_channels = 32
    with pytest.raises(ValueError, match=message):
        rmbg3.rmbg3_masks([Image.new("RGB", (64, 64))], diffusion_model=model, text_encoder=text_encoder, vae=vae)
    assert host == []


def test_a_decoded_matte_of_another_size_fails_loud(host):
    vae = _Vae(host, _stripes)
    vae.decode = lambda latent: torch.zeros(1, 32, 32, 3)
    with pytest.raises(RuntimeError, match="32 x 32 matte for a 832 x 1216 image"):
        rmbg3.rmbg3_masks([Image.new("RGB", (832, 1216))], diffusion_model=_model(host),
                          text_encoder=_TextEncoder(host), vae=vae)
