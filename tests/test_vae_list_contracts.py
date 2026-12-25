"""Mixed-resolution list/batch contracts for the LF VAE wrappers."""

from __future__ import annotations

import pytest
import torch

from modules.nodes.latent.vae_decode import LF_VAEDecode
from modules.nodes.latent.vae_encode import LF_VAEEncode
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node


class IdentityVAE:
    def __init__(self) -> None:
        self.encode_shapes: list[tuple[int, ...]] = []
        self.decode_shapes: list[tuple[int, ...]] = []

    def encode(self, image: torch.Tensor) -> torch.Tensor:
        self.encode_shapes.append(tuple(image.shape))
        return image.permute(0, 3, 1, 2).contiguous()

    def decode(self, latent: torch.Tensor) -> torch.Tensor:
        self.decode_shapes.append(tuple(latent.shape))
        return latent[:, :3].permute(0, 2, 3, 1).contiguous()


def test_vae_encode_and_decode_keep_mixed_resolution_items_losslessly(heard) -> None:
    vae = IdentityVAE()
    first = torch.full((1, 4, 6, 3), 0.2)
    second = torch.full((1, 3, 5, 3), 0.8)

    latent_batch, latent_list = run_node(LF_VAEEncode, pixels=[[first], second], vae=[vae], node_id=[["encode-node"]])

    assert latent_batch["samples"].shape == (1, 3, 4, 6)
    assert [tuple(item["samples"].shape) for item in latent_list] == [
        (1, 3, 4, 6),
        (1, 3, 3, 5),
    ]
    assert [float(item["samples"][0, 0, 0, 0]) for item in latent_list] == pytest.approx([
        0.2,
        0.8,
    ])

    image_batch, image_list = run_node(LF_VAEDecode, samples=[latent_list], vae=[vae], node_id=[["decode-node"]])

    assert image_batch.shape == (1, 4, 6, 3)
    assert [tuple(image.shape) for image in image_list] == [
        (1, 4, 6, 3),
        (1, 3, 5, 3),
    ]
    assert torch.equal(image_list[0], first)
    assert torch.equal(image_list[1], second)
    assert [(event, payload["node"]) for event, payload in heard] == [
        ("lf-vaeencode", "encode-node"),
        ("lf-vaeencode", "encode-node"),
        ("lf-vaedecode", "decode-node"),
        ("lf-vaedecode", "decode-node"),
    ]


def test_vae_wrappers_preserve_coherent_batch_calls(heard) -> None:
    vae = IdentityVAE()
    coherent = torch.stack(
        (
            torch.full((4, 6, 3), 0.2),
            torch.full((4, 6, 3), 0.8),
        )
    )

    latent_batch, latent_list = run_node(LF_VAEEncode, pixels=[coherent], vae=[vae])

    assert vae.encode_shapes == [(2, 4, 6, 3)]
    assert latent_batch["samples"].shape == (2, 3, 4, 6)
    assert len(latent_list) == 2

    image_batch, image_list = run_node(LF_VAEDecode, samples=[latent_batch], vae=[vae])

    assert vae.decode_shapes == [(2, 3, 4, 6)]
    assert image_batch.shape == (2, 4, 6, 3)
    assert len(image_list) == 2
    torch.testing.assert_close(image_batch, coherent)


def test_vae_decode_flattens_temporal_frames_without_reordering(heard) -> None:
    class TemporalVAE:
        def __init__(self) -> None:
            self.decode_shapes: list[tuple[int, ...]] = []

        def decode(self, latent: torch.Tensor) -> torch.Tensor:
            self.decode_shapes.append(tuple(latent.shape))
            batches = []
            for batch_index in range(int(latent.shape[0])):
                batches.append(
                    torch.stack(
                        (
                            torch.full((3, 4, 3), batch_index * 10 + 1.0),
                            torch.full((3, 4, 3), batch_index * 10 + 2.0),
                        )
                    )
                )
            return torch.stack(batches)

    vae = TemporalVAE()
    latent = {"samples": torch.zeros((2, 4, 3, 4))}

    image_batch, image_list = run_node(LF_VAEDecode, samples=[latent], vae=[vae])

    assert vae.decode_shapes == [(2, 4, 3, 4)]
    assert image_batch.shape == (4, 3, 4, 3)
    assert len(image_list) == 4
    assert [float(image[0, 0, 0, 0]) for image in image_list] == [
        1.0,
        2.0,
        11.0,
        12.0,
    ]


def test_vae_encode_leaves_alpha_out_of_what_the_model_sees(heard) -> None:
    vae = IdentityVAE()

    latent, _ = run_node(LF_VAEEncode, pixels=[torch.rand(1, 4, 6, 4)], vae=[vae])

    assert vae.encode_shapes == [(1, 4, 6, 3)]
    assert latent["samples"].shape == (1, 3, 4, 6)


def compressing(spatial, temporal, direction: str) -> IdentityVAE:
    """A VAE that says how much it compresses, each way of saying it given as a function."""

    vae = IdentityVAE()
    for name, say in (("spacial", spatial), ("temporal", temporal)):
        if say is not None:
            setattr(vae, f"{name}_compression_{direction}", say)
    return vae


def fail() -> int:
    raise RuntimeError("this model cannot say")


# (spatial, temporal, what each adds to the log)
COMPRESSIONS = [
    pytest.param(lambda: 8, lambda: 4, ["- Spatial compression ({0}): `8`", "- Temporal compression ({0}): `4`"],
                 id="both"),
    pytest.param(lambda: 8, lambda: None, ["- Spatial compression ({0}): `8`"], id="spatial-only"),
    pytest.param(fail, lambda: 4, ["- Temporal compression ({0}): `4`"], id="spatial-fails"),
    pytest.param(lambda: 0, fail, ["- Spatial compression ({0}): `0`"], id="zero-and-a-failure"),
    pytest.param(8, None, [], id="not-callable"),
    pytest.param(None, None, [], id="silent"),
]


@pytest.mark.parametrize(("spatial", "temporal", "said"), COMPRESSIONS)
def test_vae_decode_tells_its_widget_what_it_did(heard, spatial, temporal, said) -> None:
    vae = compressing(spatial, temporal, "decode")
    latents = [{"samples": torch.zeros(2, 3, 4, 6), "batch_index": [0, 1]}, {"samples": torch.zeros(1, 3, 2, 2)}]

    run_node(LF_VAEDecode, samples=latents, vae=[vae], node_id=["9"])

    log = "\n".join([
        "## VAE Decode\n\n",
        "- Input latent keys: `['samples', 'batch_index']`",
        "- Primary compatible image batch: `2x4x6x3`",
        "- Per-item image shapes: `[(1, 4, 6, 3), (1, 2, 2, 3)]`",
        "- Completed decoding `3` sample(s).",
        *(line.format("decode") for line in said),
    ])
    assert heard == [
        ("lf-vaedecode", {"value": "## VAE Decode\n\n- Starting decode for `3` sample(s)…", "node": "9"}),
        ("lf-vaedecode", {"value": log, "node": "9"}),
    ]


@pytest.mark.parametrize(("spatial", "temporal", "said"), COMPRESSIONS)
def test_vae_encode_tells_its_widget_what_it_did(heard, spatial, temporal, said) -> None:
    vae = compressing(spatial, temporal, "encode")

    run_node(LF_VAEEncode, pixels=[torch.zeros(2, 4, 6, 3), torch.zeros(1, 2, 2, 3)], vae=[vae], node_id=["9"])

    log = "\n".join([
        "## VAE Encode\n\n",
        "- Input image count: `3`",
        "- Primary compatible latent batch: `2x3x4x6`",
        "- Per-item latent shapes: `[(1, 3, 4, 6), (1, 3, 2, 2)]`",
        "- Completed encoding `3` image(s).",
        *(line.format("encode") for line in said),
    ])
    assert heard == [
        ("lf-vaeencode", {"value": "## VAE Encode\n\n- Starting encode for `3` image(s)…", "node": "9"}),
        ("lf-vaeencode", {"value": log, "node": "9"}),
    ]


@pytest.mark.parametrize(("node", "given", "error", "words"), [
    pytest.param(LF_VAEDecode, {"samples": [{"samples": torch.zeros(1, 3, 2, 2)}], "vae": [None]}, RuntimeError,
                 "VAE is required for decoding.", id="decode-no-vae"),
    pytest.param(LF_VAEDecode, {"samples": [], "vae": [IdentityVAE()]}, ValueError, "Latent input is empty.",
                 id="decode-no-latent"),
    pytest.param(LF_VAEEncode, {"pixels": [torch.zeros(1, 2, 2, 3)], "vae": [None]}, RuntimeError,
                 "VAE is required for encoding.", id="encode-no-vae"),
    pytest.param(LF_VAEEncode, {"pixels": [], "vae": [IdentityVAE()]}, RuntimeError,
                 "No valid images provided for encoding.", id="encode-no-image"),
])
def test_a_vae_node_refuses_what_it_cannot_work_with(heard, node, given, error, words) -> None:
    with pytest.raises(error, match=words):
        run_node(node, **given)

    assert heard == []


@pytest.mark.parametrize(("node", "given"), [
    pytest.param(LF_VAEDecode, {"samples": [{"samples": torch.zeros(1, 3, 2, 2)}]}, id="decode"),
    pytest.param(LF_VAEEncode, {"pixels": [torch.zeros(1, 2, 2, 3)]}, id="encode"),
])
def test_a_vae_node_keeps_nothing_for_the_history(heard, node, given) -> None:
    """Its log goes to the page alone: the outputs are all the node returns, whatever else a graph links to it."""

    result = run_node(node, vae=[IdentityVAE()], older_input=["gone"], ui_widget=[{}], **given)

    assert isinstance(result, tuple) and len(result) == 2
