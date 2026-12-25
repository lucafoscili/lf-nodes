from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import BASE64_PNG_PREFIX, NOTIFY_COMBO
from ...utils.helpers.conversion import tensor_to_base64
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import lf_schema, tell

# region LF_Notify
class LF_Notify(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_Notify", "Notify", CATEGORY,
            inputs=[
                io.AnyType.Input("any", tooltip="Pass-through data."),
                io.String.Input("title", default="ComfyUI - LF Nodes",
                                tooltip="The title displayed by the notification."),
                io.String.Input("message", default="Your ComfyUI workflow sent you a notification!", multiline=True,
                                tooltip="The message displayed by the notification."),
                io.Combo.Input("on_click_action", options=NOTIFY_COMBO,
                               tooltip="Action triggered when clicking on the notification."),
                io.Boolean.Input("silent", default=True,
                                 tooltip="The notifications will be displayed without triggering a sound effect."),
                io.Image.Input("image", optional=True, tooltip="Image displayed in the notification."),
                io.String.Input("tag", optional=True, default="",
                                tooltip="Used to group notifications (old ones with the same tag will be replaced)."),
            ],
            outputs=[
                io.AnyType.Output(display_name="any", tooltip="Pass-through data."),
                io.AnyType.Output(display_name="any_list", tooltip="List containing the pass-through data.",
                                  is_output_list=True),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, any, title, message, on_click_action, silent, image=None, tag=None, **_) -> io.NodeOutput:
        any, title, message, on_click_action, silent, tag = map(
            normalize_list_to_value, (any, title, message, on_click_action, silent, tag))
        image = normalize_input_image(image)

        tell(cls, {
            "title": title,
            "message": message,
            "action": on_click_action.lower(),
            "image": f"{BASE64_PNG_PREFIX}{tensor_to_base64(image[0])}" if image else None,
            "silent": silent,
            "tag": tag
        })

        return io.NodeOutput(any, [any])
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_Notify": LF_Notify,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_Notify": "Notify",
}
# endregion
