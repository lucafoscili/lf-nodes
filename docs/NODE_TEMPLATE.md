# LF Nodes Python node template

Nodes are written for ComfyUI's node API, `comfy_api.latest`. The older ones move to it
family by family ([Moving an old node](#moving-an-old-node)), and both kinds load side by
side. `modules/nodes/filters` is the family to read first.

Start with the smallest headless transform. Add observational UI only when the
node has final state that is genuinely useful to show or retain.

```python
import torch

from comfy_api.latest import io

from . import CATEGORY
from ...utils.helpers.logic import normalize_input_image, normalize_output_image


class LF_MyNode(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="LF_MyNode",
            display_name="My node",
            category=CATEGORY,
            inputs=[
                io.Image.Input("image", tooltip="Input image or batch."),
                io.Float.Input("strength", default=1.0, min=0.0, max=10.0, step=0.1, tooltip="Effect strength."),
            ],
            outputs=[
                io.Image.Output(display_name="image", tooltip="First-signature stack-compatible image batch."),
                io.Image.Output(display_name="image_list", tooltip="All processed images in source order.",
                                is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, image, strength) -> io.NodeOutput:
        outputs = []

        for item in normalize_input_image(image):
            channels = int(item.shape[-1])
            if channels not in (3, 4):
                raise ValueError("LF_MyNode expects RGB or RGBA images.")

            working = item.to(dtype=torch.float32)
            rgb = working[..., :3].mul(float(strength)).clamp(0.0, 1.0)
            output = (
                torch.cat((rgb, working[..., 3:4]), dim=-1)
                if channels == 4
                else rgb
            )
            outputs.append(output.contiguous())

        batch_groups, image_list = normalize_output_image(outputs)
        return io.NodeOutput(batch_groups[0], image_list)


NODE_CLASS_MAPPINGS = {"LF_MyNode": LF_MyNode}
NODE_DISPLAY_NAME_MAPPINGS = {"LF_MyNode": "My node"}
```

This unary transform deliberately uses Core's normal mapped execution. Add
`is_input_list=True` only when one invocation must inspect a true list,
validate exact pairing, or implement singleton broadcasting itself. With list
mode disabled, Core may map inputs before `execute` and repeat the final item of
a shorter input; do not rely on seeing the original cardinalities in that mode.

The list socket is the authoritative, complete, ordered result. The batch
socket is a compatibility projection containing only the first encountered
height/width/channel/dtype/device signature. For an interleaved `A, B, A`
result, `image_list` remains `A, B, A`, while `primary_batch` contains the two
stack-compatible `A` items. Every image node must declare one of these policies:

- expose this first-signature projection plus the authoritative list;
- reject heterogeneous output geometry; or
- derive one shared output geometry so every result stacks.

The example transforms RGB only and carries RGBA alpha through unchanged.

## Optional observational UI

Add UI only when there is actual final observational state. `lf_schema` then makes the
schema in place of `io.Schema`: it asks for the id the widget is reached by, and for a run
in each place the node has in a graph (Core gives nodes that are alike one run between
them, and one widget would stay empty). `show` sends the widget its payload and returns
the same payload for the history:

```python
from ...utils.constants import Input
from ...utils.node import lf_schema, show, ui_widget

# define_schema: lf_schema("LF_MyNode", "My node", CATEGORY, inputs=[..., ui_widget(Input.LF_PROGRESSBAR)], outputs=[...])
# execute(cls, image, strength, **_):
payload = {"value": f"Processed {len(image_list)} image(s)."}
return io.NodeOutput(batch_groups[0], image_list, ui=show(cls, payload))
```

No event or `ui.lf_output` is needed when the node has no useful final UI
state. Temporary progress assets stay transactional; replace them with
generated-preview URLs before putting the final payload into durable history.

## Registration and compatibility

Every public class also needs a `NodeName` enum member and exactly one
`NODE_WIDGET_MAP` entry. Use `[]` when native Comfy UI is sufficient.

Every published node has a record of what the workflows saved with it lean on, in
`scripts/quality/fixtures/promises`: its inputs with their order, defaults and limits, its
widgets, its outputs, the way Core runs it, and what it gives for known inputs through
Core's own executor. Before and after a change to a node:

```text
python -I scripts/quality/saved_workflows.py check LF_MyNode                  # exits 1 when any of it moved
python -I scripts/quality/saved_workflows.py check --against HEAD LF_MyNode   # its runs before and after, here, to the last digit
python -I scripts/quality/saved_workflows.py compare HEAD                     # each word the page is told that differs, tooltips too
python -I scripts/quality/saved_workflows.py record LF_MyNode                 # a new node, or a change that is meant
```

The records come from one machine. On another, with another PyTorch, `check` can name a
grey level or two that moved without you: `--against HEAD` says what your change did.

They need a ComfyUI source tree (`COMFYUI_PATH`, else the one the pack is installed in),
its Python and no graphics card. A record that changes is read in its diff like code:
append missing outputs rather than reordering or prepending them.

## Moving an old node

The words stay: names, order, defaults, limits, choices, tooltips, and any option of our
own. `compare HEAD` says nothing and `check` says that the node keeps its word.

| Before | Now |
| --- | --- |
| `INPUT_TYPES`, `required` then `optional` | `inputs=[...]` in the same order, `optional=True` |
| `(Input.INTEGER, {"default": 1, "min": 0})` | `io.Int.Input("count", default=1, min=0)` |
| `([...], {...})` or `(Input.COMBO, {"options": [...]})` | `io.Combo.Input("mode", options=[...], default=...)` |
| `"forceInput": True`, `"lazy": True`, `"image_upload": True` | `force_input=True`, `lazy=True`, `upload=io.UploadType.image` |
| `(Input.JSON, {"default": {}})`, any type of ours | `JSON.Input("data", extra_dict={"default": {}})` (`modules/utils/node.py`), `io.Custom(Input.TAGGER).Input("tagger")` |
| an option the new call has no word for (`"lf_id_kind"`, or `"forceInput"` on a type of ours) | `extra_dict={"lf_id_kind": "scene", "forceInput": True}` |
| `"advanced": True` | `advanced(io.Int.Input(...))` (`modules/utils/node.py`): a word newer than ComfyUI 0.3.48, the oldest the pack loads in, stops the node there |
| `ANY` | `io.AnyType` |
| `RETURN_TYPES`, `RETURN_NAMES`, `OUTPUT_TOOLTIPS`, `OUTPUT_IS_LIST` | `io.Image.Output(display_name=..., tooltip=..., is_output_list=...)`, one for each |
| a list of choices standing as a type in `RETURN_TYPES` | `choice_output("combo", cls.initial_list, tooltip=...)`, given that very list |
| `INPUT_IS_LIST`, `OUTPUT_NODE` | `is_input_list=True`, `is_output_node=True` |
| `"node_id": "UNIQUE_ID"` | `lf_schema`, and `cls.hidden.unique_id`. A node that asks for no id keeps plain `io.Schema` |
| `"prompt": "PROMPT"`, `"EXTRA_PNGINFO"` | `hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo]`, and `cls.hidden.prompt`. No hidden value comes in a list, whatever the node takes |
| `IS_CHANGED`, `VALIDATE_INPUTS`, `check_lazy_status` | `fingerprint_inputs`, `validate_inputs`, `check_lazy_status`, class methods all. They take the inputs they took before, but no hidden value |
| `ui_widget` among the required inputs | `ui_widget(Input.LF_MESSENGER, "", optional=False)` |
| `safe_send_sync("mynode", payload, node_id)` and `{"ui": {"lf_output": [payload]}, "result": (...)}` | `io.NodeOutput(..., ui=show(cls, payload))` |
| the event alone, or another payload for the history | `tell(cls, payload)`, and `ui={"lf_output": [...]}` where there was one |
| more in `ui` than `lf_output` | `ui={"images": saved, **show(cls, payload)}` |
| a payload for a named client, or sent once the run is over | `safe_send_sync` as before |
| `self.cache = ...` | a dict of the class or the module, changed in place: Core locks the class while it runs. `self` went when the node left its graph and the dict stays, so key it by `cls.hidden.unique_id` where nodes must not share it, and hold pictures the way `LF_LoadImages` does |

What reaches `execute`:

- An optional input that nothing feeds does not arrive at all, and a lazy one only once it
  is asked for: give each the default its `kwargs.get` had. Where that was nothing and the
  node then failed, it fails still. A default worked out from other inputs is read from
  `**optional` once they are known (`LF_Line`'s middle point).
- `ui_widget`, and a link to an input the node had in an older version, arrive too, in
  `check_lazy_status` and `fingerprint_inputs` as well: all three signatures end in `**_`.
  Only a node that works on what its widget holds names it.
- An output of another node can bring its value in a list. Where the old code read a setting
  through `normalize_list_to_value`, the new one does.

What a whole family shares is in its `__init__.py`: a filter with words of its own for its
picture hands `filter_schema` an `image_tooltip`, one that takes lists `is_input_list=True`.
What some of its nodes share is in a module beside them with a leading underscore
(`filters/_inpaint.py`), as functions each of them calls for what it needs. A method they share
stands in a plain class before `io.ComfyNode` among the bases, which each node still names
itself (`LazySwitch` in `logic`).

A test changes in how it calls and where it listens, never in what it finds out:

- `run_node(LF_MyNode, image=..., strength=...)` (`modules/tests/run_node.py`) in place of
  `LF_MyNode().on_exec(...)`, the hidden values as themselves. It gives `{"ui", "result"}`,
  or the outputs alone as a tuple where the node has nothing in its `ui`.
- What the page is sent is heard at the server, whichever API the node is written for: the
  `heard` fixture of `modules/tests/page.py`, and `previews` beside it for the pictures of a
  compare widget. A test written so passes on the old code first and then on the new. It hears
  every node the test runs: `heard.clear()` after one that only prepares. A
  `unittest.TestCase` takes them through a fixture of its own, `@pytest.fixture(autouse=True)`.
- The schema read in its older form holds lists where there were tuples, and the choices
  among the options: `tuple(LF_MyNode.RETURN_TYPES)`,
  `LF_MyNode.INPUT_TYPES()["required"]["mode"][1]["options"]`, and `hidden` as
  `{"unique_id": ("UNIQUE_ID",)}`, to which Core adds `prompt` and `extra_pnginfo` for a node
  that ends a graph. A text says `"multiline": False` where it said nothing. A test that calls
  `IS_CHANGED` or `VALIDATE_INPUTS` calls them by their new names, and one of `FUNCTION` goes.
- A test that built a stand-in package around its node imports the node itself:
  `run_pytests.py` gives it ComfyUI's real API.
- A new test file goes into the list of `scripts/quality/run_ci_contracts.py`, whose own check
  stops the gate without it. Who may not change that list says so in their report.

The tests that name a node are in `tests`, `modules/tests` and
`modules/workflow_runner/tests`. `python -I scripts/quality/run_pytests.py -q tests modules/tests`
runs all but the Runner's. A node whose record says `unheld` was never run by `check`: a
test holds what it gives before it moves.

## Variations and verification

- Two collections must implement and test exact pairing, singleton broadcast,
  or explicit mismatch failure.
- Use MASK/LATENT normalizers rather than treating those structures as IMAGE.
- Use `normalize_conditioning`; never scalar-unwrap CONDITIONING.
- A viewer/saver that must run unconnected may opt into `is_output_node=True`.
- Use generated-preview helpers for final preview URLs. Temporary assets are
  only for an active editing/progress transaction.
- Test interleaved heterogeneous resolutions to prove authoritative list order
  and the declared batch policy.

Before handoff, run the standalone contract checker, focused behavior tests,
`modules/tests/test_frontend_widget_registry.py`,
`modules/tests/nodes/test_output_metadata_contract.py`, frontend build checks
where relevant, and the repository Titanic experience gate described in
`docs/ARCHITECTURE.md`.
