"""The Speech nodes' contracts, with the models replaced: schemas, the modes they take, what they refuse, and the
receipts they return. Synthetic tones stand in for speech; no weights or GPU."""

from __future__ import annotations

import math
import sys
import time
from contextlib import nullcontext

import numpy as np
import pytest
import torch

import folder_paths

from modules.nodes.speech import speech_match, speech_transcribe, voice_clone_speech, voice_convert
from modules.tests.page import heard  # noqa: F401  (fixture)
from modules.tests.path_roots import open_root
from modules.tests.run_node import run_node
from modules.utils.allowed_path import PathOutsideRoots
from modules.utils.helpers.ui import generated_preview
from modules.utils.helpers.speech import models, prosody
from modules.utils.helpers.speech.text import word_error_rate, words


@pytest.fixture(autouse=True)
def preview_root(monkeypatch, tmp_path):
    monkeypatch.setattr(generated_preview, "preview_cache_base", lambda: str(tmp_path / "input"))
    open_root(monkeypatch, tmp_path)  # the recordings a test writes are in a folder lf_nodes_roots.txt lists


def positional(node, names):
    """``node`` run with its first inputs given in the order of ``names``."""
    return lambda *values, **others: run_node(node, **dict(zip(names.split(), values)), **others)


clone = positional(voice_clone_speech.LF_VoiceCloneSpeech,
                   "text model revision language seed num_step guidance_scale speed")
convert_voice = positional(voice_convert.LF_VoiceConvert, "source_audio target_audio model revision")
match = positional(speech_match.LF_SpeechMatch,
                   "audio reference_audio expected_text language speaker_model speaker_revision asr_model asr_revision")
hear = positional(speech_transcribe.LF_SpeechTranscribe, "dir subdir language with_prosody asr_model asr_revision")


def tone(seconds=1.0, rate=16000, channels=1, batch=1):
    samples = torch.arange(int(seconds * rate), dtype=torch.float32)
    wave = 0.1 * torch.sin(2 * math.pi * 220 * samples / rate)
    return {"waveform": wave.repeat(batch, channels, 1), "sample_rate": rate}


def test_schemas_are_published_api():
    clone = voice_clone_speech.LF_VoiceCloneSpeech
    assert list(clone.INPUT_TYPES()["required"]) == [
        "text", "model", "revision", "language", "seed", "num_step", "guidance_scale", "speed"]
    assert list(clone.INPUT_TYPES()["optional"]) == [
        "reference_audio", "reference_text", "voice_design", "t_shift", "ui_widget"]
    assert (clone.RETURN_TYPES, clone.RETURN_NAMES) == (["AUDIO", "JSON"], ["audio", "receipt"])
    convert = voice_convert.LF_VoiceConvert
    assert list(convert.INPUT_TYPES()["required"]) == ["source_audio", "target_audio", "model", "revision"]
    assert list(convert.INPUT_TYPES()["optional"]) == ["ui_widget"]
    assert (convert.RETURN_TYPES, convert.RETURN_NAMES) == (["AUDIO", "JSON"], ["audio", "receipt"])
    match = speech_match.LF_SpeechMatch
    assert list(match.INPUT_TYPES()["required"]) == [
        "audio", "reference_audio", "expected_text", "language", "speaker_model", "speaker_revision", "asr_model",
        "asr_revision"]
    assert match.RETURN_NAMES == ["speaker_similarity", "transcript", "word_error_rate", "receipt"]
    assert list(match.INPUT_TYPES()["optional"]) == ["ui_widget"]
    for node in (clone, convert, match):
        assert not getattr(node, "INPUT_IS_LIST", False)
        assert len(node.RETURN_TYPES) == len(node.OUTPUT_TOOLTIPS)


@pytest.fixture
def spoken(monkeypatch):
    calls = []

    def speak(text, **options):
        calls.append((text, options))
        return np.full(2400, 0.05, dtype=np.float32), 24000, {"load_seconds": 1.0, "run_seconds": 0.5}

    monkeypatch.setattr(models, "omnivoice_speak", speak)
    return calls


def test_clone_reads_the_reference_and_its_transcript(spoken):
    out = clone("Say this.", "k2-fsa/OmniVoice", "abc123", "English", 7, 32, 2.0, 0.0,
                reference_audio=tone(2.0, channels=2), reference_text="What the clip says.", node_id="5")
    audio, receipt = out["result"]
    preview = out["ui"]["lf_output"][0]["audio"]
    assert len(preview) == 1 and preview[0]["type"] == "input" and preview[0]["label"] == "Say this."
    assert audio["waveform"].shape == (1, 1, 2400) and audio["sample_rate"] == 24000
    text, options = spoken[0]
    assert text == "Say this." and options["reference_text"] == "What the clip says." and options["design"] == ""
    reference, rate = options["reference"]
    assert reference.ndim == 1 and rate == 16000
    assert receipt["mode"] == "clone" and receipt["revision"] == "abc123" and receipt["seed"] == 7
    assert receipt["reference_seconds"] == 2.0 and receipt["seconds"] == 0.1 and receipt["speed"] is None
    assert options["t_shift"] == receipt["t_shift"] == 0.1, "the model's own default when none is given"


def test_clone_decodes_on_the_shift_asked_and_says_so(spoken):
    _, receipt = clone("Say this.", "k2-fsa/OmniVoice", "abc123", "English", 7, 32, 2.0, 0.0,
                       reference_audio=tone(), reference_text="Clip.", t_shift=0.5)["result"]
    assert spoken[0][1]["t_shift"] == receipt["t_shift"] == 0.5


def test_design_needs_no_reference(spoken):
    _, receipt = clone("Say this.", "k2-fsa/OmniVoice", "abc123", "", 0, 16, 1.5, 1.1,
                       voice_design="female, low pitch")["result"]
    assert receipt["mode"] == "design" and receipt["voice_design"] == "female, low pitch"
    assert receipt["language"] is None and spoken[0][1]["reference"] is None


@pytest.mark.parametrize("change, message", [
    (dict(text="  "), "nothing to say"),
    (dict(revision=""), "needs a revision"),
    (dict(model="someone/else"), "is not one of"),
    (dict(reference_text=""), "transcript"),
    (dict(voice_design="female"), "not both"),
    (dict(reference_audio=None), "or a voice design"),
    (dict(reference_audio=tone(batch=2)), "join them"),
    (dict(t_shift=0.0), "t_shift"),
])
def test_clone_refuses_what_it_cannot_honour(spoken, change, message):
    inputs = dict(text="Say this.", model="k2-fsa/OmniVoice", revision="abc123", language="English", seed=0,
                  num_step=32, guidance_scale=2.0, speed=0.0, reference_audio=tone(), reference_text="Clip.")
    inputs.update(change)
    with pytest.raises(ValueError, match=message):
        run_node(voice_clone_speech.LF_VoiceCloneSpeech, **inputs)
    assert not spoken


def test_convert_keeps_the_source_and_reads_the_target(monkeypatch):
    seen = {}

    def convert(source, source_rate, target, target_rate, *, revision):
        seen.update(source=source.shape, target=target.shape, rates=(source_rate, target_rate), revision=revision)
        return torch.full((4800,), 0.02), 24000, {"load_seconds": 2.0, "run_seconds": 0.3,
                                                  "target_seconds_read": 3.0, "watermark": "perth-implicit"}

    monkeypatch.setattr(models, "chatterbox_convert", convert)
    out = convert_voice(tone(1.0), tone(3.0, rate=22050), "ResembleAI/chatterbox", "def456")
    audio, receipt = out["result"]
    assert out["ui"]["lf_output"][0]["audio"][0]["type"] == "input"
    assert seen == dict(source=(16000,), target=(66150,), rates=(16000, 22050), revision="def456")
    assert audio["waveform"].shape == (1, 1, 4800)
    assert receipt["source_seconds"] == 1.0 and receipt["target_seconds"] == 3.0 and receipt["seconds"] == 0.2
    assert receipt["watermark"] == "perth-implicit"


def test_match_measures_voice_and_words(monkeypatch):
    monkeypatch.setattr(models, "speaker_similarity", lambda *args, **kwargs: (0.8123, {"seconds": 0.4}))
    monkeypatch.setattr(models, "transcribe", lambda *args, **kwargs: ("Anna, you're late.", {"seconds": 0.9}))
    out = match(
        tone(), tone(2.0), "Anna, you are late!", "english", "microsoft/wavlm-base-plus-sv", "r1",
        "openai/whisper-large-v3-turbo", "r2")
    similarity, transcript, error_rate, receipt = out["result"]
    lines = [node["value"] for node in out["ui"]["lf_output"][0]["dataset"]["nodes"]]
    assert lines[:3] == ["Speaker similarity: 0.8123", "Word error rate: 0.500", "Heard: Anna, you're late."]
    assert any(line.startswith("Pitch median: 2") and line.endswith(" Hz") for line in lines)
    assert (similarity, transcript) == (0.8123, "Anna, you're late.")
    assert error_rate == 0.5  # "you're" for "you are": one substitution, one deletion of four words
    assert receipt["speaker_revision"] == "r1" and receipt["asr_revision"] == "r2" and receipt["reference_seconds"] == 2.0
    assert receipt["prosody"]["pitch_median_hz"] == pytest.approx(220, abs=3), "the recording's own delivery"


def pitched(*parts, rate=16000):
    """Tones played one after another: (seconds, hertz, amplitude) each; hertz 0 is silence."""
    waves = []
    for length, hertz, amplitude in parts:
        samples = torch.arange(int(length * rate), dtype=torch.float32)
        waves.append(amplitude * torch.sin(2 * math.pi * hertz * samples / rate) if hertz else 0 * samples)
    return torch.cat(waves), rate


def test_prosody_reads_pitch_and_loudness_from_voiced_frames():
    steady = prosody.prosody(*pitched((1.0, 220, 0.3)))
    assert steady["pitch_median_hz"] == pytest.approx(220, abs=3)
    assert steady["pitch_range_semitones"] < 0.5 and steady["voiced_fraction"] > 0.8
    octave = prosody.prosody(*pitched((0.6, 220, 0.3), (0.6, 440, 0.3)))
    assert octave["pitch_range_semitones"] == pytest.approx(12, abs=1)
    assert octave["pitch_spread_semitones"] == pytest.approx(6, abs=1)
    softer = prosody.prosody(*pitched((0.6, 220, 0.3), (0.6, 220, 0.03)))
    assert softer["energy_range_db"] == pytest.approx(20, abs=3) and softer["pitch_range_semitones"] < 0.5
    paused = prosody.prosody(*pitched((0.5, 220, 0.3), (0.5, 0, 0), (0.5, 220, 0.3)))
    assert paused["voiced_fraction"] == pytest.approx(2 / 3, abs=0.1), "a pause is not voiced"
    assert paused["energy_range_db"] < 6, "silence is not a quiet syllable (frames astride an edge read 3 to 6 dB down)"


def test_prosody_of_a_recording_without_voice_names_no_pitch():
    silent = prosody.prosody(*pitched((1.0, 0, 0)))
    assert silent["voiced_fraction"] == 0 and silent["pitch_median_hz"] is None
    assert silent["pitch_range_semitones"] is None and silent["energy_range_db"] is None


def gliding(rate=16000):
    """A voice-like line: a glide with vibrato, an octave leap, noise between and a hard stop: what moves pyin's states
    far, and back to silence."""
    rng = np.random.default_rng(5)
    time = np.arange(int(1.5 * rate)) / rate
    hertz = np.where(time < 0.7, 150 + 60 * time + 6 * np.sin(2 * np.pi * 5 * time), 420.0)
    voice = 0.3 * np.sin(2 * np.pi * np.cumsum(hertz) / rate) * (time < 1.2)
    return (voice + 0.01 * rng.standard_normal(time.size)).astype(np.float32)


@pytest.mark.parametrize("samples", [gliding(), pitched((0.6, 220, 0.3), (0.6, 440, 0.3))[0].numpy()],
                         ids=["gliding voice", "clean octave"])
def test_prosody_decodes_pyin_through_the_sparse_viterbi_to_librosas_own_path(monkeypatch, samples):
    """8 December 2026: librosa's dense decode of pyin's 870 states took nine tenths of a
    reading, 71 of the 85 minutes 2,237 lines took. pyin decodes through the core's sparse one, to the same path."""
    librosa = prosody.require()
    from modules.utils.core import viterbi

    dense = librosa.sequence.viterbi
    decode, calls = viterbi.decode, []
    monkeypatch.setattr(viterbi, "decode", lambda *args: calls.append((args, decode(*args))) or calls[-1][1])
    pitch, voiced = prosody._pitch(librosa, samples)
    assert len(calls) == 1, "pyin decoded through the core's sparse Viterbi"
    assert librosa.sequence.viterbi is dense, "librosa's own decode is back once read"
    (log_prob, log_trans, log_init), path = calls[0]
    own_path, _ = librosa.sequence._viterbi(log_prob, log_trans, log_init)
    assert np.array_equal(path, own_path), "every state, the unvoiced pitch bins too"
    own_pitch, own_voiced, _ = librosa.pyin(samples, fmin=prosody.LOWEST_HZ, fmax=prosody.HIGHEST_HZ,
                                            sr=prosody.RATE, frame_length=prosody.FRAME, hop_length=prosody.HOP)
    assert np.array_equal(voiced, own_voiced) and np.array_equal(pitch, own_pitch, equal_nan=True)


def test_prosody_warns_when_librosas_pyin_no_longer_decodes_through_its_viterbi(monkeypatch, caplog):
    """A librosa whose pyin decodes elsewhere still reads, at its own pace, and says so."""
    librosa = prosody.require()
    frames = 12
    monkeypatch.setattr(librosa, "pyin", lambda *_args, **_kwargs: (np.full(frames, 220.0), np.ones(frames, bool),
                                                                     np.ones(frames)))
    with caplog.at_level("WARNING", logger=prosody.__name__):
        reading = prosody.prosody(*pitched((0.1, 220, 0.3)))
    assert reading["pitch_median_hz"] == 220.0
    assert "no longer decodes through librosa.sequence.viterbi" in caplog.text


def test_prosody_leaves_another_threads_decode_to_librosa(monkeypatch):
    """While a reading lends librosa its decode, another thread's call is librosa's own, checks and all."""
    import threading

    librosa = prosody.require()
    seen = {}

    def pyin(*_args, **_kwargs):
        other = threading.Thread(target=lambda: seen.update(
            states=librosa.sequence.viterbi(np.full((2, 3), 0.5), np.array([[1.0, 0.0], [0.0, 1.0]]))))
        other.start(), other.join()
        frames = 12
        return np.full(frames, 220.0), np.ones(frames, bool), np.ones(frames)

    monkeypatch.setattr(librosa, "pyin", pyin)
    prosody.prosody(*pitched((0.1, 220, 0.3)))
    assert seen["states"].dtype == np.uint16, "librosa's own decode answered the other thread"


def test_match_without_librosa_refuses_before_any_model_runs(monkeypatch):
    ran = []
    monkeypatch.setattr(models, "speaker_similarity", lambda *args, **kwargs: ran.append("speaker"))
    monkeypatch.setattr(models, "transcribe", lambda *args, **kwargs: ran.append("asr"))
    monkeypatch.setitem(sys.modules, "librosa", None)  # its import fails, as where it is not installed
    with pytest.raises(RuntimeError, match="librosa"):
        match(tone(), tone(), "Say this.", "english", "microsoft/wavlm-base-plus-sv", "r1",
              "openai/whisper-large-v3-turbo", "r2")
    assert ran == [], "no model loads for a measure it cannot finish"


def test_match_refuses_an_empty_text():
    with pytest.raises(ValueError, match="no text"):
        match(tone(), tone(), " ", "english", "microsoft/wavlm-base-plus-sv", "r1",
              "openai/whisper-large-v3-turbo", "r2")


def test_words_and_error_rate():
    assert words("It’s  DONE, isn't it?") == ["it's", "done", "isn't", "it"]
    assert word_error_rate("Follow the river.", "follow the river") == 0.0
    assert word_error_rate("Follow the river.", "follow river now") == round(2 / 3, 4)
    with pytest.raises(ValueError, match="no words"):
        word_error_rate("...", "anything")


def test_every_model_has_its_room_and_a_load_that_leaves_weights_out_is_refused() -> None:
    families = {**models.SPEAKERS, **models.CONVERTERS, **models.SPEAKER_ENCODERS, **models.RECOGNIZERS}
    assert set(families) == set(models._ROOM), "each model frees its room before it loads"

    class Report:
        def __init__(self, missing, unexpected=()):
            self.missing_keys, self.unexpected_keys = list(missing), list(unexpected)

    models.loaded_whole(Report(["tokenizer.window"]), models.S3GEN_BUILT, "a/converter")
    with pytest.raises(RuntimeError, match="missing \\['flow.decoder'\\]"):
        models.loaded_whole(Report(["tokenizer.window", "flow.decoder"]), models.S3GEN_BUILT, "a/converter")
    with pytest.raises(RuntimeError, match="unexpected"):
        models.loaded_whole(Report([], ["extra"]), models.S3GEN_BUILT, "a/converter")


def test_a_run_lets_go_of_a_model_caught_in_a_cycle(monkeypatch) -> None:
    """A model whose modules refer back to each other (as WavLM's do) outlives `del` until the garbage collector
    runs; the GPU's cache is emptied after the run, so the run collects first (17 November 2026: 54 measures left
    22 GB of a 24 GB card allocated and the next run out of memory)."""
    import gc
    import weakref

    from comfy import model_management

    emptied = []
    for name, value in dict(get_torch_device=lambda: torch.device("cpu"), free_memory=lambda *args: None,
                            minimum_inference_memory=lambda: 0,
                            soft_empty_cache=lambda: emptied.append(gone() is None)).items():
        monkeypatch.setattr(model_management, name, value, raising=False)

    class Model:
        pass

    gc.disable()
    try:
        with models.running("microsoft/wavlm-base-plus-sv"):
            model = Model()
            model.me = model
            gone = weakref.ref(model)
            del model
        assert emptied == [True], "the run let go of its model before emptying the cache"
    finally:
        gc.enable()


def test_a_run_clears_the_method_caches_that_keep_its_model() -> None:
    """A method cached with functools.lru_cache keeps every instance it was called on, so a model whose class (or a
    class it derives from) caches a method outlives the run (17 November 2026: transformers 5.10's Higgs audio
    tokenizer caches `_get_conv1d_layers` on its base class, and each OmniVoice line kept 0.75 GB of the GPU)."""
    import functools
    import gc
    import weakref

    class Base(torch.nn.Module):
        @functools.lru_cache
        def layers(self, module):
            return [module]

    class Tokenizer(Base):
        pass

    class Model(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.tokenizer = Tokenizer()

    model = Model()
    model.tokenizer.layers(model.tokenizer)
    gone = weakref.ref(model.tokenizer)
    models.let_go(model)
    del model
    gc.collect()
    assert gone() is None, "the cache let go of the model's tokenizer"


def write_tone(path, seconds, hertz, rate=16000):
    import soundfile

    samples = np.arange(int(seconds * rate), dtype=np.float32)
    soundfile.write(str(path), 0.3 * np.sin(2 * math.pi * hertz * samples / rate), rate)


def test_transcribe_reads_a_folder_with_one_model_load(monkeypatch, tmp_path):
    transcribe = speech_transcribe.LF_SpeechTranscribe
    assert list(transcribe.INPUT_TYPES()["required"]) == [
        "dir", "subdir", "language", "with_prosody", "asr_model", "asr_revision"]
    assert transcribe.RETURN_NAMES == ["transcripts", "receipt"]
    assert len(transcribe.RETURN_TYPES) == len(transcribe.OUTPUT_TOOLTIPS)
    write_tone(tmp_path / "b.wav", 1.0, 220)
    write_tone(tmp_path / "a.wav", 0.5, 330)
    (tmp_path / "notes.txt").write_text("not a recording")
    (tmp_path / "deeper").mkdir()
    write_tone(tmp_path / "deeper" / "c.wav", 0.5, 220)
    loads = []

    def many(recordings, **options):
        loads.append(options)
        return [f"line {index}" for index, _ in enumerate(recordings)], {"seconds": 1.5}

    monkeypatch.setattr(models, "transcribe_many", many)
    out = hear(str(tmp_path), False, "english", True, "openai/whisper-large-v3-turbo", "r2")
    text, receipt = out["result"]
    assert len(loads) == 1 and loads[0]["revision"] == "r2" and loads[0]["language"] == "english"
    assert [each["file"] for each in receipt["recordings"]] == ["a.wav", "b.wav"], "name order, its folder alone"
    assert text.splitlines() == ["line 0", "line 1"] and receipt["recordings"][1]["seconds"] == 1.0
    assert receipt["recordings"][1]["prosody"]["pitch_median_hz"] == pytest.approx(220, abs=3)
    deep = hear(str(tmp_path), True, "", False, "openai/whisper-large-v3-turbo", "r2")
    assert [each["file"] for each in deep["result"][1]["recordings"]] == ["a.wav", "b.wav", "deeper/c.wav"]
    assert deep["result"][1]["recordings"][0]["prosody"] is None and deep["result"][1]["language"] is None


def test_transcribe_refuses_a_folder_it_cannot_read(tmp_path):
    with pytest.raises(ValueError, match="needs a revision"):
        hear(str(tmp_path), False, "english", False, "openai/whisper-large-v3-turbo", " ")
    with pytest.raises(ValueError, match="is not a folder"):
        hear("relative/folder", False, "english", False, "openai/whisper-large-v3-turbo", "r2")
    with pytest.raises(ValueError, match="holds no recording"):
        hear(str(tmp_path), False, "english", False, "openai/whisper-large-v3-turbo", "r2")


def test_transcribe_reads_only_inside_the_roots_and_a_relative_dir_from_input(monkeypatch, tmp_path,
                                                                            tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    write_tone(outside / "a.wav", 0.5, 220)
    monkeypatch.setattr(models, "transcribe_many", lambda recordings, **_: (["line" for _ in recordings], {"seconds": 1}))
    with pytest.raises(PathOutsideRoots, match=r"^dir: .*lf_nodes_roots"):
        hear(str(outside), False, "english", False, "openai/whisper-large-v3-turbo", "r2")
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(tmp_path / "input"))
    (tmp_path / "input" / "takes").mkdir(parents=True)
    write_tone(tmp_path / "input" / "takes" / "a.wav", 0.5, 220)
    receipt = hear("takes", False, "english", False, "openai/whisper-large-v3-turbo", "r2")["result"][1]
    assert receipt["dir"] == str((tmp_path / "input" / "takes").resolve()) and len(receipt["recordings"]) == 1


class Interrupted(BaseException):
    """ComfyUI's interrupt, raised as model_management raises it: past any `except Exception`."""


@pytest.fixture
def comfy_run(monkeypatch):
    """ComfyUI's side of a node's run: the progress bars it is given, the steps each takes, and an interrupt asked
    once `stop_after` checks have passed."""
    from types import SimpleNamespace

    from comfy import model_management, utils

    run = SimpleNamespace(bars=[], checks=0, stop_after=None)

    class Bar:
        def __init__(self, total, node_id=None):
            self.total, self.steps = total, 0
            run.bars.append(self)

        def update(self, value):
            self.steps += value

    def check():
        run.checks += 1
        if run.stop_after is not None and run.checks > run.stop_after:
            raise Interrupted()

    monkeypatch.setattr(utils, "ProgressBar", Bar, raising=False)
    monkeypatch.setattr(model_management, "throw_exception_if_processing_interrupted", check, raising=False)
    return run


def three_recordings(folder):
    for name, hertz in (("a.wav", 220), ("b.wav", 330), ("c.wav", 440)):
        write_tone(folder / name, 0.5, hertz)


def test_transcribe_steps_its_progress_bar_per_recording(monkeypatch, tmp_path, comfy_run):
    """4 December 2026: 2,237 recordings ran 85 minutes with no bar; a step per recording heard, and another per
    recording's prosody read, the slower half."""
    three_recordings(tmp_path)
    seen = []

    def many(recordings, **_options):
        heard = []
        for _ in recordings:
            seen.append(comfy_run.bars[0].steps)
            heard.append("line")
        return heard, {"seconds": 0.1}

    monkeypatch.setattr(models, "transcribe_many", many)
    hear(str(tmp_path), False, "english", True, "openai/whisper-large-v3-turbo", "r2")
    assert [(bar.total, bar.steps) for bar in comfy_run.bars] == [(6, 6)], "heard and read, three each"
    assert seen == [0, 1, 2], "each recording is stepped once heard, before the next is read"
    hear(str(tmp_path), False, "english", False, "openai/whisper-large-v3-turbo", "r2")
    assert [(bar.total, bar.steps) for bar in comfy_run.bars][1:] == [(3, 3)], "heard alone"


@pytest.mark.parametrize("stop_after, heard_count, read_count", [(1, 1, 0), (4, 3, 1)])
def test_transcribe_stops_when_comfy_is_interrupted(monkeypatch, tmp_path, comfy_run, stop_after, heard_count,
                                                    read_count):
    """4 December 2026: an 85-minute run was deaf to ComfyUI's interrupt; it is heard before each recording, while
    Whisper hears them and while their prosody is collected, and an interrupted run stops the workers reading it."""
    three_recordings(tmp_path)
    heard, read, pools = [], [], []

    class Readings:
        def __init__(self, paths):
            self.paths, self.stopped = list(paths), False
            pools.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *_exception):
            self.stopped = True

        def __iter__(self):
            for _ in self.paths:
                read.append(1)
                yield {}

    def many(recordings, **_options):
        assert len(pools) == 1, "prosody is being read while Whisper hears"
        for _ in recordings:
            heard.append("line")
        return list(heard), {"seconds": 0.1}

    monkeypatch.setattr(models, "transcribe_many", many)
    monkeypatch.setattr(prosody, "readings", Readings)
    comfy_run.stop_after = stop_after
    with pytest.raises(Interrupted):
        hear(str(tmp_path), False, "english", True, "openai/whisper-large-v3-turbo", "r2")
    assert (len(heard), len(read)) == (heard_count, read_count)
    assert pools[0].stopped, "its workers stopped with the run"


def test_prosody_read_by_workers_is_the_reading_in_process(tmp_path):
    """14 December 2026: a folder's prosody is read in worker processes beside Whisper, each reading the one this
    process makes of the same file, bit for bit."""
    from modules.utils.helpers.speech.audio import read_file

    import soundfile

    three_recordings(tmp_path)
    soundfile.write(str(tmp_path / "glide.wav"), gliding(), 16000)
    stereo = np.repeat(np.interp(np.arange(72000) / 3, np.arange(24000), gliding()), 2).reshape(-1, 2)
    soundfile.write(str(tmp_path / "stereo.wav"), (stereo * [1.0, 0.5]).astype(np.float32), 48000)  # resampled
    files = sorted(tmp_path.glob("*.wav"))
    with prosody.readings(files) as readings:
        assert list(readings) == [prosody.prosody(*read_file(path)) for path in files]
    (tmp_path / "broken.wav").write_bytes(b"no recording")
    with prosody.readings([tmp_path / "broken.wav"]) as readings:
        with pytest.raises(RuntimeError, match=r"(?s)of_file\(.*broken\.wav.*\) raised in its worker"):
            list(readings)


@pytest.mark.parametrize("seconds, frames, long_form", [(5.0, 3000, False), (45.0, 4500, True)])
def test_whisper_hears_a_recording_past_thirty_seconds_whole(monkeypatch, seconds, frames, long_form):
    """5 December 2026, the 5.3.0 review: Whisper's feature extractor cut every recording at 30 seconds (its default
    truncation), so a 45-second line's transcript stopped at 30 with its receipt saying 45. A longer one goes whole,
    with its attention mask, through Whisper's long-form generation; a shorter one keeps the 30-second window."""
    transformers = pytest.importorskip("transformers")
    extractor = transformers.WhisperFeatureExtractor()
    seen = {}

    class Processor:
        feature_extractor = extractor

        def __call__(self, *args, **kwargs):
            return extractor(*args, **kwargs)

        @staticmethod
        def batch_decode(tokens, skip_special_tokens):
            return ["every word"]

    class Model:
        def to(self, *_args):
            return self

        def eval(self):
            return self

        def generate(self, features, **kwargs):
            seen["frames"] = features.shape[-1]
            seen["kwargs"] = kwargs
            return torch.zeros((1, 2), dtype=torch.long)

    monkeypatch.setattr(models, "snapshot", lambda *_args, **_kwargs: "whisper")
    monkeypatch.setattr(transformers.WhisperProcessor, "from_pretrained", lambda *_args, **_kwargs: Processor())
    monkeypatch.setattr(transformers.WhisperForConditionalGeneration, "from_pretrained",
                        lambda *_args, **_kwargs: Model())
    monkeypatch.setattr(models, "running", lambda _repo: nullcontext(torch.device("cpu")))
    clip = tone(seconds)
    heard, _timing = models.transcribe_many([(clip["waveform"][0], clip["sample_rate"])],
                                            repo="openai/whisper-large-v3-turbo", revision="r", language="english")
    assert heard == ["every word"]
    assert seen["frames"] == frames, "the whole recording reaches Whisper"
    assert seen["kwargs"].get("return_timestamps", False) is long_form
    assert ("attention_mask" in seen["kwargs"]) is long_form


def test_recordings_are_never_found_through_a_link_out_of_the_roots(monkeypatch, tmp_path, tmp_path_factory):
    from modules.tests.path_roots import link_folder

    outside = tmp_path_factory.mktemp("outside")
    write_tone(outside / "secret.wav", 0.5, 220)
    takes = tmp_path / "input" / "takes"
    takes.mkdir(parents=True)
    write_tone(takes / "a.wav", 0.5, 220)
    link_folder(takes / "out", outside)
    monkeypatch.setattr(folder_paths, "get_input_directory", lambda: str(tmp_path / "input"))

    _root, found = speech_transcribe.recordings_in("takes", True)

    assert [path.name for path in found] == ["a.wav"]


# A rip's recordings can carry any rate (one game's lines at 47,642 to 48,408 Hz): torchaudio's resampler builds one
# kernel row per phase of the reduced ratio, so a rate sharing no factor with the target's (47,919 to 16,000: 16,000
# rows of 47,957) took 5 s and 3 GB for a 0.7 s line, past every run's budget.
def test_a_rate_sharing_no_factor_with_the_target_resamples_quickly():
    from modules.utils.helpers.speech.audio import resampled

    line = torch.randn(int(0.7 * 47919), generator=torch.Generator().manual_seed(7))
    started = time.perf_counter()
    out = resampled(line, 47919, 16000)
    assert time.perf_counter() - started < 2  # 5 s through torchaudio's table; milliseconds evaluated per output
    assert out.shape == (math.ceil(16000 * line.shape[-1] / 47919),)


@pytest.mark.parametrize("rates", [(7919, 2400), (2400, 7919), (11027, 16000)])
def test_a_rate_sharing_no_factor_resamples_as_torchaudio_does(rates):
    import torchaudio

    from modules.utils.helpers.speech.audio import resampled

    orig, new = rates
    wave = torch.randn(2, 3, orig // 2, generator=torch.Generator().manual_seed(3), dtype=torch.float64)
    ours, theirs = resampled(wave, orig, new), torchaudio.functional.resample(wave, orig, new)
    assert ours.shape == theirs.shape and ours.dtype == theirs.dtype
    assert torch.allclose(ours, theirs, atol=1e-9)  # in float64: torchaudio's float32 kernel drifts by its phase
    assert resampled(wave.float(), orig, new).dtype == torch.float32


@pytest.mark.parametrize("rates", [(47919.5, 16000), (0, 16000), (47919, -1)])
def test_a_rate_that_is_no_positive_whole_number_is_refused(rates):
    from modules.utils.helpers.speech.audio import resampled

    with pytest.raises(ValueError, match="positive whole numbers"):
        resampled(torch.zeros(100), *rates)


@pytest.mark.parametrize("rates", [(48000, 16000), (44100, 16000), (22050, 24000), (16000, 48000)])
def test_a_common_rate_resamples_through_torchaudio_unchanged(rates):
    import torchaudio

    from modules.utils.helpers.speech.audio import resampled

    wave = torch.randn(rates[0], generator=torch.Generator().manual_seed(5))
    assert torch.equal(resampled(wave, *rates), torchaudio.functional.resample(wave, *rates))


# What each node gives, shows and sends the page, whole, with the models and the prosody stood in for.

def shown(event, out, node_id="9"):
    """The node's history, and the same payload as the one thing the page heard."""
    payload, = out["ui"]["lf_output"]
    assert out["ui"] == {"lf_output": [payload]}
    return payload, [(event, {**payload, "node": node_id})]


def test_clone_gives_and_shows_its_whole_receipt(spoken, heard):
    out = clone(" Say this. ", "k2-fsa/OmniVoice", " abc123 ", " English ", 7.0, "32", 2, 1.25,
                voice_design=" female ", t_shift=None, node_id="9")

    audio, receipt = out["result"]
    assert receipt == {
        "schema": "lf.voice_clone_speech.receipt.v1", "model": "k2-fsa/OmniVoice", "revision": "abc123",
        "mode": "design", "text": "Say this.", "language": "English", "seed": 7, "num_step": 32, "guidance_scale": 2.0,
        "speed": 1.25, "t_shift": 0.1, "reference_seconds": None, "voice_design": "female", "sample_rate": 24000,
        "seconds": 0.1, "load_seconds": 1.0, "run_seconds": 0.5,
    }
    assert spoken == [("Say this.", dict(revision="abc123", language="English", seed=7, num_step=32, guidance_scale=2.0,
                                         speed=1.25, reference=None, reference_text="", design="female", t_shift=0.1))]
    payload, events = shown("lf-voiceclonespeech", out)
    assert payload == {"audio": [generated_preview.cache_generated_audio(audio, label="Say this.")], "receipt": receipt}
    assert heard == events


def test_convert_gives_and_shows_its_whole_receipt(monkeypatch, heard):
    details = {"load_seconds": 2.0, "watermark": "perth-implicit"}
    monkeypatch.setattr(models, "chatterbox_convert", lambda *_args, **_kwargs: (torch.full((4800,), 0.02), 24000, details))

    out = convert_voice(tone(1.0), tone(3.0), "ResembleAI/chatterbox", "def456", node_id="9")

    audio, receipt = out["result"]
    assert audio["sample_rate"] == 24000 and torch.equal(audio["waveform"], torch.full((1, 1, 4800), 0.02))
    assert receipt == {
        "schema": "lf.voice_convert.receipt.v1", "model": "ResembleAI/chatterbox", "revision": "def456",
        "sample_rate": 24000, "source_seconds": 1.0, "target_seconds": 3.0, "seconds": 0.2, **details,
    }
    payload, events = shown("lf-voiceconvert", out)
    label = "Converted, 0.2 s"
    assert payload == {"audio": [generated_preview.cache_generated_audio(audio, label=label)], "receipt": receipt}
    assert heard == events


def test_match_gives_and_shows_its_whole_receipt(monkeypatch, heard):
    asked = []
    monkeypatch.setattr(models, "speaker_similarity",
                        lambda *_args, **options: asked.append(options) or (0.5, {"seconds": 0.4}))
    monkeypatch.setattr(models, "transcribe",
                        lambda *_args, **options: asked.append(options) or ("say this", {"seconds": 0.9}))
    reading = {"pitch_median_hz": 220.0, "pitch_range_semitones": 1.5, "pitch_spread_semitones": None,
               "energy_range_db": 3.0, "voiced_fraction": 0.75}
    monkeypatch.setattr(prosody, "require", lambda: None)
    monkeypatch.setattr(prosody, "prosody", lambda *_args: reading)

    out = match(tone(1.0), tone(2.0), " Say this. ", "  ", "microsoft/wavlm-base-plus-sv", "r1",
                "openai/whisper-large-v3-turbo", "r2", node_id="9")

    receipt = {
        "schema": "lf.speech_match.receipt.v1", "speaker_similarity": 0.5, "transcript": "say this",
        "expected_text": "Say this.", "word_error_rate": 0.0, "speaker_model": "microsoft/wavlm-base-plus-sv",
        "speaker_revision": "r1", "asr_model": "openai/whisper-large-v3-turbo", "asr_revision": "r2", "language": None,
        "seconds": 1.0, "reference_seconds": 2.0, "speaker_seconds": 0.4, "asr_seconds": 0.9, "prosody": reading,
    }
    assert out["result"] == (0.5, "say this", 0.0, receipt)
    assert asked == [{"repo": "microsoft/wavlm-base-plus-sv", "revision": "r1"},
                     {"repo": "openai/whisper-large-v3-turbo", "revision": "r2", "language": ""}]
    lines = ["Speaker similarity: 0.5000", "Word error rate: 0.000", "Heard: say this", "Pitch median: 220 Hz",
             "Pitch range: 1.5 semitones", "Pitch spread: none (too little voice)", "Loudness range: 3 dB",
             "Voiced share: 0.75"]
    payload, events = shown("lf-speechmatch", out)
    assert payload == {"receipt": receipt, "dataset": {"nodes": [
        {"id": str(index), "value": line} for index, line in enumerate(lines)]}}
    assert heard == events


def test_transcribe_gives_and_shows_its_whole_receipt(monkeypatch, heard, tmp_path):
    write_tone(tmp_path / "a.wav", 0.5, 220)
    write_tone(tmp_path / "b.wav", 1.0, 220)
    monkeypatch.setattr(models, "transcribe_many",
                        lambda recordings, **_: (["one", "two"][:len(list(recordings))], {"seconds": 1.5}))

    out = hear(str(tmp_path), False, " english ", False, "openai/whisper-large-v3-turbo", "r2", node_id="9")

    receipt = {
        "schema": "lf.speech_transcribe.receipt.v1", "dir": str(tmp_path.resolve()),
        "asr_model": "openai/whisper-large-v3-turbo", "asr_revision": "r2", "language": "english", "asr_seconds": 1.5,
        "recordings": [{"file": "a.wav", "seconds": 0.5, "transcript": "one", "prosody": None},
                       {"file": "b.wav", "seconds": 1.0, "transcript": "two", "prosody": None}],
    }
    assert out["result"] == ("one\ntwo", receipt)
    payload, events = shown("lf-speechtranscribe", out)
    assert payload == {"receipt": receipt, "dataset": {"nodes": [
        {"id": "0", "value": "a.wav: one"}, {"id": "1", "value": "b.wav: two"}]}}
    assert heard == events
