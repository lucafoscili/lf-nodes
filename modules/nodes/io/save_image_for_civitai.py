import json
import piexif

from comfy.cli_args import args
from comfy_api.latest import io
from PIL.PngImagePlugin import PngInfo

from . import CATEGORY
from ...utils.constants import IMAGE_EXTENSION_COMBO, Input
from ...utils.helpers.api import get_resource_url
from ...utils.helpers.comfy import get_comfy_dir, resolve_filepath
from ...utils.helpers.conversion import tensor_to_pil
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value, normalize_parallel_list
from ...utils.helpers.ui import create_masonry_node
from ...utils.node import lf_schema, show, ui_widget

# region LF_SaveImageForCivitAI
class LF_SaveImageForCivitAI(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SaveImageForCivitAI", "Save image with CivitAI-compatible metadata", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Input images to save."),
                io.String.Input("filename_prefix", default='',
                                tooltip="Path and filename. Use slashes to specify directories."),
                io.Boolean.Input("add_timestamp", default=True,
                                 tooltip="Sets the execution time's timestamp as a suffix of the file name."),
                io.Boolean.Input("embed_workflow", default=True,
                                 tooltip="Whether to embed inside the images the current workflow or not."),
                io.Combo.Input("extension", options=IMAGE_EXTENSION_COMBO, default="png",
                               tooltip="Supported file formats."),
                io.Int.Input("quality", default=100, min=1, max=100,
                             tooltip="Quality of saved images in jpeg or webp format."),
                io.String.Input("civitai_metadata", optional=True, force_input=True,
                                tooltip="String containing CivitAI compatible metadata (created by the node LF_CivitAIMetadataSetup)."),
                ui_widget(Input.LF_MASONRY),
            ],
            outputs=[
                io.String.Output(display_name="file_names", tooltip="List of saved file names.", is_output_list=True),
                io.String.Output(display_name="civitai_metadata", tooltip="CivitAI metadata string."),
            ],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo],
            is_input_list=True,
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, filename_prefix, add_timestamp, embed_workflow, extension, quality,
                civitai_metadata=None, **_) -> io.NodeOutput:
        image = normalize_input_image(image)
        filename_prefix = normalize_parallel_list(filename_prefix, len(image), "filename_prefix")
        add_timestamp = normalize_list_to_value(add_timestamp)
        embed_workflow = normalize_list_to_value(embed_workflow)
        extension = normalize_list_to_value(extension)
        quality = normalize_list_to_value(quality)
        civitai_metadata = normalize_list_to_value(civitai_metadata)
        if civitai_metadata is None:
            civitai_metadata = ""

        file_names: list[str] = []
        saved_images: list[dict[str, str]] = []

        nodes: list[dict] = []

        for index, img in enumerate(image):
            pil_img = tensor_to_pil(img)

            use_filename_list = len(set(filename_prefix)) > 1
            prefix = filename_prefix[index]

            output_file, subfolder, filename = resolve_filepath(
                filename_prefix=prefix,
                base_output_path=get_comfy_dir("output"),
                add_timestamp=add_timestamp,
                extension=extension,
                image=img,
                add_counter=not use_filename_list
            )
            url = get_resource_url(subfolder, filename, "output")

            if extension == 'png':
                png_info = PngInfo()
                if embed_workflow and not args.disable_metadata:
                    prompt, extra_pnginfo = cls.hidden.prompt, cls.hidden.extra_pnginfo
                    if prompt is not None:
                        png_info.add_text("prompt", json.dumps(prompt))
                    if extra_pnginfo is not None:
                        for key, value in extra_pnginfo.items():
                            png_info.add_text(key, json.dumps(value))

                if civitai_metadata:
                    png_info.add_text("parameters", civitai_metadata)

                pil_img.save(output_file, format="PNG", pnginfo=png_info)

            elif extension == 'jpeg':
                exif_bytes = piexif.dump({
                    "Exif": {
                        piexif.ExifIFD.UserComment: piexif.helper.UserComment.dump(civitai_metadata, encoding="unicode")
                    }
                }) if civitai_metadata else None
                pil_img.save(output_file, format="JPEG", quality=quality)
                if exif_bytes:
                    piexif.insert(exif_bytes, output_file)
            else:
                pil_img.save(output_file, format=extension.upper(), quality=quality)

            nodes.append(create_masonry_node(filename, url, index))
            file_names.append(filename)
            saved_images.append({
                "filename": filename,
                "subfolder": subfolder,
                "type": "output",
            })

        payload = {
            "civitai_metadata": civitai_metadata,
            "dataset": {"nodes": nodes},
            "file_names": file_names,
        }
        ui = {"images": saved_images, **show(cls, payload)}

        return io.NodeOutput(file_names, civitai_metadata, ui=ui)
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_SaveImageForCivitAI": LF_SaveImageForCivitAI,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SaveImageForCivitAI": "Save image with CivitAI-compatible metadata",
}
# endregion
