"""What the nodes that reach a provider through a proxy share: where a request goes, its headers, the reply's status
and the outputs of a reply that cannot be used. Each node sends its request itself."""

import json
import os
from typing import Any

from server import PromptServer

from ...utils.constants import API_ROUTE_PREFIX
from ...utils.helpers.api import read_secret


def proxy_url(service: str, logger: Any) -> str:
    """The proxy of ``service``: the operator's own, else the one on this ComfyUI's server."""

    variable = f"{service.upper()}_PROXY_URL"
    url = os.environ.get(variable)
    if not url:
        try:
            ps_inst = getattr(PromptServer, 'instance', None)
            host = getattr(ps_inst, 'address', None)
            port = getattr(ps_inst, 'port', None)
            if host and port:
                if host in ("0.0.0.0", "::"):
                    host = "localhost"
                url = f"http://{host}:{port}{API_ROUTE_PREFIX}/proxy/{service}"
            elif os.environ.get("DEV_ENV") == "1":
                url = f"http://localhost:8080{API_ROUTE_PREFIX}/proxy/{service}"
        except Exception:
            if os.environ.get("DEV_ENV") == "1":
                url = f"http://localhost:8080{API_ROUTE_PREFIX}/proxy/{service}"

    if not url:
        message = f"No proxy URL configured. Set {variable} environment variable or ensure PromptServer is running."
        logger.log(message)
        raise ValueError(message)
    return url


def proxy_headers(service: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    proxy_secret = read_secret("LF_PROXY_SECRET") or read_secret(f"{service.upper()}_PROXY_SECRET")
    if proxy_secret:
        headers["X-LF-Proxy-Secret"] = proxy_secret
    return headers


def stamped(data: Any, status: int) -> dict:
    """A reply's JSON with its HTTP status in it; one that is no object goes under ``response``."""

    if isinstance(data, dict):
        data.setdefault("lf_http_status", status)
        return data
    return {"response": data, "lf_http_status": status}


def unused_reply(text: str, body: Any, status: int, image: Any) -> tuple[str, str, str, str, Any]:
    """The five outputs of a text node for such a reply: it as it came, twice; it again with its status, as the raw
    JSON; no parsed JSON; and the input picture."""

    raw_json = json.dumps({"body": body, "lf_http_status": status}, ensure_ascii=False)
    return text, text, raw_json, "", image
