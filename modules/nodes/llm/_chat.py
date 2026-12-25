"""What the nodes that ask an OpenAI-style chat endpoint share: inputs, the request, and sending it."""

import json
from typing import Any

from comfy_api.latest import io

from ...utils.allowed_url import endpoint_request
from ...utils.constants import INT_MAX
from ...utils.helpers.api import handle_response

_LENGTH_TOOLTIP = ("Limits the length of the generated text. Adjusting this value can help control the verbosity of the "
                   "output.")


def temperature_input(default: float) -> io.Input:
    return io.Float.Input("temperature", default=default, min=0.1, max=1.901, step=0.1, round=0.1,
                          tooltip="Controls the randomness of the generated text. Higher values make the output more "
                                  "random.")


def max_tokens_input(default: int, tooltip: str = _LENGTH_TOOLTIP) -> io.Input:
    return io.Int.Input("max_tokens", default=default, min=20, max=8000, step=10, tooltip=tooltip)


def prompt_input() -> io.Input:
    return io.String.Input("prompt", default="", multiline=True,
                           tooltip="The initial input or question that guides the generation process. Can be a single "
                                   "line or multiple lines of text.")


def seed_input() -> io.Input:
    return io.Int.Input("seed", default=42, min=0, max=INT_MAX,
                        tooltip="Determines the starting point for generating random numbers. Setting a specific seed "
                                "ensures reproducibility of results.")


def character_bio_input(*, optional: bool = False) -> io.Input:
    return io.String.Input("character_bio", optional=optional, default="", multiline=True,
                           tooltip="Biographical details of the character to be impersonated. Helps in shaping the tone "
                                   "and content of the generated text.")


def url_input(tooltip: str = "URL of the local endpoint where the request is sent.") -> io.Input:
    return io.String.Input("url", default="http://localhost:5001/v1/chat/completions", tooltip=tooltip)


def chat_request(temperature: float, max_tokens: int, seed: int, system: str, user: Any) -> dict:
    return {
        "temperature": temperature,
        "max_tokens": max_tokens,
        "seed": seed,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }


def send_chat(url: str, request: dict, what: str, **options: Any) -> tuple[Any, Any]:
    """The endpoint's response and the answer read from it.

    A failed request raises, naming ``what`` was asked: its status must never become a text, which could go on to be a
    picture's prompt.
    """

    response = endpoint_request("post", url, data=json.dumps(request), **options)
    status_code, method, message = handle_response(response, method="POST")
    if status_code != 200:
        raise ValueError(
            f"{what} request failed with HTTP status {status_code} ({method}). "
            "Check the endpoint and its access configuration."
        )
    return response.json(), message
