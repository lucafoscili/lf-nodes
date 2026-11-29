from types import SimpleNamespace

import numpy as np
import pytest
import torch
from PIL import Image

from modules.utils.filters import background_remover as filter_module
from modules.utils.helpers.detection import rmbg3

MODELS = {"diffusion_model": object(), "text_encoder": object(), "vae": object()}


@pytest.fixture
def backend(monkeypatch):
    calls = []

    def masks(images, **models):
        assert models == MODELS
        calls.append([image.size for image in images])
        return [Image.new("L", image.size, 200 if image.getpixel((0, 0))[0] > 100 else 50) for image in images]

    monkeypatch.setattr(rmbg3, "rmbg3_masks", masks)
    monkeypatch.setattr(filter_module, "get_rembg_session", lambda _: pytest.fail("RMBG-3.0 must not use rembg"))
    monkeypatch.setattr(filter_module, "cache_generated_preview", lambda _: SimpleNamespace(url="/view?type=input"))
    return calls


def test_a_list_is_matted_up_front_and_each_image_takes_its_own_matte(backend):
    images = [torch.full((1, 2, 3, 3), 0.9), torch.full((1, 4, 2, 3), 0.1)]
    with filter_module.background_removal_session("RMBG-3.0", images=images, **MODELS) as remover:
        assert backend == [[(3, 2), (2, 4)]]
        results = [
            filter_module.background_remover_effect(
                image, transparent_background=True, background_color="#000000", model_name="RMBG-3.0",
                remover=remover,
            )[1]
            for image in reversed(images)
        ]
    assert backend == [[(3, 2), (2, 4)]]
    assert [tuple(payload["mask_tensor"].shape) for payload in results] == [(1, 4, 2), (1, 2, 3)]
    assert results[0]["mask_tensor"].flatten().tolist() == pytest.approx([50 / 255] * 8)
    assert results[1]["mask_tensor"].flatten().tolist() == pytest.approx([200 / 255] * 6)
    assert results[1]["stats"]["model"] == "RMBG-3.0"


def test_an_image_not_given_up_front_is_matted_on_its_own_and_keeps_its_clear_pixels(backend):
    with filter_module.background_removal_session("RMBG-3.0", **MODELS) as remover:
        source = torch.tensor([[[[0.9, 0.9, 0.9, 0.0], [0.9, 0.9, 0.9, 1.0]]]])
        result = filter_module.apply_background_removal(
            source, transparent_background=True, background_color="#000000", model_name="RMBG-3.0", remover=remover,
        )
    assert backend == [[], [(2, 1)]]
    assert result.mask[0, 0].tolist() == pytest.approx([0.0, 200 / 255])


def test_rmbg3_without_its_models_names_the_missing_ones():
    with pytest.raises(ValueError, match="connect text_encoder, vae"):
        with filter_module.background_removal_session("RMBG-3.0", diffusion_model=object()):
            pass


@pytest.mark.parametrize("model", ["RMBG-2.0", "u2net"])
def test_models_given_to_another_backend_are_refused(model):
    with pytest.raises(ValueError, match=f"vae feed RMBG-3.0 alone, and the model is {model}"):
        with filter_module.background_removal_session(model, vae=object(), diffusion_model=None):
            pass


def test_an_unknown_model_input_is_refused():
    with pytest.raises(ValueError, match="takes no clip"):
        with filter_module.background_removal_session("RMBG-3.0", clip=object(), **MODELS):
            pass


def test_rmbg2_keeps_its_matte_path(monkeypatch):
    from contextlib import contextmanager

    from modules.utils.helpers.detection import rmbg2

    @contextmanager
    def session():
        yield lambda image: Image.new("L", image.size, 77)

    monkeypatch.setattr(rmbg2, "rmbg2_session", session)
    with filter_module.background_removal_session("RMBG-2.0", diffusion_model=None, text_encoder=None,
                                                  vae=None) as remover:
        cutout = remover(Image.new("RGB", (2, 2)))
    assert cutout.mode == "RGBA"
    assert np.asarray(cutout.getchannel("A")).tolist() == [[77, 77], [77, 77]]
