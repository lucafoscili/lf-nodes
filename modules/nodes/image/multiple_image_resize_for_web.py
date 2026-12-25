from io import BytesIO

import torch

from PIL import Image
from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.conversion import pil_to_tensor, tensor_to_pil
from ...utils.helpers.logic import normalize_input_image, normalize_input_list, normalize_output_image
from ...utils.node import JSON, lf_schema, show, ui_widget

# region LF_MultipleImageResizeForWeb
class LF_MultipleImageResizeForWeb(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_MultipleImageResizeForWeb", "Multiple image resize for Web", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="List of images to process.", extra_dict={"type": "IMAGE"}),
                io.String.Input("file_name", force_input=True, tooltip="Corresponding list of file names for the images."),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Resized image tensor."),
                io.Image.Output(display_name="image_list", tooltip="List of resized image tensors.", is_output_list=True),
                io.String.Output(display_name="name", tooltip="First generated file name."),
                io.String.Output(display_name="name_list", tooltip="List of all generated file names.",
                                 is_output_list=True),
                io.String.Output(display_name="names_with_dir", tooltip="Names with directory.", is_output_list=True),
                JSON.Output(display_name="dataset", tooltip="Dataset information for visualization."),
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, image, file_name, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        file_name = normalize_input_list(file_name)

        nodes: list[dict] = []

        output_file_names: list[str] = []
        output_file_names_with_dir: list[str] = []
        output_images: list[torch.Tensor] = []
        resolutions: list[int] = [256, 320, 512, 640, 1024, 1280, 2048, 2560]

        if not file_name or len(file_name) != len(image):
            raise ValueError(
                "file_name must contain exactly one name for each input image."
            )

        for index, img in enumerate(image):
            f_name = file_name[index]
            split_name = f_name.rsplit('.', 1)
            if len(split_name) == 2:
                base_name, original_extension = split_name
                original_extension.lower()
            else:
                base_name = split_name[0]
                original_extension = ""

            img = tensor_to_pil(img)

            img_byte_arr = BytesIO()

            try:
                image_format = 'PNG' if original_extension not in ['jpeg', 'jpg', 'png', 'webp'] else original_extension.upper()
                img.save(img_byte_arr, format=image_format)
            except KeyError:
                print(f"Unknown format '{original_extension}', falling back to PNG.")
                img.save(img_byte_arr, format='PNG')

            img_byte_arr = img_byte_arr.getvalue()

            output_images.append(pil_to_tensor(img))
            output_file_names.append(f"{base_name}")
            output_file_names_with_dir.append(f"HD/{base_name}")

            children:list[dict] = []
            rootNode: dict = {
                "children": children,
                "id": base_name,
                "value": base_name
            }

            for r in resolutions:
                if img.width > img.height:
                    new_width = r
                    new_height = int(img.height * r / img.width)
                else:
                    new_height = r
                    new_width = int(img.width * r / img.height)

                resized_image = img.resize((new_width, new_height), Image.Resampling.LANCZOS)

                img_byte_arr = BytesIO()
                resized_image.save(img_byte_arr, format='WEBP', quality=60)
                img_byte_arr = img_byte_arr.getvalue()

                output_images.append(pil_to_tensor(resized_image))
                output_file_names.append(f"{r}w_{base_name}")
                output_file_names_with_dir.append(f"{r}w/{r}w_{base_name}")

                childNode = {
                    "id": f"{r}w_{base_name}",
                    "value": f"{r}w_{base_name}"
                }
                children.append(childNode)

            nodes.append(rootNode)

        dataset = {"nodes": nodes}
        ui = show(cls, {"dataset": dataset})

        image_batch, image_list = normalize_output_image(output_images)

        return io.NodeOutput(
            image_batch[0],
            image_list,
            output_file_names[0],
            output_file_names,
            output_file_names_with_dir,
            dataset,
            ui=ui,
        )
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_MultipleImageResizeForWeb": LF_MultipleImageResizeForWeb,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_MultipleImageResizeForWeb": "Multiple image resize for Web",
}
# endregion
