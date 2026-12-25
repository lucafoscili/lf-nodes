from PIL import Image
from comfy_api.latest import io

from . import CATEGORY
from ._uploads import UPLOAD, upload_dir_input, upload_directory
from ...utils.helpers.logic import normalize_list_to_value, resolve_uploaded_filepath
from ...utils.helpers.metadata import extract_jpeg_metadata, extract_png_metadata
from ...utils.node import JSON, lf_schema, tell

# region LF_LoadMetadata
class LF_LoadMetadata(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_LoadMetadata", "Load metadata from image", CATEGORY,
            inputs=[
                UPLOAD.Input("file_names", optional=True, extra_dict={"default": ""}, tooltip=(
                    "List of file names separated by semicolons (e.g., file1.jpg;file2.png;file3.jpg). "
                    "Leave empty if using image input.")),
                upload_dir_input(),
                io.Image.Input("image", optional=True,
                               tooltip="Input image to extract metadata from. If connected, upload is ignored."),
            ],
            outputs=[
                JSON.Output(display_name="metadata", tooltip="Metadata of the loaded image."),
                JSON.Output(display_name="metadata_list", tooltip="List of metadata for all loaded images.",
                            is_output_list=True),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, file_names="", upload_dir="temp", **optional) -> io.NodeOutput:
        metadata_list = []

        # A connected image wins, whatever it holds: its presence is what counts.
        if "image" in optional:
            image_tensor = optional["image"]
            # Assume image_tensor is torch tensor, shape (N, H, W, C), float 0-1
            for i in range(image_tensor.shape[0]):
                img_array = (image_tensor[i] * 255).clamp(0, 255).byte().cpu().numpy()
                pil_image = Image.fromarray(img_array)
                # Try to extract as JPEG first, since most images have EXIF
                try:
                    metadata = extract_jpeg_metadata(pil_image, f"input_image_{i}")
                except:
                    try:
                        metadata = extract_png_metadata(pil_image)
                    except:
                        metadata = {"error": "Failed to extract metadata from image tensor"}
                metadata_list.append({"file": f"input_image_{i}", "metadata": metadata})
            tell(cls, {"value": "input_image"})
        else:
            file_names = normalize_list_to_value(file_names)
            directory = upload_directory(normalize_list_to_value(upload_dir))

            if file_names.strip():
                for file_name in file_names.split(";"):
                    file_name = file_name.strip()
                    if not file_name:
                        continue
                    file_path, actual_name = resolve_uploaded_filepath(directory, file_name)
                    try:
                        pil_image = Image.open(file_path)
                        if pil_image.format == "JPEG":
                            metadata = extract_jpeg_metadata(pil_image, file_name)
                        elif pil_image.format == "PNG":
                            metadata = extract_png_metadata(pil_image)
                        else:
                            metadata = {"error": f"Unsupported image format for {file_name}"}
                        metadata_list.append({"file": actual_name, "metadata": metadata})
                    except Exception as e:
                        metadata_list.append({"file": file_name, "error": str(e)})
            tell(cls, {"value": file_names})

        return io.NodeOutput(
            metadata_list[0] if metadata_list else {},
            metadata_list,
            ui={"lf_output": [{"metadata": metadata_list}]},
        )
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_LoadMetadata": LF_LoadMetadata,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_LoadMetadata": "Load metadata from image",
}
# endregion
