"""Create Mask with stand-ins for what it wants: a CLIPSeg processor and model, and a Stable Diffusion CLIP."""

from types import SimpleNamespace

import pytest
import torch

from modules.nodes.image.create_mask import LF_CreateMask
from modules.tests.page import compared, heard  # noqa: F401
from modules.tests.run_node import run_node
from modules.utils.helpers.ui import generated_preview

# The probability of each column of the model's answer: about .002, .007, .018 and .953.
LOGITS = torch.tensor([-6.0, -5.0, -4.0, 3.0]).expand(4, 4)


@pytest.fixture
def saved(monkeypatch) -> list[torch.Tensor]:
    """The pictures the compare widget is given, unwritten: the n-th is at ``preview-n``."""

    pictures: list[torch.Tensor] = []

    def save(picture, **_):
        pictures.append(picture)
        return SimpleNamespace(url=f"preview-{len(pictures)}")

    monkeypatch.setattr(generated_preview, "cache_generated_preview", save)
    return pictures


class Processor:
    """CLIPSeg's processor: pixel values alone, or the words and the pixels, ready for the model."""

    def __init__(self):
        self.asked = []

    def __call__(self, *, images, return_tensors, text=None):
        self.asked.append((text, images.size, return_tensors))
        pixels = torch.zeros(1, 3, 4, 4)
        if text is None:
            return SimpleNamespace(pixel_values=pixels)
        return {"pixel_values": pixels, "input_ids": torch.tensor([[7, 8]])}


class Segmenter:
    """CLIPSeg's model: the same logits whatever it is asked."""

    def __init__(self, logits: torch.Tensor):
        self.logits, self.asked, self.evaluating = logits, [], False

    def eval(self):
        self.evaluating = True

    def parameters(self):
        yield torch.zeros(1)

    def __call__(self, **inputs):
        self.asked.append(inputs)
        return SimpleNamespace(logits=self.logits)


class TextEncoder:
    def forward(self, input_ids):
        return (torch.zeros(*input_ids.shape, 2),)

    def __call__(self, input_ids):
        return self.forward(input_ids)


class Tokenizer:
    model_max_length = 3

    def __call__(self, prompt, *, max_length, **_):
        self.prompt = prompt
        return {"input_ids": torch.arange(max_length)[None], "attention_mask": torch.ones(1, max_length)}


def columns(mask: torch.Tensor) -> list[int]:
    """Which quarters of the width a mask holds, every row of it alike."""

    assert torch.equal(mask, mask[:, :1].expand_as(mask))
    assert set(mask.unique().tolist()) <= {0.0, 1.0}
    return [quarter for quarter in range(4) if mask[0, 0, quarter * mask.shape[-1] // 4] == 1.0]


def run(**inputs):
    given = {"processor": Processor(), "model": Segmenter(LOGITS[None, None]), "image": torch.zeros(1, 8, 8, 3),
             "prompt": "a cat", "threshold_mode": "fixed", **inputs}
    return run_node(LF_CreateMask, node_id="7", **given)


def test_gives_a_mask_for_each_picture_and_shows_each_beside_it(heard, saved) -> None:
    processor, model = Processor(), Segmenter(LOGITS[None, None])
    first, second = torch.full((1, 8, 8, 3), 0.25), torch.full((1, 4, 12, 3), 0.75)

    given = run(processor=processor, model=model, image=[first, second], threshold=0.01)

    mask, mask_list, image, image_list = given["result"]
    assert model.evaluating
    assert processor.asked == [("a cat", (8, 8), "pt"), ("a cat", (12, 4), "pt")]
    assert [sorted(asked) for asked in model.asked] == [["input_ids", "pixel_values"]] * 2
    # The batch outputs hold the first size alone, the lists every picture at its own.
    assert [tuple(one.shape) for one in mask_list] == [(1, 8, 8), (1, 4, 12)]
    assert [tuple(one.shape) for one in image_list] == [(1, 8, 8, 3), (1, 4, 12, 3)]
    assert torch.equal(mask, mask_list[0]) and torch.equal(image, image_list[0])
    assert [columns(one) for one in mask_list] == [[2, 3]] * 2
    # What comes out of the image outputs is the mask as a picture, not the picture that came in.
    for one, picture in zip(mask_list, image_list):
        assert torch.equal(picture, one[..., None].expand(*one.shape, 3))

    payload = {"dataset": {"nodes": compared(2)}}
    assert given["ui"] == {"lf_output": [payload]}
    assert heard == [("lf-createmask", {**payload, "node": "7"})]
    for index, (before, after) in enumerate(zip([first, second], image_list)):
        assert torch.equal(saved[2 * index], before)
        assert torch.equal(saved[2 * index + 1], after)


@pytest.mark.parametrize("settings, held", [
    ({"threshold_mode": "fixed"}, [3]),  # 0.5 where nothing is said
    ({"threshold_mode": "fixed", "threshold": 0.01}, [2, 3]),
    ({"threshold_mode": "fixed", "threshold": [0.005]}, [1, 2, 3]),  # a link may bring a setting in a list
    ({"threshold_mode": "relative"}, [3]),  # half the highest where nothing is said
    ({"threshold_mode": "relative", "relative_scale": 0.015}, [2, 3]),
    # Otsu puts its cut in the middle of the lower half's last bin, so that half's highest column passes too.
    ({"threshold_mode": "otsu", "threshold": 0.9}, [2, 3]),
    ({"threshold_mode": ["relative"], "relative_scale": [0.0]}, [0, 1, 2, 3]),
])
def test_each_way_to_the_threshold(heard, saved, settings, held) -> None:
    assert columns(run(**settings)["result"][0]) == held


def test_reads_a_model_that_answers_without_a_channel(heard, saved) -> None:
    given = run(model=Segmenter(LOGITS[None]), image=torch.zeros(2, 8, 8, 3))

    mask, mask_list, image, image_list = given["result"]
    assert mask.shape == (2, 8, 8) and image.shape == (2, 8, 8, 3)
    assert len(mask_list) == len(image_list) == 2
    assert columns(mask[1:]) == [3]


def test_a_stable_diffusion_clip_reads_the_words_instead_of_the_processor(heard, saved) -> None:
    processor, model, tokenizer = Processor(), Segmenter(LOGITS[None, None]), Tokenizer()
    clip = SimpleNamespace(text_encoder=TextEncoder(), tokenizer=tokenizer)

    run(processor=processor, model=model, clip=clip, prompt=["a dog"])

    assert processor.asked == [(None, (8, 8), "pt")]
    assert tokenizer.prompt == "a dog"
    [asked] = model.asked
    assert sorted(asked) == ["attention_mask", "input_ids", "pixel_values"]
    # The model is handed the CLIP's token ids, not its embeddings.
    assert torch.equal(asked["input_ids"], torch.arange(3)[None])
