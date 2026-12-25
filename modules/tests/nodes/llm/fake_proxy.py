"""The proxy as the three proxy nodes reach it: an aiohttp session that keeps what it is sent and answers from memory."""

import copy
import json


class FakeResponse:
    def __init__(self, data, status: int = 200, body: str | None = None) -> None:
        self.data, self.status = data, status
        self.body = json.dumps(data) if body is None else body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args) -> None:
        return None

    async def text(self) -> str:
        return self.body

    async def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return copy.deepcopy(self.data)


class FakeSession:
    def __init__(self, data, status: int = 200, body: str | None = None) -> None:
        self.response = FakeResponse(data, status, body)
        self.sent: list[tuple[str, dict]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args) -> None:
        return None

    def post(self, url: str, **kwargs) -> FakeResponse:
        self.sent.append((url, kwargs))
        return self.response


def logged(event: str, node_id: str, *lines: str) -> list[tuple[str, dict]]:
    """What the page hears of a UI log of ``lines``: the whole log again with each line."""

    return [(event, {"node": node_id, "value": "\n\n".join(lines[:count])}) for count in range(1, len(lines) + 1)]


def no_secrets(monkeypatch) -> None:
    """A machine whose environment holds no proxy secret."""

    for service in ("LF", "GEMINI", "OPENAI", "STABILITY"):
        monkeypatch.delenv(f"{service}_PROXY_SECRET", raising=False)
        monkeypatch.delenv(f"{service}_PROXY_SECRET_FILE", raising=False)
