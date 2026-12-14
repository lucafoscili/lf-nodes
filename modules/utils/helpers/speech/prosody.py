"""How a recording moves: its pitch and loudness over the frames where a voice sounds.

Pitch is librosa's probabilistic YIN, read every 10 ms; a frame counts when YIN calls it voiced and it is within
`LOUD_DB` of the recording's loudest frame, so breaths, room tone and silence never pass for a quiet syllable. Ranges
are the 5th to 95th percentile, so one stray frame does not set them. librosa is imported only here, when a recording
is read.

pyin's hidden Markov model weighs 870 pitch and voicing states against one another every 10 ms, and librosa's dense
Viterbi decode of it took nine tenths of a reading: 71 of the 85 minutes 2,237 lines (5.7 hours of speech) took on 4
December 2026. Its moves reach 41 pitch bins at most, so pyin decodes here through the core's sparse ``decode``, which
finds the dense decode's very path (the same lines in 18 minutes, every reading as before); `_pitch` lends it to
librosa for the call, and logs a warning when librosa's pyin no longer decodes through it (its reading then at librosa's
own pace).

pyin still holds Python's lock for most of a reading (its per-frame candidate search, half its time now, and the
decode's steps), so a thread would not read beside Whisper: `readings` reads a folder's recordings in worker processes
of their own (the core's ``workers``), from the moment it starts, while the caller's Whisper hears them on the GPU.
"""

from __future__ import annotations

import logging
import threading

import numpy as np
import torch

from ...core import viterbi, workers

RATE = 16000
HOP = 160  # 10 ms
FRAME = 1024  # 64 ms: two periods of the lowest pitch read
LOWEST_HZ, HIGHEST_HZ = 65.0, 800.0
LOUD_DB = 40.0
FEWEST_FRAMES = 5  # voiced frames below which no pitch is read
# Worker processes reading a folder's prosody: 160 spoken lines read in 36.6 s by one, 11.5 by four, 10.4 by eight
# (their start-up, torch's and librosa's imports, a few seconds of it), every reading identical (14 December 2026)
READERS = 4
_LENT = threading.Lock()  # one pyin at a time holds librosa's decode swapped
_LOG = logging.getLogger(__name__)


def _span(values: np.ndarray) -> float:
    return round(float(np.percentile(values, 95) - np.percentile(values, 5)), 2)


def require():
    """librosa, which reading a recording's pitch needs; refused, naming it, where it is not installed (before a caller
    runs its models for a reading it could not finish)."""
    try:
        import librosa
    except ImportError as error:
        raise RuntimeError("Reading a recording's pitch needs the librosa package in ComfyUI's environment.") from error
    return librosa


def _pitch(librosa, samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """pyin's pitch and voiced flags of `samples`, its states decoded by the core's sparse Viterbi in place of
    librosa's dense one (the same path, the same log-likelihoods as librosa's ``sequence.viterbi`` makes of them).
    Another thread's decode meanwhile, or one asking its log-likelihood, is librosa's own. Where librosa's pyin no
    longer decodes through ``librosa.sequence.viterbi``, its own reading stands and a warning names librosa's version."""
    sequence = librosa.sequence
    dense = sequence.viterbi
    reader = threading.get_ident()
    decoded = []

    def sparse(prob, transition, *, p_init=None, return_logp=False):
        if return_logp or threading.get_ident() != reader:
            return dense(prob, transition, p_init=p_init, return_logp=return_logp)
        epsilon = librosa.util.tiny(prob)
        states, steps = prob.shape[-2:]
        if p_init is None:
            p_init = np.full(states, 1.0 / states)
        log_trans, log_init = np.log(transition + epsilon), np.log(p_init + epsilon)
        paths = [viterbi.decode(each.T, log_trans, log_init)
                 for each in np.log(prob + epsilon).reshape(-1, states, steps)]
        decoded.append(len(paths))
        return np.stack(paths).reshape(prob.shape[:-2] + (steps,))

    with _LENT:
        sequence.viterbi = sparse
        try:
            pitch, voiced, _ = librosa.pyin(samples, fmin=LOWEST_HZ, fmax=HIGHEST_HZ, sr=RATE, frame_length=FRAME,
                                            hop_length=HOP)
        finally:
            sequence.viterbi = dense
    if not decoded:
        _LOG.warning("librosa %s's pyin no longer decodes through librosa.sequence.viterbi, so its pitch was read at its "
                     "own dense pace, several times slower: prosody._pitch needs its new seam.", librosa.__version__)
    return pitch, voiced


def prosody(waveform: torch.Tensor, rate: int) -> dict:
    """The pitch (its median in hertz, its range and spread in semitones about that median) and the loudness range (in
    decibels) of `waveform`'s voiced frames, and the share of its frames that are voiced. A recording with fewer than
    `FEWEST_FRAMES` voiced frames names no pitch or loudness (None), and says so in its voiced share."""
    librosa = require()
    from .audio import resampled

    samples = resampled(waveform, rate, RATE).numpy().astype(np.float32)
    pitch, voiced = _pitch(librosa, samples)
    loudness = librosa.feature.rms(y=samples, frame_length=FRAME, hop_length=HOP)[0]
    frames = min(len(pitch), len(loudness))
    pitch, voiced, loudness = pitch[:frames], voiced[:frames], loudness[:frames]
    decibels = 20 * np.log10(np.maximum(loudness, 1e-10))
    sounding = voiced & np.isfinite(pitch) & (decibels > decibels.max() - LOUD_DB)
    reading = {"voiced_fraction": round(float(sounding.mean()), 3) if frames else 0.0, "frames": int(frames)}
    if sounding.sum() < FEWEST_FRAMES:
        return {**reading, "pitch_median_hz": None, "pitch_range_semitones": None, "pitch_spread_semitones": None,
                "energy_range_db": None}
    median = float(np.median(pitch[sounding]))
    semitones = 12 * np.log2(pitch[sounding] / median)
    return {**reading, "pitch_median_hz": round(median, 1), "pitch_range_semitones": _span(semitones),
            "pitch_spread_semitones": round(float(np.std(semitones)), 2),
            "energy_range_db": _span(decibels[sounding])}


def of_file(path: str) -> dict:
    """The prosody of the recording at `path` (a worker's call: `readings`)."""
    from .audio import read_file

    return prosody(*read_file(path))


def readings(paths) -> workers.Workers:
    """Each of `paths`' prosody, read by up to `READERS` worker processes from the moment the ``with`` block that holds
    it starts; iterated, each reading in the order of `paths`, waiting for those not yet read. Refused, naming it,
    before any worker starts, where librosa is not installed."""
    require()
    return workers.Workers(of_file, [str(path) for path in paths], count=READERS)
