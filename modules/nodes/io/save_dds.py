from __future__ import annotations

from pathlib import Path

from comfy_api.latest import io

from . import CATEGORY
from .dds_codec import (
    DDS_RECEIPT_SCHEMA,
    DDSOutputError,
    MIP_POLICIES,
    PIXEL_FORMATS,
    encode_dds,
    normalize_tensor_image,
    write_dds_atomic,
)
from ...utils.constants import Input
from ...utils.helpers.comfy import get_comfy_dir, resolve_filepath
from ...utils.helpers.logic import normalize_input_image, normalize_list_to_value
from ...utils.node import JSON, lf_schema, tell, ui_widget


# region LF_SaveDDS
class LF_SaveDDS(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_SaveDDS", "Save DDS", CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Input RGB or RGBA image batch to encode as DDS."),
                io.String.Input("filename_prefix", default="LF_Nodes/DDS", tooltip=(
                    "Output-relative path and filename prefix. Files are always saved with .dds and a "
                    "collision-safe counter.")),
                io.Combo.Input("pixel_format", options=list(PIXEL_FORMATS), default="RGBA32", tooltip=(
                    "RGB24/RGBA32 are uncompressed 8-bit channels; BC1/BC3 are legacy DXT1/DXT5 block "
                    "compression.")),
                io.Combo.Input("mip_policy", options=list(MIP_POLICIES), default="none",
                               tooltip="Save only the source level or a complete floor-halved chain down to 1x1."),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                io.String.Output(display_name="file_names", tooltip="Ordered output-relative DDS filenames.",
                                 is_output_list=True),
                JSON.Output(display_name="receipt", tooltip="Deterministic lf.dds.receipt.v1 receipt."),
            ],
            is_output_node=True,
        )

    @classmethod
    def execute(cls, image, filename_prefix, pixel_format, mip_policy, **_) -> io.NodeOutput:
        try:
            try:
                images = normalize_input_image(image)
            except (TypeError, ValueError) as error:
                raise DDSOutputError(
                    "invalid_dimensions",
                    "DDS input batch structure is invalid.",
                    {"stage": "batch_normalization"},
                ) from error

            if not images:
                raise DDSOutputError(
                    "invalid_dimensions",
                    "DDS input batch must contain at least one image.",
                )

            filename_prefix = normalize_list_to_value(filename_prefix)
            pixel_format = str(normalize_list_to_value(pixel_format))
            mip_policy = str(normalize_list_to_value(mip_policy))

            # All encoded before the first is written: a picture DDS cannot hold leaves no files.
            encoded_batch = [encode_dds(normalize_tensor_image(picture), pixel_format, mip_policy)
                             for picture in images]

            output_root = get_comfy_dir("output")
            file_names: list[str] = []
            receipt_items: list[dict] = []

            for index, (data, item_receipt) in enumerate(encoded_batch):
                output_file, subfolder, filename = resolve_filepath(
                    filename_prefix=filename_prefix,
                    base_output_path=output_root,
                    add_timestamp=False,
                    extension="dds",
                    add_counter=True,
                )
                write_dds_atomic(Path(output_file), data)

                relative_name = f"{subfolder}/{filename}" if subfolder else filename
                file_names.append(relative_name.replace("\\", "/"))
                receipt_items.append({"index": index, **item_receipt})

            receipt = {
                "schema": DDS_RECEIPT_SCHEMA,
                "files": receipt_items,
            }

            nodes: list[dict] = []
            root = {
                "children": nodes,
                "icon": "check",
                "id": "root",
                "value": f"Saved {len(file_names)} DDS file(s).",
            }
            dataset = {"nodes": [root]}
            for file_name, item in zip(file_names, receipt_items):
                nodes.append(
                    {
                        "description": item["sha256"],
                        "icon": "file",
                        "id": file_name,
                        "value": file_name,
                    }
                )

            tell(cls, {"dataset": dataset})

            return io.NodeOutput(
                file_names, receipt,
                ui={"lf_output": [{"dataset": dataset, "file_names": file_names, "receipt": receipt}]})
        except DDSOutputError:
            raise
        except Exception as error:
            raise DDSOutputError(
                "encode_failure",
                "DDS node execution failed.",
                {"stage": "node_execution"},
            ) from error
# endregion


NODE_CLASS_MAPPINGS = {
    "LF_SaveDDS": LF_SaveDDS,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_SaveDDS": "Save DDS",
}
