from PIL import Image
from comfy_api.latest import io

from . import CATEGORY
from ._uploads import UPLOAD, upload_dir_input, upload_directory
from ...utils.helpers.conversion import pil_to_tensor
from ...utils.helpers.logic import (
    normalize_list_to_value,
    normalize_output_image,
    resolve_uploaded_filepath,
)
from ...utils.node import lf_schema, tell

# region LF_UploadImages
class LF_UploadImages(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_UploadImages", "Upload images", CATEGORY,
            inputs=[
                UPLOAD.Input("file_names",
                             tooltip="List of file names separated by semicolons (e.g., file1.jpg;file2.png)."),
                upload_dir_input(),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="Uploaded images."),
                io.Image.Output(display_name="image_list", tooltip="List of uploaded images.", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, file_names, upload_dir=None, **_) -> io.NodeOutput:
        file_names = normalize_list_to_value(file_names)
        directory = upload_directory(normalize_list_to_value(upload_dir))

        images: list = []

        if file_names:
            for file_name in file_names.split(";"):
                file_name = file_name.strip()
                if not file_name:
                    continue

                file_path, _ = resolve_uploaded_filepath(directory, file_name)

                try:
                    with Image.open(file_path) as pil_image:
                        rgb = pil_image.convert("RGB")
                        img_tensor = pil_to_tensor(rgb)

                    images.append(img_tensor)
                except Exception as e:
                    tell(cls, {"value": f"Failed to load {file_name}: {str(e)}"})

        batch_list, image_list = normalize_output_image(images) if images else ([], [])

        tell(cls, {"value": file_names})

        first_batch = batch_list[0] if batch_list else None

        return io.NodeOutput(first_batch, image_list)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_UploadImages": LF_UploadImages,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_UploadImages": "Upload images",
}
# endregion
