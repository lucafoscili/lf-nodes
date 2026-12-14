"""Comfy AUDIO values as the mono waveforms speech models read, and back."""

from __future__ import annotations

import math

import numpy as np
import torch

from ...audio import normalize_audio


def read_file(path) -> tuple[torch.Tensor, int]:
    """One recording file as a 1-D float32 waveform (its channels averaged) and its rate; refused when it holds no
    samples."""
    import soundfile

    samples, rate = soundfile.read(str(path), dtype="float32", always_2d=True)
    if samples.shape[0] == 0:
        raise ValueError(f"{path} holds no samples.")
    return torch.from_numpy(samples).mean(dim=1), rate


def mono(audio: dict, *, name: str = "audio") -> tuple[torch.Tensor, int]:
    """One AUDIO item as a 1-D float32 CPU waveform and its rate; a batch of more than one is refused, since a
    speech model reads one recording at a time."""
    try:
        waveform, sample_rate = normalize_audio(audio)
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from None
    if waveform.shape[0] != 1:
        raise ValueError(f"{name} holds {waveform.shape[0]} recordings; join them into one first.")
    return waveform[0].mean(dim=0), sample_rate


_LOWPASS_WIDTH, _ROLLOFF = 6, 0.99  # torchaudio's resample defaults (its Hann-windowed sinc)
_KERNEL_MOST = 1 << 22  # values in torchaudio's kernel past which each output's weights are evaluated instead
_OUTPUTS_AT_ONCE = 1 << 13


def resampled(waveform: torch.Tensor, sample_rate: int, target_rate: int) -> torch.Tensor:
    """`waveform` at `target_rate` (torchaudio's band-limited resampler); unchanged when the rates match.
    torchaudio builds one kernel row for each phase of the reduced ratio, so a rate sharing few factors with the
    target's (47,919 Hz to 16,000: 16,000 rows of 47,957 values, 3 GB and 5 s for a 0.7 s recording) has the same
    windowed sinc evaluated at each output's own position instead (`_sinc_resampled`), equal to its result."""
    if sample_rate == target_rate:
        return waveform
    if not (int(sample_rate) == sample_rate > 0 and int(target_rate) == target_rate > 0):
        raise ValueError(f"Sample rates must be positive whole numbers, not {sample_rate} and {target_rate}.")
    gcd = math.gcd(int(sample_rate), int(target_rate))
    orig, new = int(sample_rate) // gcd, int(target_rate) // gcd
    width = math.ceil(_LOWPASS_WIDTH * orig / (min(orig, new) * _ROLLOFF))
    if new * (2 * width + orig) > _KERNEL_MOST:
        return _sinc_resampled(waveform, orig, new)
    import torchaudio

    return torchaudio.functional.resample(waveform, orig_freq=sample_rate, new_freq=target_rate)


def _sinc_resampled(waveform: torch.Tensor, orig: int, new: int) -> torch.Tensor:
    """torchaudio's resample of `waveform` (its last axis) by the reduced ratio `new`/`orig`, its kernel's weights
    evaluated at each output's position in the input (k * orig / new), for the inputs its window reaches, a block of
    outputs at a time: its memory and time grow with the outputs, not with the ratio's phases."""
    if not waveform.is_floating_point():
        raise TypeError(f"Expected a floating point waveform, not {waveform.dtype}.")
    shape, length = waveform.shape, waveform.shape[-1]
    flat = waveform.reshape(-1, length)
    target = math.ceil(new * length / orig)
    scale = min(orig, new) * _ROLLOFF / orig  # the kernel's frequency, in cycles an input sample
    reach = _LOWPASS_WIDTH / scale  # the inputs either side of an output's position its window reaches
    taps = torch.arange(2 * math.ceil(reach) + 2, device=flat.device)
    out = flat.new_empty(flat.shape[0], target)
    for start in range(0, target, _OUTPUTS_AT_ONCE):
        at = torch.arange(start, min(start + _OUTPUTS_AT_ONCE, target), dtype=torch.float64, device=flat.device)
        at = at * orig / new
        reads = torch.floor(at - reach).long()[:, None] + taps
        t = ((reads - at[:, None]) * scale).clamp_(-_LOWPASS_WIDTH, _LOWPASS_WIDTH)
        window = torch.cos(t * math.pi / _LOWPASS_WIDTH / 2) ** 2
        t *= math.pi
        weights = (torch.where(t == 0, torch.ones_like(t), t.sin() / t) * window * scale).to(flat.dtype)
        inside = (reads >= 0) & (reads < length)
        samples = flat[:, reads.clamp(0, length - 1)] * inside
        out[:, start:start + at.shape[0]] = (samples * weights).sum(-1)
    return out.reshape(*shape[:-1], target)


def to_audio(waveform, sample_rate: int) -> dict:
    """A 1-D waveform (tensor or array) as a mono Comfy AUDIO value of one item."""
    if isinstance(waveform, np.ndarray):
        waveform = torch.from_numpy(np.ascontiguousarray(waveform))
    waveform = waveform.detach().to(device="cpu", dtype=torch.float32).reshape(-1)
    if waveform.numel() == 0:
        raise ValueError("The model returned no audio.")
    if not torch.isfinite(waveform).all().item():
        raise ValueError("The model returned audio with non-finite samples.")
    return {"waveform": waveform.reshape(1, 1, -1), "sample_rate": int(sample_rate)}


def seconds(waveform: torch.Tensor, sample_rate: int) -> float:
    return round(waveform.shape[-1] / sample_rate, 3)
