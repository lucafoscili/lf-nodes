import json
import os
import time
from datetime import datetime

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_json_input
from ...utils.node import JSON, lf_schema, tell, ui_widget

# region LF_UrandomSeedGenerator
class LF_UrandomSeedGenerator(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_UrandomSeedGenerator", "Urandom Seed Generator", CATEGORY,
            inputs=[
                io.Boolean.Input("regen_each_run", default=True,
                                 tooltip="Generates new random seeds each run, while still keeping the seeds fed through the fixed_seeds JSON."),
                JSON.Input("fixed_seeds", optional=True, extra_dict={"default": {}},
                           tooltip="LF Widgets-compatible dataset containing 20 previously generated seeds."),
                ui_widget(Input.LF_TREE),
            ],
            outputs=[
                JSON.Output(display_name="fixed_seeds_dataset",
                            tooltip="Dataset containing the generated or retained seed values."),
                *(io.Int.Output(display_name="seed", tooltip="Generated or retained seed value.") for _ in range(20)),
            ],
        )

    @classmethod
    def execute(cls, fixed_seeds=None, **_) -> io.NodeOutput:
        fixed = normalize_json_input(fixed_seeds)
        seeds: list[int | None] = [None] * 20

        if fixed:
            try:
                for node in fixed.get("nodes", []):
                    for child in node.get("children", []):
                        seed_id = child["id"]
                        seed_value = int(child["value"])
                        index = int(seed_id.replace("seed", "")) - 1  # "seed1" is the first
                        if 0 <= index < 20:
                            seeds[index] = seed_value
            except json.JSONDecodeError:
                print("Invalid JSON input. Generating all random seeds.")

        current_timestamp = int(datetime.now().timestamp())

        for i in range(20):
            urandom_seed = int.from_bytes(os.urandom(4), "big")

            if datetime.now().second % 2 == 0:
                urandom_seed ^= current_timestamp

            if seeds[i] is None:
                seeds[i] = urandom_seed

            time.sleep(0.05)

        execution_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dataset = {
            "nodes": [
                {
                    "children": [{"id": f"seed{i+1}", "value": str(seed)} for i, seed in enumerate(seeds)],
                    "icon": "history",
                    "id": f"Execution time: {execution_time}",
                    "value": f"Execution time: {execution_time}",
                }
            ]
        }
        tell(cls, {"dataset": dataset})

        return io.NodeOutput(dataset, *seeds)

    @classmethod
    def fingerprint_inputs(cls, regen_each_run=False, **_):
        if regen_each_run:
            return float("NaN")
        return None
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_UrandomSeedGenerator": LF_UrandomSeedGenerator,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_UrandomSeedGenerator": "Urandom Seed Generator",
}
# endregion
