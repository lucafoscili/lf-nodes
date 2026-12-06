"""Run the Titanic transcribe specimen's settings through the real node offline, Whisper stood in for.

The live case asserts Whisper's transcript of the pinned lines in history; this proves offline that the bound folder
holds exactly the two pinned recordings, read in name order with their prosody, and that a transcript of the first
line reaches the named value the case asserts.
"""
import hashlib

import pytest

from modules.nodes.speech import speech_transcribe
from modules.tests.titanic_specimen import MANIFEST, ROOT, assert_named_values, case as manifest_case, generator
from modules.tests.titanic_specimen import open_fixtures, single, widgets
from modules.utils.helpers.speech import models

TRANSCRIBE = generator("transcribe")


@pytest.fixture(autouse=True)
def fixtures_readable(monkeypatch):
    open_fixtures(monkeypatch)


def test_the_pinned_recordings_are_the_manifests():
    pinned = {row["path"]: row["expectedSha256"] for row in MANIFEST["fixtures"]
              if row["path"].startswith(TRANSCRIBE.FOLDER + "/")}
    assert pinned == {f"{TRANSCRIBE.FOLDER}/{name}": hashlib.sha256((ROOT / TRANSCRIBE.FOLDER / name).read_bytes())
                      .hexdigest() for name in TRANSCRIBE.RECORDINGS}


def test_specimen_settings_produce_the_case_expectations(monkeypatch):
    case = manifest_case("model.speech-transcribe")
    assert case == TRANSCRIBE.CASE
    heard = []

    def whisper(recordings, **options):
        assert (options["repo"], options["revision"]) == TRANSCRIBE.RECOGNIZER
        heard.extend(waveform for waveform, _rate in recordings)
        return [TRANSCRIBE.LINE] + ["the second line"] * (len(heard) - 1), {"seconds": 0.1}

    monkeypatch.setattr(models, "transcribe_many", whisper)
    monkeypatch.setattr(speech_transcribe, "safe_send_sync", lambda *_args: None)
    controls = single(widgets(721))
    controls["dir"] = str(ROOT / controls["dir"])  # the binding Titanic makes at run time
    outputs = {"721": speech_transcribe.LF_SpeechTranscribe().on_exec(**controls)}
    receipt = outputs["721"]["result"][1]
    assert [each["file"] for each in receipt["recordings"]] == list(TRANSCRIBE.RECORDINGS)
    assert all(2 < each["seconds"] < 4 and each["prosody"]["voiced_fraction"] > 0.3 for each in receipt["recordings"])
    assert len(outputs["721"]["ui"]["lf_output"][0]["dataset"]["nodes"]) == case["expect"]["721"][
        "minimumLivePreviewCount"]
    assert_named_values(case, outputs)
