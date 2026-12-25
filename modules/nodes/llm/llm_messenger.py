import json

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input
from ...utils.node import JSON, ui_widget

# region LF_LLMMessenger
class LF_LLMMessenger(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        outputs = [
            ("chat_history_string", "Chat history as a string."),
            ("last_message", "Last message in the chat."),
            ("last_user_message", "Last message from the user."),
            ("last_llm_message", "Last message from the LLM."),
            ("styled_prompt", "Styled prompt for the chat."),
            ("character_name", "Character name."),
            ("outfit_name", "Outfit name."),
            ("location_name", "Location name."),
            ("style_name", "Style name."),
            ("timeframe_name", "Timeframe name."),
        ]
        return io.Schema(
            node_id="LF_LLMMessenger",
            display_name="LLM Messenger",
            category=CATEGORY,
            inputs=[
                ui_widget(Input.LF_MESSENGER, "", optional=False),
                JSON.Input("dataset", optional=True, tooltip="The dataset JSON containing characters to talk to.",
                           extra_dict={"default": ""}),
                JSON.Input("config", optional=True, tooltip="Set of parameters that initializes the interface.",
                           extra_dict={"default": ""}),
            ],
            outputs=[
                JSON.Output(display_name="chat_history_json", tooltip="Chat history as JSON."),
                *(io.String.Output(display_name=name, tooltip=tooltip) for name, tooltip in outputs),
            ],
        )

    @classmethod
    def execute(cls, ui_widget, **_) -> io.NodeOutput:
        # Helper functions
        def find_node_by_id(dataset: dict, target_id: str):
            return next((node for node in dataset if isinstance(node, dict) and node.get('id') == target_id), None)

        def get_value_and_description(node: dict):
            """Returns the 'value' and 'description' fields from the node for styled prompt usage."""
            return node.get("value", "No data"), node.get("description", "")

        ui_widget = normalize_json_input(ui_widget)
        dataset = ui_widget.get("dataset", {})
        config = ui_widget.get("config", {})

        if not dataset or not config:
            raise ValueError("It looks like the chat is empty!")
        if "currentCharacter" not in config:
            raise ValueError("You must choose a character")

        # Character data
        character_data: dict = find_node_by_id(dataset.get("nodes"), config.get("currentCharacter"))
        if not character_data:
            raise ValueError(f"Character with id {config['currentCharacter']} not found in dataset")
        character_name: str = character_data.get("value")

        # Process chat data
        try:
            chat_node: dict = find_node_by_id(character_data.get("children"), "chat")
            chat_data: list[dict] = chat_node.get("cells")["lfChat"]["value"]
        except (json.JSONDecodeError, KeyError):
            raise ValueError(f"It looks like the chat with {character_name} is empty")

        all_messages = [message.get("content") for message in chat_data]
        last_message = all_messages[-1] if all_messages else ""
        last_user_message = next((msg.get("content") for msg in reversed(chat_data) if msg["role"] == "user"), "")
        last_llm_message = next((msg.get("content") for msg in reversed(chat_data) if msg["role"] == "assistant"), "")

        # Chat history
        chat_history_string = "\n".join(
            f"User: \"{msg['content']}\"" if msg["role"] == "user" else f"{character_name}: \"{msg['content']}\""
            for msg in chat_data
        )

        # Retrieve additional character settings (style, location, etc.)
        attributes: list[str] = ["styles", "locations", "outfits", "timeframes"]
        settings: dict = {}
        descriptions: dict = {}  # Separate dictionary for styled prompt descriptions

        for attr in attributes:
            node: dict = find_node_by_id(character_data.get("children"), attr)
            if node:
                children = node.get("children")
                index = node.get("value")
                if isinstance(index, int) and isinstance(children, list) and len(children) > 0:
                    value, description = get_value_and_description(children[index])
                    settings[attr[:-1]] = value  # Only 'value' for return
                    descriptions[attr[:-1]] = f"{value}, {description}" if description else value  # 'value, description' for styled prompt

        # Construct the styled prompt
        styled_prompt: str = (
            f"Envision the scene described below from the viewer's point of view.\n"
            f"{character_name} said to the viewer:\n\"{last_llm_message}\"\n"
            + (f"Style of the image: {descriptions['style']}\n" if descriptions.get("style") else "")
            + (f"{character_name}'s outfit: {descriptions['outfit']}\n" if descriptions.get("outfit") else "")
            + (f"Location: {descriptions['location']}\n" if descriptions.get("location") else "")
            + (f"Timeframe: {descriptions['timeframe']}\n" if descriptions.get("timeframe") else "")
            if last_llm_message else None
        )

        # Return values with only names (no descriptions)
        return io.NodeOutput(
            chat_data, chat_history_string, last_message, last_user_message,
            last_llm_message, styled_prompt, character_name, settings.get("outfit"),
            settings.get("location"), settings.get("style"), settings.get("timeframe")
        )
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LLMMessenger": LF_LLMMessenger,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LLMMessenger": "LLM Messenger",
}
# endregion
