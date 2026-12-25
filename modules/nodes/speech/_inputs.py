"""Inputs the speech nodes share."""

from comfy_api.latest import io

from ...utils.helpers.speech import models

REVISION_TOOLTIP = "The model repository's commit, fetched once into the Hugging Face cache."


def pinned_model(name: str, revision_name: str, family: dict[str, str], tooltip: str,
                 revision_tooltip: str | None = None) -> list[io.Input]:
    """A dropdown of a family's models and the commit to fetch the chosen one at; the first model's are the defaults."""

    choices = list(family)
    return [io.Combo.Input(name, options=choices, default=choices[0], tooltip=tooltip),
            io.String.Input(revision_name, default=family[choices[0]], tooltip=revision_tooltip)]


def recognizer() -> list[io.Input]:
    return pinned_model("asr_model", "asr_revision", models.RECOGNIZERS, "The speech recognition model.")


def heard_language() -> io.Input:
    return io.String.Input("language", default="english",
                           tooltip="The language Whisper transcribes; empty lets it detect one.")
