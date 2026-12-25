"""A WD14 tagger's own weights run by PyTorch on a graphics card, behind the face of its ONNX file's session.

A graphics card needs a build of ONNX Runtime of its own; a tagger's repository also holds the same weights for timm
(``config.json`` and ``model.safetensors``). ``TorchSession`` takes the array the ONNX file takes and answers what it
answers. It runs in whole 32-bit floats: PyTorch lets a card shorten a convolution's (TF32) by default, which moves a
probability by up to 0.01, where without it the two backends agree to about 0.000002.
"""
import json
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import torch

__all__ = ["TorchSession", "torch_device"]


def torch_device(name: str) -> torch.device:
    """The card ``gpu:N`` names, as ComfyUI counts them. One that is not there raises: nothing else is run in its place."""
    kind, _, index = name.partition(":")
    if kind != "gpu" or not index.isdecimal():
        raise ValueError(f"device is cpu or gpu:N (gpu:0, gpu:1, ...), not {name!r}.")
    if int(index) >= torch.cuda.device_count():
        raise ValueError(f"device {name} is not there: PyTorch sees {torch.cuda.device_count()} CUDA device(s).")
    return torch.device("cuda", int(index))


@contextmanager
def _whole_floats():
    """No TF32 in convolutions or matrix products while the model runs; what was set stands again after."""
    matmul = torch.backends.cuda.matmul
    before, matmul.allow_tf32 = matmul.allow_tf32, False
    try:
        with torch.backends.cudnn.flags(enabled=True, allow_tf32=False):
            yield
    finally:
        matmul.allow_tf32 = before


class TorchSession:
    """What a tagger asks of an ``onnxruntime.InferenceSession``, answered by the timm weights at ``weights_path`` on
    ``device``: the input ``[N, H, W, 3]`` BGR 0-255, the output every tag's probability."""

    def __init__(self, config_path: str, weights_path: str, device: torch.device):
        import timm
        from safetensors.torch import load_file

        with open(config_path, "r", encoding="utf-8") as config_file:
            config = json.load(config_file)
        arguments = {**({"global_pool": config["global_pool"]} if "global_pool" in config else {}),
                     **config.get("model_args", {})}
        def build():
            return timm.create_model(config["architecture"], num_classes=config["num_classes"], **arguments)

        with torch.device("meta"):  # its shape alone: random first weights would cost seconds, then be thrown away
            model = build()
        if {name for name, _ in model.named_buffers()} - set(model.state_dict()):
            model = build()  # it works out tables no weights file holds
        model.load_state_dict(load_file(weights_path, device=str(device)), assign=True)
        self._model, self._device = model.eval().to(device, torch.float32), device
        described = config["pretrained_cfg"]
        self._mean, self._std = (torch.tensor(described[key], device=device).view(1, 3, 1, 1) for key in ("mean", "std"))
        height, width = described["input_size"][1:]
        self._input = SimpleNamespace(name="input", shape=["batch_size", height, width, 3])
        self._output = SimpleNamespace(name="output", shape=["batch_size", config["num_classes"]])

    def get_inputs(self) -> list:
        return [self._input]

    def get_outputs(self) -> list:
        return [self._output]

    def run(self, _output_names, feed: dict) -> list:
        array = np.ascontiguousarray(feed[self._input.name], dtype=np.float32)
        with torch.inference_mode(), torch.autocast(self._device.type, enabled=False), _whole_floats():
            pixels = torch.from_numpy(array).to(self._device).permute(0, 3, 1, 2) / 255
            return [self._model((pixels - self._mean) / self._std).sigmoid().cpu().numpy()]
