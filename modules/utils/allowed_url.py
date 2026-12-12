import ipaddress
import logging
from pathlib import Path
from urllib.parse import urlsplit

import requests

__all__ = ["HOSTS_FILE", "RequestFailed", "UrlOutsideHosts", "allowed_url", "endpoint_request", "opened_hosts"]

# region Hosts
HOSTS_FILE = "lf_nodes_hosts.txt"
"""The text file, in ComfyUI's base folder (beside ``main.py``, or ``--base-directory``), that opens more hosts to LF Nodes' endpoint inputs:
one ``host`` (any port) or ``host:port`` a line (``[::1]:1234`` for an IPv6 address); blank lines and ``#`` comments
are skipped. It is read at each call. Without it a node reaches this machine alone, so a workflow cannot send
ComfyUI's server to an address its operator did not name."""

_SCHEMES = frozenset({"http", "https"})
_DEFAULT_PORTS = {"http": 80, "https": 443}

RequestFailed = requests.RequestException
"""What :func:`endpoint_request` raises when the endpoint cannot be reached, so its callers import no HTTP client."""
_log = logging.getLogger(__name__)


class UrlOutsideHosts(ValueError):
    """An endpoint a node was given is no http(s) URL, or names a host past this machine that HOSTS_FILE does not
    open."""


def _hosts_file() -> Path:
    import folder_paths

    return Path(folder_paths.base_path) / HOSTS_FILE


def opened_hosts() -> list[tuple[str, int | None]]:
    """The ``(host, port)`` pairs :data:`HOSTS_FILE` opens, in its order, the host lowercased and the port None for
    any; none when there is no such file. A line that names no host is refused, so a typo never opens nothing."""
    hosts_file = _hosts_file()
    try:
        text = hosts_file.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    hosts = []
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            parsed = urlsplit(f"//{line}")
            host, port = parsed.hostname, parsed.port
        except ValueError as error:
            raise UrlOutsideHosts(f"{HOSTS_FILE} line {number}: '{line}' is no host or host:port ({error})") from error
        if not host or parsed.path or parsed.username or parsed.password:
            raise UrlOutsideHosts(f"{HOSTS_FILE} line {number}: '{line}' is no host or host:port")
        hosts.append((host.lower(), port))
    return hosts
# endregion

# region allowed_url
def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_this_server(host: str, port: int | None) -> bool:
    """Whether ``host:port`` is the address this ComfyUI server listens on (what resolve_api_url resolves a
    path-only URL against, ``0.0.0.0`` or a LAN address under ``--listen``)."""
    try:
        from server import PromptServer
    except ImportError:
        return False
    instance = getattr(PromptServer, "instance", None)
    address, own_port = getattr(instance, "address", None), getattr(instance, "port", None)
    return bool(address) and host == str(address).lower() and port == own_port


def allowed_url(value: str, *, what: str = "url") -> str:
    """``value`` as the absolute URL a node may send to: a path-only URL (an LF proxy such as
    ``/api/lf-nodes/proxy/kobold``) resolved against this ComfyUI server, or an http(s) URL with no credentials
    whose host is this machine (``localhost``, a loopback address, this server's own address and port) or one
    :data:`HOSTS_FILE` opens. Raises UrlOutsideHosts otherwise; its text names only the input and its own value."""
    from .helpers.api.resolve_url import resolve_api_url

    text = value.strip() if isinstance(value, str) else ""
    if not text:
        raise UrlOutsideHosts(f"{what}: an endpoint URL is required")
    try:
        parsed = urlsplit(text)
        host, port = (parsed.hostname or "").lower(), parsed.port
    except ValueError as error:
        raise UrlOutsideHosts(f"{what}: '{text}' is no URL ({error})") from error
    if not parsed.scheme and not parsed.netloc:
        if not text.startswith("/"):
            raise UrlOutsideHosts(f"{what}: '{text}' is neither an http(s) URL nor a path on this server")
        return resolve_api_url(text)
    if parsed.scheme not in _SCHEMES or not host:
        raise UrlOutsideHosts(f"{what}: '{text}' is no http(s) URL")
    if parsed.username or parsed.password:
        raise UrlOutsideHosts(f"{what}: '{text}' carries credentials; give the endpoint's token another way")
    if _is_loopback(host) or _is_this_server(host, port):
        return text
    effective_port = port if port is not None else _DEFAULT_PORTS[parsed.scheme]
    if any(host == listed and listed_port in (None, effective_port) for listed, listed_port in opened_hosts()):
        return text
    _log.warning("LF Nodes refused %s %r: %s is neither this machine nor listed in %s", what, text, host,
                 _hosts_file())
    raise UrlOutsideHosts(
        f"{what}: '{text}' names a host past this machine; list it in {HOSTS_FILE} in ComfyUI's base folder "
        "(beside main.py) to let LF Nodes reach it"
    )


def endpoint_request(method: str, url: str, *, what: str = "url", **kwargs):
    """The one way LF Nodes' nodes call an endpoint a workflow names: ``url`` checked by :func:`allowed_url`, then
    ``requests.get`` or ``requests.post`` with redirects never followed, so an allowed host cannot hand the request
    on to another. Returns the requests Response."""
    if method not in ("get", "post"):
        raise ValueError(f"endpoint_request sends get or post, not {method!r}")
    kwargs["allow_redirects"] = False
    return getattr(requests, method)(allowed_url(url, what=what), **kwargs)
# endregion
