import json
import os

from aiohttp import web

from server import PromptServer

from ..utils.constants import API_ROUTE_PREFIX, BACKUP_FOLDER
from ..utils.helpers.comfy import PathOutsideRoots, allowed_path, get_comfy_dir, is_safe_name

# region clear-analytics
@PromptServer.instance.routes.post(f"{API_ROUTE_PREFIX}/clear-analytics")
async def clear_usage_analytics(request):
    try:
        r: dict = await request.post()
        
        analytics_type: str = r.get("type")

        # The type picks the files deleted by their name: an empty one would match every *.json.
        if not is_safe_name(analytics_type):
            return web.Response(status=400, text=f"Invalid type (received {analytics_type!r}): one name of letters, digits, '_' or '-'.")
        
        deleted_files: list[str] = []
        
        for root, _, files in os.walk(get_comfy_dir("base")):
            if BACKUP_FOLDER in root:
                continue
            
            for file_name in files:
                if f"{analytics_type}.json" in file_name:
                    full_path = os.path.join(root, file_name)
                    
                    if os.path.exists(full_path):
                        try:
                            os.remove(full_path)
                            deleted_files.append(full_path)
                        except Exception as e:
                            print(f"Failed to delete {full_path}: {str(e)}")
        
        return web.json_response({
            "status": "success",
            "message": f"Deleted {len(deleted_files)} usage.json files.",
            "deleted_files": deleted_files
        }, status=200)
    
    except Exception as e:
        return web.Response(status=500, text=f"Error: {str(e)}")
# endregion

# region get-analytics
@PromptServer.instance.routes.post(f"{API_ROUTE_PREFIX}/get-analytics")
async def get_usage_analytics(request):
    try:
        r: dict = await request.post()
        
        directory: str = r.get("directory")
        analytics_type: str = r.get("type")

        if not directory or not analytics_type:
            return web.Response(status=500, text=f"Missing directory (received {directory}) or type (received {analytics_type}).")

        base = get_comfy_dir("base")
        try:
            analytics_path = allowed_path(directory, what="directory", base=base, within=base)
        except PathOutsideRoots as refused:
            return web.Response(status=403, text=str(refused))
        analytics_dir = str(analytics_path)

        if not os.path.exists(analytics_dir):
            return web.Response(status=404, text="Directory not found.")

        analytics_data: dict = {}

        for filename in os.listdir(analytics_dir):
            if filename.endswith(f"{analytics_type}.json"):
                file_path = os.path.join(analytics_dir, filename)
                try:
                    with open(file_path, 'r') as file:
                        data: dict = json.load(file)
                        analytics_data[filename] = data
                except Exception as e:
                    return web.Response(status=500, text=f"Failed to read {filename}: {str(e)}")

        return web.json_response({
            "status": "success",
            "data": analytics_data
        }, status=200)

    except Exception as e:
        return web.Response(status=500, text=f"Error: {str(e)}")
# endregion