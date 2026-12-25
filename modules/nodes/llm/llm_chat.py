from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input
from ...utils.node import JSON, ui_widget

# region LF_LLMChat
class LF_LLMChat(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_LLMChat",
            display_name="LLM Chat",
            category=CATEGORY,
            inputs=[ui_widget(Input.LF_CHAT, optional=False)],
            outputs=[
                JSON.Output(display_name="chat_history_json", tooltip="Chat history as JSON."),
                io.String.Output(display_name="last_message", tooltip="Last message in the chat."),
                io.String.Output(display_name="last_user_message", tooltip="Last message from the user."),
                io.String.Output(display_name="last_llm_message", tooltip="Last message from the LLM."),
                io.String.Output(display_name="all_messages", tooltip="All messages in the chat.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, ui_widget, **_) -> io.NodeOutput:
        ui_widget = normalize_json_input(ui_widget)
        history = normalize_json_input(ui_widget.get("history", []))

        all_messages = [message.get("content") for message in history]
        last_message = all_messages[-1]
        last_user_message = next((message.get("content") for message in reversed(history) if message["role"] == "user"), "")
        last_llm_message = next((message.get("content") for message in reversed(history) if message["role"] == "assistant"), "")

        return io.NodeOutput(ui_widget, last_message, last_user_message, last_llm_message, all_messages)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LLMChat": LF_LLMChat,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LLMChat": "LLM Chat",
}
# endregion
