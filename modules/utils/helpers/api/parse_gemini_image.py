import torch

from ....utils.helpers.conversion.base64_to_tensor import base64_to_tensor

# region parse_gemini_image
def parse_gemini_image(response_data: dict) -> torch.Tensor | None:
    """
    Extracts image data from Gemini API response.
    
    Args:
        response_data: The JSON response from Gemini API
        
    Returns:
        torch.Tensor or None: The decoded image tensor if found
    """
    if not isinstance(response_data, dict):
        return None
    
    candidates = response_data.get("candidates", [])
    if not candidates or not isinstance(candidates, list):
        return None
    
    first_candidate = candidates[0]
    if not isinstance(first_candidate, dict):
        return None
    
    content = first_candidate.get("content")
    if not content or not isinstance(content, dict):
        return None
    
    parts = content.get("parts", [])
    if not isinstance(parts, list):
        return None
    
    for part in parts:
        # The REST reply spells the key inlineData; inline_data is how a request may write it.
        inline_data = (part.get("inlineData") or part.get("inline_data")) if isinstance(part, dict) else None
        if isinstance(inline_data, dict) and "data" in inline_data:
            try:
                return base64_to_tensor(inline_data["data"])
            except Exception:
                pass
    
    return None
# endregion