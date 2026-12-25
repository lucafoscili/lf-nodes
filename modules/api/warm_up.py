"""What the start no longer waits for and somebody would wait for later: loaded in a thread once ComfyUI answers."""

import asyncio
import logging
import threading

from server import PromptServer

from ..utils.helpers.detection.rembg import load_rembg

LOG = logging.getLogger(__name__)

WARM_UP_DELAY = 3.0
"""Seconds after the start, so that the page or the first job goes first."""


def _load() -> None:
    try:
        load_rembg()
    except Exception:
        LOG.exception("LF Nodes: rembg cannot be loaded, so its background removers will fail")


async def _schedule(_app) -> None:
    thread = threading.Thread(target=_load, name="lf-nodes-warm-up", daemon=True)
    asyncio.get_running_loop().call_later(WARM_UP_DELAY, thread.start)


PromptServer.instance.app.on_startup.append(_schedule)
