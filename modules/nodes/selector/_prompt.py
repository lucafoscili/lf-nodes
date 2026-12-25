"""How the LoRA and embedding selectors write what they picked into a prompt."""

# region lora_tag
def lora_tag(name: str, weight: float) -> str:
    return f"<lora:{name}:{weight}>"
# endregion

# region embedding_prompt
def embedding_prompt(name: str, weight: float) -> str:
    return f"embedding:{name}" if weight == 1 else f"(embedding:{name}:{weight})"
# endregion

# region stacked
def stacked(text: str, stack: str) -> str:
    """``text`` before what an earlier selector wrote."""

    return f"{text}, {stack}" if stack else text
# endregion
