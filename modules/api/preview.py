import asyncio
import os
import shutil
from typing import Tuple

import folder_paths

from aiohttp import web
from server import PromptServer

from ..utils.constants import API_ROUTE_PREFIX
from ..utils.preview_cache import is_preview_link, preview_cache_base, preview_cache_folder

def _folder_size(folder: str) -> Tuple[int, int]:
    """The bytes and the files under ``folder``, those that cannot be read left out."""
    total_size = file_count = 0
    for root, _, files in os.walk(folder):
        for file in files:
            try:
                total_size += os.path.getsize(os.path.join(root, file))
                file_count += 1
            except OSError:
                pass
    return total_size, file_count


# region /view
@web.middleware
async def serve_preview_links(request, handler):
    """ComfyUI's own ``/view`` for a preview link, sent to the folder the cache is in (``preview_cache``)."""
    query = request.rel_url.query
    if (
        request.path in ("/view", "/api/view")
        and is_preview_link(query.get("type"), query.get("subfolder"))
        and preview_cache_base() == folder_paths.get_output_directory()
    ):
        request = request.clone(rel_url=request.rel_url.update_query(type="output"))
    return await handler(request)


PromptServer.instance.app.middlewares.append(serve_preview_links)
# endregion

# region get-preview-stats
@PromptServer.instance.routes.post(f"{API_ROUTE_PREFIX}/get-preview-stats")
async def get_preview_stats(request):
    """
    Calculate disk usage statistics for the external preview cache.

    Returns:
        JSON response with total size in bytes and file count, or error.
    """
    try:
        preview_dir = preview_cache_folder()

        # In a thread: a cache of 220,000 previews takes minutes to walk, and Core answers nobody from its event loop
        # meanwhile.
        total_size, file_count = await asyncio.to_thread(_folder_size, preview_dir)

        return web.json_response(
            {
                "status": "success",
                "message": "Preview statistics retrieved successfully.",
                "data": {
                    "total_size_bytes": total_size,
                    "file_count": file_count,
                    "path": preview_dir,
                },
            },
            status=200,
        )

    except Exception as e:
        return web.Response(status=500, text=f"Error: {str(e)}")
# endregion

# region clear-preview-cache
@PromptServer.instance.routes.post(f"{API_ROUTE_PREFIX}/clear-preview-cache")
async def clear_preview_cache(request):
    """
    Delete the entire external preview cache directory.

    Returns:
        JSON response confirming deletion or error.
    """
    try:
        preview_dir = preview_cache_folder()

        if not os.path.exists(preview_dir):
            return web.json_response(
                {
                    "status": "success",
                    "message": "Preview cache directory does not exist. Nothing to clear.",
                },
                status=200,
            )

        # Remove the entire directory tree
        await asyncio.to_thread(shutil.rmtree, preview_dir)

        return web.json_response(
            {
                "status": "success",
                "message": f"Preview cache cleared successfully from {preview_dir}",
            },
            status=200,
        )

    except PermissionError:
        return web.Response(
            status=403,
            text="Permission denied: Unable to delete preview cache directory.",
        )
    except Exception as e:
        return web.Response(status=500, text=f"Error: {str(e)}")
# endregion
