# region parse_gemini_response
def parse_gemini_response(response_data: dict) -> str:
    """
    The answer's text in a Gemini API reply: the text parts of its first candidate, joined.

    Reads the REST reply (``content`` holding ``parts``), a ``content`` that is the list of parts itself, and the
    older ``output`` fields. The model's thinking (a part marked ``thought``) is no answer. A reply without text, such
    as a picture or a refused prompt, gives an empty string: the node's ``raw_json`` holds all of it.

    Args:
        response_data: The JSON response from Gemini API

    Returns:
        Extracted text content as a string
    """
    if not isinstance(response_data, dict):
        return str(response_data)

    candidates = response_data.get("candidates")
    if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict):
        candidate = candidates[0]
        content = candidate.get("content")
        if isinstance(content, str):
            return content

        parts = content.get("parts") if isinstance(content, dict) else content
        if isinstance(parts, list):
            return "".join(
                part["text"]
                for part in parts
                if isinstance(part, dict) and isinstance(part.get("text"), str) and not part.get("thought")
            )

        return str(candidate.get("output") or "")

    # Legacy response format
    response = response_data.get("response")
    if isinstance(response, dict):
        output = response.get("output")
        if isinstance(output, list):
            return "\n".join(str(x) for x in output)
        return str(output or "")

    return ""
# endregion
