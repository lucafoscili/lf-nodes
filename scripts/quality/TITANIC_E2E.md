# Titanic release checks

`titanic_e2e.mts` turns the checked-in canonical ComfyUI workflow at
`scripts/quality/fixtures/E2E.json` into repeatable frontend and execution
checks. It loads the real LiteGraph document in Comfy's
frontend and uses `app.graphToPrompt()` as the only executable prompt
authority. The older offline workflow converter is intentionally not used: it
cannot faithfully resolve Titanic's reroutes, virtual links, disabled nodes,
and asynchronously serialized widgets.

The command never starts or stops ComfyUI or LM Studio, saves the workflow,
clears a queue, downloads a model, or issues a global interrupt.

## Release gate and checklist

The release gate is **hydration plus targeted cases for the changed behavior,
with execution proof**. A targeted result must report
`achievedGate: "targeted-branch-execution"`: cached coverage or terminal success
alone is insufficient. Declare the changed nodes in the case's
`execution.requiredNodeIds` and assert their useful outputs in `expect`.
`--full` remains an optional exhaustive diagnostic, not a release requirement.

1. Run `python -I scripts/quality/run_ci_contracts.py` and
   `corepack yarn check:release`. CI runs these offline contracts and the build
   on every push and pull request, and again before publishing; it does not
   establish live hydration or execution. The contracts' manifest lists every
   test file under `modules/tests` and `tests` (its own test refuses one left
   out), on the pinned `requirements-ci-cpu.txt` and PixelOE from
   `requirements-pixeloe.txt` installed with `--no-deps` (its opencv-python
   would shadow the headless build; its torch backend runs without slangpy),
   with Node set up first for the Titanic append checks.
2. With Comfy already running, idle and coordinated, run the hydration command
   below and the affected named cases with `--full --case <id>`. Use only the
   resource flags those cases require. `--accept-warm-cache` permits a warm
   service, but the required nodes must still execute.
3. Inspect the changed widgets and outputs. Record the selected case IDs and
   their achieved levels; retain failures and untested behavior explicitly.

## Editing the canonical workflow

Start from `scripts/quality/fixtures/E2E.json`, not an older workflow in Comfy's
user directory. Copy the canonical file to a separately named working file,
open that copy in Comfy, edit it, and export/save the complete graph to that
working file. Preserve any existing user workflow. Then run:

```powershell
corepack yarn sanitize:titanic --input <edited-workflow.json>
```

The deterministic sanitizer preserves nodes, links, groups, and other graph
metadata while removing private filenames/paths, transient editor state,
history, preview URLs, credentials, and adult-content references. Its tests
also prove idempotence. Before writing, it refuses a source that removes or
retypes canonical node IDs, naming the lost nodes even if other nodes were
added. The no-argument command still reads the maintainer's user copy; use it
only after that copy has been refreshed from the canonical graph.

Review the graph changes and update the cases and the existing workflow fields
in `titanic_cases.json` from the sanitizer output. Commit the fixture and
manifest together. Repository-owned append scripts may edit the canonical
fixture directly; they must start from its current graph as well.

### Coverage and counts

The offline Python and TypeScript checks walk backwards from every
`coverageCases` target through ordinary and use-everywhere links. Each published
LF type must be reachable, or explicitly exempted with a reason in
`titanic_cases.json`. Disabled mode-2 nodes do not establish coverage;
`disabledNodes` owns their policy reasons. `coverageExemptions` owns the dormant
and pending-integration exceptions. These are admitted gaps, not execution
passes; remove an exemption when its type is connected to a case.

Current public type totals come from `NODE_CLASS_MAPPINGS`, read by
`discover_lf_node_types` in
`modules/workflow_runner/scripts/workflow_preflight.py`. The node-count workflow
generates the README's `count.json` badge from that inventory; the badge is not
a second release assertion. Canonical graph node/link counts live only in
`titanic_cases.json` under `workflow`; tests read those fields instead of
copying their values.

## Hydration

With ComfyUI already running and idle:

```powershell
corepack yarn test:titanic
```

This checks workflow identity, the seven disabled-policy branches, real
frontend hydration, LF custom-widget DOM mounting, authoritative prompt
serialization, and exhaustive classification of every active output node.
Published-type reachability and exemptions are checked by the offline suites.
The canonical `E2E.json` bytes are checked again before exit.

The frontend mounts a DOM widget only while its node is on screen, expanded and
at a legible zoom (frontend 1.59 culls the rest), so the mounting check brings
each node whose widget is still detached into view at scale 1, expanding a
collapsed node for the look, and records the widget as mounted once its
element joins the document. The view and collapsed states are restored.

## Staged fixtures

LF Nodes reads paths only inside ComfyUI's folders, never `custom_nodes`, so
before an executing run (`--execute-smoke`, `--full`) the harness replaces
`input/lf-titanic/` with copies of the fixture folders and the pack files the
workflow reads (`TITANIC_STAGED_SOURCES` in `titanic_e2e_core.ts`), checks the
pinned fixtures' bytes there, and points every path input
(`TITANIC_PATH_INPUTS`) at its staged copy, input-relative, in the submitted
prompt only. The input folder comes from `--comfy-input-dir` (or
`LF_COMFY_INPUT_DIR`), else from Comfy's argv; a probe read back through
Comfy's `/view` proves it is the running server's, and the run is `BLOCKED`,
with the reason, when it cannot be found.

## Bounded CPU experience check

```powershell
corepack yarn test:titanic -- --execute-smoke
```

This additionally queues the three established CPU widget specimens plus the
new deterministic media slice: `LF_SeamlessTile`, `LF_IsoDiamondTiles`, and
`LF_SelectLoopSegment`. It requires exact terminal history, their versioned
receipts, generated preview URLs, live widget updates, durable `ui.lf_output`,
and an unchanged workflow file. It never calls a provider or changes model
residency.

### Saving final UI payloads

Add `--save-payloads` to an execution command to write UTF-8 JSON at
`<output-dir>/payloads/<caseId>.json`. Each file has schema
`lf.titanic-payloads.v1`, a `caseId`, and `nodes` entries containing string
`nodeId`, submitted `nodeType`, and the raw terminal-history UI object in `ui`.
Only `execution.requiredNodeIds` are selected; cases without required nodes
produce an empty `nodes` array. Prompt inputs and workflow documents are omitted.
Headless nodes such as model loaders normally have no history UI; their `ui`
is `{}`, while available UI from the other required nodes is retained.
Each case's summary includes its payload path and node count, or a capture error.

```powershell
corepack yarn test:titanic -- --full --case cpu.image-regions-layers --save-payloads --output-dir output/titanic-ui
```

Capture runs before execution assertions, so usable terminal UI is retained
when a warm-cache run fails execution proof. A saved payload is evidence of UI
output, not a case pass. A missing submitted node type or a failed write fails
the case and preserves its terminal and execution diagnostics. Hydration-only runs do
not execute cases or create payload files.

### Widget gallery

After building LF's frontend, render saved UI through its own widget factories
and event handler in an isolated headless page:

```powershell
corepack yarn titanic:gallery --run output/titanic-ui --out output/widget-gallery --node LF_RegionFeatureSimilarity
```

Repeat `--run`, `--node` and `--alternative NODE=WIDGET` as needed; an
alternative renders only when the saved payload carries the data its widget
reads. Widget names accept `CustomWidgetName` keys (such as `masonry`) or values (`LF_MASONRY`).
Defaults come directly from the built bundle's `NODE_WIDGET_MAP`; no production
defaults change. Use `--node` to select widget-bearing nodes when a case also
captures loaders with empty UI. Each mapped `lf_output` entry gets its own views.
The gallery reads `web/deploy` by default (`--bundle-dir` overrides it), and
fetches preview images from `--comfy-url` (default `http://127.0.0.1:8188`).
It opens no workflow and submits no work. `--browser-channel chrome` selects an
installed browser without downloading one.

The output contains PNGs and `manifest.json` (`lf.titanic-gallery.v1`), with
case, node ID/type, payload index, evidence index, widget, default/alternative,
filename and outcome for every render. An evidence index selects the input
payload document in run order (case files sorted by name). Render failures are
named in the manifest and stderr, and return a nonzero exit code. The manifest
contains no UI payload, prompt or workflow document. This is visual evidence,
not a replacement for the live case's execution result.

### Node shots in both renderers

```powershell
corepack yarn test:titanic -- --full --case cpu.inspection --accept-warm-cache --renderer vue --shots output/titanic-shots/vue
```

`--renderer classic|vue` sets the front end's `Comfy.VueNodes.Enabled` before
the page loads (Nodes 2.0 is the Vue renderer) and puts the value it found back
when the run ends; a restore that fails fails the run. `--shots DIR`
photographs each executed case's target and asserted nodes in the live front
end, after their widgets have drawn, at scale 1 unless the node would not fit,
as `<case>.<node>.<type>.png`. Each result's `shots` lists the files with the
node's saved size and the size the renderer drew it at: Nodes 2.0 grows a node
whose widget needs more room than it was saved with, where the classic renderer
scrolls inside it. History can report a prompt's end before the page has
handled its last websocket events, so each case gives the event recorder up to
ten seconds to see the terminal event before reading it.

### Synthetic GLB, region and layer cases

The six Studio-supporting public nodes have two dedicated CPU cases. With
Comfy already running, idle and coordinated with other users:

```powershell
corepack yarn test:titanic -- --full --case cpu.glb-texture-scale
corepack yarn test:titanic -- --full --case cpu.image-regions-layers
```

Use `--cache-none` at Comfy startup for repeatable actual-work checks. A first
uncached run on a warm-cache service may explicitly add `--accept-warm-cache`,
but these cases still require execution events from all six new LF nodes and
reject their cached execution. Repeating the same warm-cache run is therefore
not an execution pass. The gate never restarts Comfy. On a coordinated, idle
warm-cache service, add `--accept-warm-cache --reset-cache` to explicitly clear
the executor caches before each case. The harness warms an identical, tiny
`LF_DisplayString` CPU prompt, observes its `execution_cached` history entry,
POSTs `/free` with `{"free_memory": true}`, and repeats the same probe until
terminal history proves it is no longer cached. A queued `/free` response alone
is not acknowledgement; probe prompt IDs and cache transitions are recorded in
the case's `cacheReset` evidence. Failure to observe the transition fails the
case before submission. Use `--cache-none` without `--reset-cache`: there is no
retained probe entry to clear in that mode.

Core also unloads resident models when processing `free_memory`, so subsequent
model cases pay model reload time. This is a shared-service operation: coordinate
the queue first. `--accept-warm-cache` still only permits running on a service
without `--cache-none`; it neither clears caches nor relaxes required-node
execution proof. Hydration-only runs never reset caches.

The GLB case replaces the texture of a tiny animated, skinned synthetic quad,
scales its joint chain, and previews the result through stock
`Preview3DAdvanced`. The gate fetches the history GLB, checks its header and
declared length, centers the native viewport, and waits for its exact renderer
to mount and load that history artifact. It does not rely on development-only
Vue pointers or mistake the native widget for LF's image dataset. Geometry
and animation quality still require visual inspection.
The region/layer case edits named regions, composes unequal-sized RGBA layers,
and exercises combined base regions and layer cut masks without model calls.

Inputs are the three pinned assets in `fixtures/titanic-cpu/`, not workstation
or user media. The harness binds their [staged copies](#staged-fixtures) only
in the submitted prompt, leaving the serialized workflow untouched.

```powershell
python -I scripts/quality/update_titanic_cpu_coverage.py --check
```

The generator verifies the synthetic assets, appended graph and manifest.
Without `--check`, it regenerates those repository-owned fixtures; it never
reads or edits the maintainer's external working projection. Follow the edit
path above so these appended nodes survive subsequent frontend edits.

### Regional masks, color and vision features

The regional comparison slice uses two generated, registered 64 × 48 images.
Its CPU case creates full-surface and central-detail masks with stock mask
nodes, collects them in region-major order, resolves the priority overlap,
and measures the color change. No input files or model weights are needed:

```powershell
corepack yarn test:titanic -- --full --case cpu.region-comparison
```

Two independent cases exercise the real core model boundaries:

```powershell
corepack yarn test:titanic -- --full --case model.sam3-region-masks --allow-gpu --allow-models
corepack yarn test:titanic -- --full --case model.dinov3-region-features --allow-gpu --allow-models
```

The SAM3 case requires `sam3.1_multiplex_fp16.safetensors` in Core's checkpoint
inventory. `CheckpointLoaderSimple` supplies its MODEL and CLIP; its own
`CLIPTextEncode` conditioning feeds `SAM3_Detect`. The stock ComfyUI
`input/example.png`, copied into `fixtures/titanic-sam3/comfy-example.png`,
shows a person wearing a pink dress. The case asks for that dress and requires
a nonempty region. The detector uses `individual_masks=false` for one union
mask. Color stats compares this image with itself, so its zero color difference
is expected; an empty detection fails the case.

The DINOv3 case independently requires `dino_v3_vit_h.safetensors` in Core's
CLIP vision inventory. Core `CLIPVisionLoader` feeds two `LF_VisionPatchEncode`
nodes with `crop=none`; regional feature comparison uses the nonempty CPU
masks. Assertions inspect the encoder geometry, prefix-token count and
durable previews, then the weighted patch-cosine method and region JSON.
Preview-asset requirements count image references, while
`minimumLivePreviewCount` counts visible dataset entries. Text Region Masks
shows one Compare entry per image/region, Color Stats one overview plus one
entry per region, and Vision Patch Encode one entry per image; each Compare
entry can contain multiple images. Region Feature Similarity shows one Tree
record per region.
These cases require actual execution events from the changed LF nodes and
reject their cached execution. They never download weights. With no running,
coordinated Comfy service, offline fixture tests establish **inventory** only;
widget hydration and real SAM3/DINOv3 inference remain separate live checks.

### Generated face alignment and identity

The `model.face-align-identity` case uses two 512 x 512 portraits of the same
fictional adult, generated with Z-Image-Turbo. The model files, licence,
prompts, seed and sampler are recorded with the
[face fixtures](fixtures/titanic-face/README.md). Loader 676 is bound to that
directory at submission; the shared stock-example loader is unchanged.

```powershell
corepack yarn test:titanic -- --full --case model.face-align-identity --allow-models --save-payloads
```

Face Align (671) and Face Identity (672) use the installed `antelopev2`
InsightFace pack on CPU; the case never downloads it. It requires execution
events from both nodes, two live alignment Compare entries, their durable
preview images and a two-image identity receipt with cross-image cosine at
least 0.65. The threshold admits this fixture, not arbitrary identity claims.
The achieved gate must be `targeted-branch-execution`. On a warm service,
follow the cache and queue coordination guidance above.

### Texture tools

The texture slice reuses the SAM3 case's pinned stock example
(`fixtures/titanic-sam3/comfy-example.png`, node 654, bound the same way) and
needs no model:

```powershell
corepack yarn test:titanic -- --full --case cpu.texture-tools --accept-warm-cache --reset-cache
```

Stock `SolidMask` and `MaskComposite` nodes make a central square and a top
band. Masked Lab grade gives the square the band's colour, Detail transfer
restores the square's fine detail with the original as source and reference,
and Edge padding fills the rest of the image from the square. A flat,
unnormalised `LF_EmptyImage` normal (`A0A0E0`) goes through Normal map check and
repack from OpenGL to DirectX green. The case requires actual execution of all
four nodes and asserts their schemas and exact pixel counts.

`scripts/quality/update_titanic_texture_coverage.py` appended these nodes and
the case; `--check` verifies the canonical workflow and manifest still match
it, and `modules/tests/test_titanic_texture_fixture.py` runs the same settings
through the nodes offline.

### PNG with stored values

```powershell
corepack yarn test:titanic -- --full --case cpu.png-stored-values --accept-warm-cache --reset-cache
```

`LF_LoadPNG` (node 667) loads the same pinned stock example; its
`fixturePngSourceNodeIds` binding points it at the staged copy at run time. `LF_SavePNG` (node 668) writes it back at
16 bits. The case asserts both receipts' schemas, the example's size, colour
type and depth, and the 16-bit RGB write. `update_titanic_png_coverage.py`
appended them (`--check`), and `modules/tests/test_titanic_png_fixture.py`
proves offline that the written file holds the example's values exactly.

### Readers

The reading nodes' six cases read the texture case's before and after: the
pinned stock example (node 654) and Masked Lab grade 660's graded square
(mask 657, the top band 659).

```powershell
corepack yarn test:titanic -- --full --case cpu.inspection --case cpu.tone-readers --accept-warm-cache --reset-cache
corepack yarn test:titanic -- --full --case model.face-zones --allow-models --accept-warm-cache --reset-cache
corepack yarn test:titanic -- --full --case model.patch-probe --case model.intrinsic-layers --case model.speech --allow-gpu --allow-models --accept-warm-cache --reset-cache
```

- `cpu.inspection` (678 to 683): Image diff, Grade split and Luma ratio map of
  before against after, Region measure of both through a list (a box for the
  square and one for the band), and Plot chart's bars of the square's and the
  band's luma mean.
- `cpu.tone-readers` (684 to 692): the square and the band as a Text region
  masks set over the example, Tone profile before and after (after against
  before as its reference), and Region reads of the square against the band.
- `model.face-zones` (693, 694): Face zones of both generated portraits
  (loader 676's list, `antelopev2` on CPU) and Region reads of their zones.
- `model.patch-probe` (695 to 701): DINOv3 (loader 649) tokens of the example
  and its graded copy, mirrored as a second group, teach a probe that reads the
  same two frames and paints where they read as graded.
- `model.intrinsic-layers` (702): the installed release (`v21` under
  `models/intrinsic`) splits the example; nothing here fetches its weights.
- `model.speech` (703 to 707): two voices designed from words, the first
  converted onto the second, and Speech match of the converted line against
  that voice and its text; the four models load from Hugging Face's cache at
  their pinned revisions.

Region measure and Plot chart assert `minimumChartTabs`: the history payload's
chart datasets, and the live widget's tabs with a drawn chart. The speech
nodes assert `minimumAudioPreviewCount`: the payload's `audio` previews, each
fetched from `/view` and read as a RIFF WAVE file, and the audio controls the
live Masonry renders. Trees count their records with `minimumLivePreviewCount`.
`update_titanic_readers_coverage.py` appended the nodes and cases (`--check`),
and `modules/tests/test_titanic_readers_fixture.py` runs the two CPU cases'
settings through the real nodes offline.

### Sprite loop

```powershell
corepack yarn test:titanic -- --full --case cpu.sprite-loop --accept-warm-cache --reset-cache
```

Stock nodes alone draw a plain-background loop (708 to 714): four 128 × 128
frames of a key-green ground with a red 48 × 80 figure laid on them, and the
figure's matte joined beside it, as a background remover leaves a cutout.
Clean loop cutout (715) clears the ground, PixelOE pixelize (716) makes each
cleaned frame a 20-pixel-tall sprite, and Palette map (720) maps the sprites
onto a two-colour strip (717 to 719). The case requires actual execution of the
three nodes and asserts their schemas, the loop's frame count, the sprites'
height and the palette's colours. `update_titanic_sprite_coverage.py` appended
them (`--check`), and `modules/tests/test_titanic_sprite_fixture.py` proves
offline that the ground is cleared to the figure's own pixels in every frame and
that the sprites use the palette's colours alone.

### Animated grid

```powershell
corepack yarn test:titanic -- --full --case cpu.animated-grid --accept-warm-cache --reset-cache
```

Stock nodes alone draw two cells (723 to 726): a 64 × 32 atlas of a red frame
beside a blue one, and a white still, listed by Image list (727). Animated grid
(728) plays the atlas (`2x1`) looping beside the still and saves the board as
a WebP under `output/LF_Nodes/Titanic`, which its widget plays from ComfyUI's
output. The case requires actual execution of the node and asserts its
receipt's schema, its two board frames and its two columns.
`update_titanic_animated_grid_coverage.py` appended them (`--check`), and
`modules/tests/test_titanic_animated_grid_fixture.py` proves offline that the
atlas plays red then blue in its cell.

### Speech transcribe

```powershell
corepack yarn test:titanic -- --full --case model.speech-transcribe --allow-gpu --allow-models --accept-warm-cache --reset-cache
```

Speech transcribe (node 721) reads the two pinned
[generated lines](fixtures/titanic-speech/README.md); its
`fixtureSpeechSourceNodeIds` binding points it at the staged folder at run time. Whisper loads from Hugging Face's
cache at its pinned revision. The case asserts the receipt's schema, a tree of
both recordings and the first line's transcript word for word; JSON display 722
shows the receipt. `update_titanic_transcribe_coverage.py` appended them and
pins the two recordings in the manifest (`--check`), and
`modules/tests/test_titanic_transcribe_fixture.py` runs the node's settings
offline with Whisper stood in for.

Every `update_titanic_*_coverage.py` builds on `titanic_append.py`: the nodes
and links after the graph's last IDs, the drift check of an appended specimen
(narrowing each output's links to the specimen's own, since a later case may
consume them), the sanitizer's bytes and the manifest's lines.
`modules/tests/test_titanic_append.py` runs each script's `--check`.

## Optional full active-workflow diagnostic

```powershell
corepack yarn test:titanic -- --full `
  --allow-gpu `
  --allow-models `
  --allow-writes `
  --allow-unpinned-inputs `
  --allow-local-llm `
  --local-model-id <exact-model-key> `
  --local-instance-id <exact-loaded-instance-id> `
  --allow-interaction
```

Full execution is serial and fail-closed. It requires an idle queue and, by
default, a Comfy process launched with `--cache-none`; use
`--accept-warm-cache` only when cached coverage is intentionally acceptable.
Every active output belongs to exactly one reviewed case in
`titanic_cases.json`. The seven mode-2 provider/input branches remain explicit
policy `SKIPPED` entries and never masquerade as passes.

The fixed repository manifest pins the canonical workflow SHA-256, not only its node/link
counts, so a topology or widget change cannot inherit previously reviewed
resource grants. Custom manifests are intentionally unsupported: every
resource class is an exact reviewed value and unknown classes fail before any
service or queue interaction. Evidence records the manifest path, hash, size,
schema, and repository authority. A warm-cache exhaustive pass reports
`full-workflow-coverage`; only actual target execution may report
`full-workflow-execution`.

`--full --case <id>` is a **targeted branch execution**, not a full-workflow
pass. Its evidence records `requestedMode: "full"`, `mode: "targeted"`, the
selected case IDs, every granted authority flag, and the achieved gate. Only a
successful run that selected and passed every coverage case with execution
proven by `--cache-none` or exact target execution events may report
`achievedGate: "full-workflow-execution"` and `fullWorkflowPass: true`.

The image-editor case is a real model-backed transaction rather than a resume
smoke test. Playwright selects an input, opens Inpaint, applies deterministic
sampling controls, draws a physical canvas stroke, verifies the multipart
request and returned mask pixels, saves the edited snapshot, and only then
resumes the workflow. Its execution recorder is installed before submission.
For the exact owned prompt it requires nodes `463 → 441 → 442 → 449 → 450 →
455 → 418` to appear in Core's actual-work events and forbids every one from
the exact cache list. The downstream nodes must run after the interaction's
resume timestamp. Node 441's comparison history must carry the committed edit
at the rail ingress. Node 418's executed-event artifact URLs must separately
match its exact terminal-history URLs after the deliberately
appearance-changing filter chain. The gate also requires exact editing-session
JSON cleanup. The browser's live Comfy client ID is sent separately as
`caller_client_id` on recovery, processing, and completion requests; it is
never copied into or substituted for the dataset's immutable
`owner_client_id`. The evidence includes a wrong-owner exact-context recovery
probe, verifies that it returns no dataset, and proves that the pending,
recovered, and completed owners are unchanged.

Queue preflight, polling, and before/after history snapshots detect foreign
work; they are not an atomic lease. External coordination remains required.
On editor failure the harness waits only five seconds for an in-flight process
request, never releases a session while that request remains active, requests
only exact-prompt cancellation, preserves the exact context evidence, and
reports `ABORTED` when filesystem and recovery cleanup cannot be proven.

The local LLM/VLM nodes currently omit `model` from their OpenAI-compatible
requests. Consequently, the gate uses LM Studio's native `/api/v1/models`
catalogue and requires exactly one entry across all `loaded_instances`; its
parent model key must equal `--local-model-id`, its instance ID can be pinned
with `--local-instance-id`, and it must advertise vision support. The
OpenAI-compatible `/v1/models` endpoint is deliberately not used because LM
Studio can list every downloaded model there while JIT loading is enabled. The
gate does not unload a foreign model or choose one implicitly.

The separate `llm.local-lifecycle` case exercises `LF_LMSLoadModel`,
`LF_LocalChatCompletions`, both reviewed and review-disabled
`LF_H3PromptMaker` paths with two unequal-size image references, and
`LF_LMSUnloadModel`. The checked-in workflow keeps model and endpoint fields
portable; immediately before the owned frontend submission, the gate binds
`--local-model-id` and `--lm-studio-url` only to the manifest-declared nodes.
An unloaded downloaded model may be loaded by the case. Reusing an already
loaded model additionally requires `--local-instance-id`, making the exact
instance subject to unload explicit. The graph passes that loader-emitted ID
to the unload node, and the gate verifies after success that this model has no
resident instance. No global unload is issued.

## Outcomes and evidence

- `PASS`: submitted work reached terminal success and every declared history,
  artifact, interaction, and widget assertion passed.
- `FAIL`: prerequisites passed, but execution or an assertion failed.
- `BLOCKED`: required service, authority, fixture, model, or queue ownership is
  absent. Exit code `2` keeps this distinct from a green test.
- `SKIPPED`: the workflow itself intentionally disables that policy branch.
- `ABORTED`: owned work could not be terminalized safely.

Each run writes ignored evidence under `output/titanic-e2e/`: a
`lf.titanic-e2e.v1` `summary.json` and `junit.xml`. Each executed case hashes
the prompt captured at the frontend's actual `api.queuePrompt` boundary, then
requires that digest to match the prompt tuple in Core's exact
`/history/<promptId>` entry. The harness injects a fresh UUID through Core's
supported client-supplied `prompt_id` field, so even an identical concurrent
foreign prompt cannot be mistaken for owned work during uncertain-response
recovery. The prompt itself is never persisted, avoiding
accidental disclosure of workflow content or credentials. The earlier
`graphToPrompt()` hash is labeled hydration-only and is not execution proof.
