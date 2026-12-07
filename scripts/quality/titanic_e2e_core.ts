import { rm } from 'node:fs/promises';
import { dirname, isAbsolute, join, resolve } from 'node:path';

export type GateOutcome = 'PASS' | 'FAIL' | 'BLOCKED' | 'SKIPPED' | 'ABORTED';
export type HistoryClassification = 'success' | 'failure' | 'incomplete' | 'missing';
export type PostCancellationDisposition =
  | 'late-success'
  | 'late-failure'
  | 'cancelled'
  | 'wait';

export interface QueueSnapshot {
  running: Set<string>;
  pending: Set<string>;
  malformed: string[];
}

export interface ManifestCase {
  id: string;
  title: string;
  resourceClass: string;
  targets: number[];
  timeoutSeconds: number;
  interaction?: string;
  interactionNodeId?: number;
  execution?: {
    requiredNodeIds?: number[];
    forbiddenCachedNodeIds?: number[];
    requiredAfterInteractionNodeIds?: number[];
    committedEditIngressNodeId?: number;
    committedEditOutputNodeId?: number;
  };
  bindings?: {
    localModelIdNodeIds?: number[];
    localNativeChatNodeIds?: number[];
    fixtureGlbSourceNodeIds?: number[];
    fixtureLayerManifestNodeIds?: number[];
    fixtureImageSourceNodeIds?: number[];
    fixtureFaceSourceNodeIds?: number[];
    fixturePngSourceNodeIds?: number[];
    fixtureSpeechSourceNodeIds?: number[];
  };
  expect?: Record<
    string,
    {
      receiptSchema?: string;
      minimumPreviewCount?: number;
      minimumLivePreviewCount?: number;
      previewStorageType?: 'input' | 'output' | 'temp';
      previewKind?: 'image' | 'model-3d';
      minimumChartTabs?: number;
      minimumAudioPreviewCount?: number;
      forbidTopLevelJsonKeys?: string[];
      minimumStringLength?: number;
      forbiddenStringPrefixes?: string[];
      faceIdentity?: { minimumCrossCosine: number };
      requiredNamedValues?: Record<
        string,
        string | number | boolean | null
      >;
    }
  >;
}

export interface ExecutionTrace {
  promptId: string;
  started: boolean;
  terminalEvent: string | null;
  executedNodeIds: string[];
  uiExecutedNodeIds: string[];
  cachedNodeIds: string[];
  executingEvents: Array<{ nodeId: string; timestampMs: number }>;
  executedPreviewUrlsByNode: Record<string, string[]>;
}

export interface EditorClientBindingEvidence {
  callerClientId: unknown;
  contextId: unknown;
  pendingOwnerClientId: unknown;
  recoveredOwnerClientId: unknown;
  completedOwnerClientId: unknown;
  processCallerClientId: unknown;
  processContextId: unknown;
  updateCallerClientId: unknown;
  updateContextId: unknown;
  completedContextId: unknown;
  wrongOwnerRecoveryData: unknown;
}

export type TitanicRequestedMode = 'hydrate' | 'smoke' | 'full';
export type TitanicEffectiveMode = TitanicRequestedMode | 'targeted';
export type TitanicAchievedGate =
  | 'none'
  | 'inventory'
  | 'hydration'
  | 'targeted-branch-coverage'
  | 'targeted-branch-execution'
  | 'full-workflow-coverage'
  | 'full-workflow-execution';

export interface TitanicGateScope {
  requestedMode: TitanicRequestedMode;
  mode: TitanicEffectiveMode;
  caseIds: string[];
  selectedCoverageCaseIds: string[];
  allCoverageCasesSelected: boolean;
}

export interface TitanicManifest {
  schema: string;
  workflow: {
    id: string;
    expectedSha256: string;
    expectedNodeCount: number;
    expectedLinkCount: number;
  };
  smokeCases: ManifestCase[];
  coverageCases: ManifestCase[];
  coverageExemptions?: Array<{ type: string; nodeIds: number[]; reason: string }>;
  dormantNodeIds: number[];
  disabledNodes: Array<{ id: number; type: string; reason: string }>;
  fixtures?: Array<{ path: string; expectedSha256: string }>;
}

export interface FixturePromptBinding {
  nodeId: string;
  classType: string;
  input: string;
  value: string;
}

// region Staged fixtures
/**
 * The folder under ComfyUI's input that Titanic owns. The pack's nodes read only ComfyUI's own folders (never
 * custom_nodes), so before an executing run Titanic replaces this folder with fresh copies of the pack files the
 * workflow reads, and every prompt reads them from here, input-relative.
 */
export const TITANIC_STAGE_FOLDER = 'lf-titanic';

/**
 * How long the input folder's probe may take to come back through /view: an input folder on an external volume
 * waking from idle answered the first read past 10 s (5.4.0's release run).
 */
export const PROBE_VIEW_TIMEOUT_MS = 60_000;

/**
 * Remove a staged file or folder. On Windows ComfyUI's /view may hold a file it served open for an instant, and an
 * unlink is refused (EBUSY, EPERM) until it closes, so the removal tries again for up to 5 s before it throws.
 */
export const removeStaged = (path: string): Promise<void> =>
  rm(path, { recursive: true, force: true, maxRetries: 50, retryDelay: 100 });

/** Each pack file or folder the workflow reads (pack-relative) and its copy's place in the stage folder. */
export const TITANIC_STAGED_SOURCES: ReadonlyArray<{ source: string; staged: string }> = [
  { source: 'scripts/quality/fixtures/titanic-image', staged: 'titanic-image' },
  { source: 'scripts/quality/fixtures/titanic-cpu', staged: 'titanic-cpu' },
  { source: 'scripts/quality/fixtures/titanic-sam3', staged: 'titanic-sam3' },
  { source: 'scripts/quality/fixtures/titanic-face', staged: 'titanic-face' },
  { source: 'scripts/quality/fixtures/titanic-speech', staged: 'titanic-speech' },
  { source: 'scripts/quality/fixtures/titanic-motion', staged: 'titanic-motion' },
  { source: 'web/deploy/assets/svg', staged: 'pack/svg' },
  { source: 'package.json', staged: 'pack/package.json' },
  { source: 'modules/nodes/seeds/sequential_seeds_generator.py', staged: 'pack/sequential_seeds_generator.py' },
];

/** The input-relative path of a pack file's staged copy, or null when Titanic stages nothing for it. */
export const stagedInputPath = (packPath: string): string | null => {
  const normalized = packPath.replaceAll('\\', '/');
  for (const { source, staged } of TITANIC_STAGED_SOURCES) {
    if (normalized === source || normalized.startsWith(`${source}/`)) {
      return `${TITANIC_STAGE_FOLDER}/${staged}${normalized.slice(source.length)}`;
    }
  }
  return null;
};

export interface TitanicPathInput {
  nodeId: string;
  classType: string;
  input: string;
  /** The value E2E.json saves, which the compiled prompt must still hold. */
  saved: string;
  /** The pack file it means; null when Titanic stages none, so the node must stay out of every prompt. */
  packPath: string | null;
  /** The input is a JSON document and the path is its `root`. */
  jsonRoot?: boolean;
}

// E2E.json saves some paths from ComfyUI's folder (where the pack used to be readable) and some from the pack's.
const fromComfy = (packPath: string) => ({ saved: `custom_nodes/lf-nodes/${packPath}`, packPath });
const fromPack = (packPath: string) => ({ saved: packPath, packPath });

/** Every node input of E2E.json that names a file, and the pack file it means. */
export const TITANIC_PATH_INPUTS: ReadonlyArray<TitanicPathInput> = [
  ...['93', '100', '103'].map((nodeId) => ({ nodeId, classType: 'LF_LoadImages', input: 'dir',
    ...fromComfy('scripts/quality/fixtures/titanic-image') })),
  { nodeId: '481', classType: 'LF_LoadFileOnce', input: 'dir', ...fromComfy('scripts/quality/fixtures/titanic-image') },
  ...['240', '241'].map((nodeId) => ({ nodeId, classType: 'LF_LoadFileOnce', input: 'dir',
    ...fromComfy('web/deploy/assets/svg') })),
  { nodeId: '244', classType: 'LF_LoadLocalJSON', input: 'url', ...fromComfy('package.json') },
  { nodeId: '363', classType: 'LF_RegionExtractor', input: 'dir',
    ...fromComfy('modules/nodes/seeds/sequential_seeds_generator.py') },
  { nodeId: '612', classType: 'LF_ApplyTextureToGLB', input: 'source_glb', saved: 'titanic-cpu/synthetic.glb',
    packPath: 'scripts/quality/fixtures/titanic-cpu/synthetic.glb' },
  { nodeId: '622', classType: 'LF_WriteJSON', input: 'ui_widget', jsonRoot: true,
    ...fromPack('scripts/quality/fixtures/titanic-cpu') },
  { nodeId: '654', classType: 'LF_LoadImages', input: 'dir', ...fromPack('scripts/quality/fixtures/titanic-sam3') },
  { nodeId: '667', classType: 'LF_LoadPNG', input: 'image',
    ...fromPack('scripts/quality/fixtures/titanic-sam3/comfy-example.png') },
  { nodeId: '669', classType: 'LF_VideoToMotion', input: 'video_path',
    saved: 'scripts/quality/fixtures/motion/source.mp4', packPath: null },
  { nodeId: '676', classType: 'LF_LoadImages', input: 'dir', ...fromPack('scripts/quality/fixtures/titanic-face') },
  ...([['motion_file', 'motion.json'], ['glb_path', 'rig.glb'], ['bone_map_path', 'bone-map.json']] as const)
    .map(([input, file]) => ({ nodeId: '677', classType: 'LF_RetargetMotion', input,
      ...fromPack(`scripts/quality/fixtures/titanic-motion/${file}`) })),
  { nodeId: '721', classType: 'LF_SpeechTranscribe', input: 'dir',
    ...fromPack('scripts/quality/fixtures/titanic-speech') },
];

// What each case-declared fixture node must be, beyond its path.
const CASE_FIXTURE_NODES: Record<string, { what: string; classType: string; inputs?: Record<string, unknown> }> = {
  fixtureGlbSourceNodeIds: { what: 'GLB', classType: 'LF_ApplyTextureToGLB' },
  fixtureLayerManifestNodeIds: { what: 'layer', classType: 'LF_WriteJSON' },
  fixtureImageSourceNodeIds: { what: 'image', classType: 'LF_LoadImages',
    inputs: { load_cap: 1, subdir: false, dummy_output: false, copy_into_input_dir: false } },
  fixturePngSourceNodeIds: { what: 'PNG', classType: 'LF_LoadPNG' },
  fixtureFaceSourceNodeIds: { what: 'face', classType: 'LF_LoadImages',
    inputs: { load_cap: 2, subdir: false, dummy_output: false, copy_into_input_dir: false } },
  fixtureSpeechSourceNodeIds: { what: 'speech', classType: 'LF_SpeechTranscribe', inputs: { subdir: false } },
};

const jsonRootOf = (value: unknown): unknown => {
  if (typeof value !== 'string' || !value.trimStart().startsWith('{')) return undefined;
  try {
    return JSON.parse(value)?.root;
  } catch {
    return undefined;
  }
};

// A value that still names the pack's own files, from ComfyUI's folder or the pack's.
const PACK_PATH = /^(?:custom_nodes[\\/]|scripts[\\/]quality[\\/])/;

/**
 * The prompt inputs that read Titanic's staged copies instead of the pack's files, without editing serialized
 * widgets: every path input of {@link TITANIC_PATH_INPUTS} the prompt holds (a disabled or bypassed node is compiled
 * out), checked against E2E.json's saved value, plus the case's own fixture nodes checked for what the case relies on.
 *
 * Throws when a node drifted, when a node whose file Titanic does not stage is in the prompt, or when any input
 * would still read the pack's files.
 */
export const buildFixturePromptBindings = (
  prompt: Record<string, any>,
  bindings: ManifestCase['bindings'],
): FixturePromptBinding[] => {
  for (const [key, ids] of Object.entries(bindings ?? {})) {
    const expected = CASE_FIXTURE_NODES[key];
    if (!expected) continue;
    for (const id of ids as number[]) {
      const node = prompt[String(id)];
      const flagsHold = Object.entries(expected.inputs ?? {}).every(([name, value]) => node?.inputs?.[name] === value);
      const staged = TITANIC_PATH_INPUTS.some((entry) => entry.nodeId === String(id) && entry.packPath);
      if (node?.class_type !== expected.classType || !flagsHold || !staged) {
        throw new Error(`${expected.what} fixture binding node ${id} drifted`);
      }
    }
  }
  const result: FixturePromptBinding[] = [];
  for (const entry of TITANIC_PATH_INPUTS) {
    const node = prompt[entry.nodeId];
    if (!node) continue;
    const raw = node.inputs?.[entry.input];
    const current = entry.jsonRoot ? jsonRootOf(raw) : raw;
    if (node.class_type !== entry.classType || current !== entry.saved) {
      throw new Error(`fixture path node ${entry.nodeId} ${entry.classType}.${entry.input} drifted from E2E.json's ` +
        `saved value ${JSON.stringify(entry.saved)}`);
    }
    const staged = entry.packPath ? stagedInputPath(entry.packPath) : null;
    if (!staged) {
      throw new Error(`node ${entry.nodeId} ${entry.classType} reads ${entry.saved}, which Titanic does not stage; ` +
        'keep it disabled or stage its file');
    }
    result.push({ nodeId: entry.nodeId, classType: entry.classType, input: entry.input,
      value: entry.jsonRoot ? JSON.stringify({ ...JSON.parse(raw), root: staged }) : staged });
  }
  const unstaged = Object.entries(prompt).flatMap(([nodeId, node]) =>
    Object.entries((node?.inputs ?? {}) as Record<string, unknown>).flatMap(([input, value]) => {
      const bound = result.find((binding) => binding.nodeId === nodeId && binding.input === input)?.value ?? value;
      return [bound, jsonRootOf(bound)]
        .filter((path): path is string => typeof path === 'string' && PACK_PATH.test(path))
        .map((path) => `node ${nodeId} ${node?.class_type}.${input} = ${path}`);
    }));
  if (unstaged.length) {
    throw new Error(`prompt inputs still read the pack's own files, which its nodes refuse; add them to ` +
      `TITANIC_PATH_INPUTS: ${unstaged.join('; ')}`);
  }
  return result;
};

export interface ComfyInputDir {
  dir: string;
  /** How the folder was found, for the run's summary. */
  source: string;
}

// argparse's last occurrence wins, as `--name value` or `--name=value`.
const argValue = (argv: string[], name: string): string | undefined => {
  let value: string | undefined;
  argv.forEach((arg, index) => {
    if (arg === name) value = argv[index + 1];
    else if (arg.startsWith(`${name}=`)) value = arg.slice(name.length + 1);
  });
  return value;
};

/**
 * ComfyUI's input folder, where Titanic stages its fixtures: the one named explicitly, else the one the running
 * ComfyUI's argv implies (`--input-directory`, `--base-directory`, or `input` beside its main.py, as ComfyUI's
 * folder_paths decides), else, when its main.py was given relative, the ComfyUI folder holding this pack if that
 * holds main.py. The caller proves the folder is the server's before writing to it.
 *
 * Throws, naming the reason, when the folder cannot be determined.
 */
export const resolveComfyInputDir = (
  argv: string[] | null,
  explicit: string | undefined,
  packRoot: string,
  isFile: (path: string) => boolean,
): ComfyInputDir => {
  const unknown = (reason: string) =>
    new Error(`ComfyUI's input folder is unknown: ${reason}; pass --comfy-input-dir <absolute folder>`);
  if (explicit) {
    if (!isAbsolute(explicit)) throw unknown(`--comfy-input-dir ${explicit} is not absolute`);
    return { dir: resolve(explicit), source: '--comfy-input-dir' };
  }
  if (!argv) throw unknown("/system_stats reports no argv naming ComfyUI's main.py");
  // ComfyUI makes a relative folder absolute against its own working folder, which /system_stats does not report.
  const input = argValue(argv, '--input-directory');
  if (input !== undefined) {
    if (!isAbsolute(input)) throw unknown(`ComfyUI was started with a relative --input-directory ${input}`);
    return { dir: resolve(input), source: 'ComfyUI --input-directory' };
  }
  const base = argValue(argv, '--base-directory');
  if (base !== undefined) {
    if (!isAbsolute(base)) throw unknown(`ComfyUI was started with a relative --base-directory ${base}`);
    return { dir: join(resolve(base), 'input'), source: 'ComfyUI --base-directory' };
  }
  const main = argv.find(isComfyMainPath);
  if (!main) throw unknown("/system_stats' argv names no main.py");
  if (isAbsolute(main)) return { dir: join(dirname(resolve(main)), 'input'), source: "ComfyUI's main.py" };
  const comfyRoot = resolve(packRoot, '..', '..');
  if (!isFile(join(comfyRoot, 'main.py'))) {
    throw unknown(`ComfyUI's main.py is relative (${main}) and ${comfyRoot}, which holds this pack, has no main.py`);
  }
  return { dir: join(comfyRoot, 'input'), source: 'the ComfyUI folder holding this pack' };
};
// endregion

const asRecord = (value: unknown): Record<string, unknown> | null =>
  value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

export interface TitanicPayloads {
  schema: 'lf.titanic-payloads.v1';
  caseId: string;
  nodes: Array<{ nodeId: string; nodeType: string; ui: Record<string, unknown> }>;
}

/** Select final UI only; submitted inputs and unrelated history never leave memory. */
export const buildCasePayloads = (
  manifestCase: ManifestCase,
  submittedPrompt: Record<string, unknown> | null,
  historyEntry: unknown,
): TitanicPayloads => {
  const outputs = asRecord(asRecord(historyEntry)?.outputs);
  const errors: string[] = [];
  const nodes: TitanicPayloads['nodes'] = [];
  for (const id of new Set(manifestCase.execution?.requiredNodeIds ?? [])) {
    const nodeId = String(id);
    const nodeType = asRecord(submittedPrompt?.[nodeId])?.class_type;
    const ui = asRecord(outputs?.[nodeId]) ?? {};
    if (typeof nodeType !== 'string' || !nodeType.trim()) {
      errors.push(`node ${nodeId} has no submitted class_type`);
    }
    if (typeof nodeType === 'string' && nodeType.trim()) {
      nodes.push({ nodeId, nodeType, ui });
    }
  }
  if (errors.length) {
    throw new Error(`payload capture for ${manifestCase.id}: ${errors.join('; ')}`);
  }
  return { schema: 'lf.titanic-payloads.v1', caseId: manifestCase.id, nodes };
};

const isComfyMainPath = (value: string): boolean =>
  /(?:^|[\\/])main\.py$/i.test(value);

export const findComfyArgv = (value: unknown): string[] | null => {
  if (Array.isArray(value)) {
    for (const item of value) {
      const found = findComfyArgv(item);
      if (found) return found;
    }
    return null;
  }

  const record = asRecord(value);
  if (!record) return null;

  const argv = record.argv;
  if (
    Array.isArray(argv) &&
    argv.every((item) => typeof item === 'string') &&
    argv.some(isComfyMainPath)
  ) {
    return argv as string[];
  }

  for (const item of Object.values(record)) {
    const found = findComfyArgv(item);
    if (found) return found;
  }
  return null;
};

export const comfyArtifactKey = (value: unknown): string => {
  const raw = String(value ?? '');
  try {
    const url = new URL(raw, 'http://127.0.0.1');
    if (url.pathname !== '/view' && url.pathname !== '/api/view') return `${url.pathname}${url.search}`;
    const params = new URLSearchParams();
    for (const key of ['filename', 'type', 'subfolder']) {
      params.set(key, url.searchParams.get(key) ?? '');
    }
    return `/view?${params.toString()}`;
  } catch {
    return raw;
  }
};

export const validateEditorClientBinding = (
  evidence: EditorClientBindingEvidence,
): string[] => {
  const callerClientId =
    typeof evidence.callerClientId === 'string'
      ? evidence.callerClientId.trim()
      : '';
  if (!callerClientId) {
    return ['image editor has no connected Comfy caller client id'];
  }
  const contextId =
    typeof evidence.contextId === 'string' ? evidence.contextId.trim() : '';
  if (!contextId) {
    return ['image editor has no exact editing context id'];
  }

  const errors: string[] = [];
  for (const [label, value] of [
    ['pending dataset owner', evidence.pendingOwnerClientId],
    ['recovered dataset owner', evidence.recoveredOwnerClientId],
    ['completed dataset owner', evidence.completedOwnerClientId],
    ['process-image caller', evidence.processCallerClientId],
    ['update-json caller', evidence.updateCallerClientId],
  ] as const) {
    if (value !== callerClientId) {
      errors.push(
        `${label} ${JSON.stringify(value)} does not match connected client ${JSON.stringify(callerClientId)}`,
      );
    }
  }
  if (evidence.wrongOwnerRecoveryData !== null) {
    errors.push('wrong-owner edit-dataset recovery returned session data');
  }
  for (const [label, value] of [
    ['process-image context', evidence.processContextId],
    ['update-json context', evidence.updateContextId],
    ['completed dataset context', evidence.completedContextId],
  ] as const) {
    if (value !== contextId) {
      errors.push(
        `${label} ${JSON.stringify(value)} does not match exact context ${JSON.stringify(contextId)}`,
      );
    }
  }
  return errors;
};

export const executionEventNodeId = (
  eventType: string,
  detail: unknown,
): string | null => {
  if (
    eventType === 'executing' &&
    (typeof detail === 'string' || typeof detail === 'number')
  ) {
    return String(detail);
  }
  const record = asRecord(detail);
  const node = record?.node ?? record?.display_node;
  return typeof node === 'string' || typeof node === 'number'
    ? String(node)
    : null;
};

export const describeGateScope = (
  requestedMode: TitanicRequestedMode,
  caseIds: string[],
  coverageCaseIds: string[],
): TitanicGateScope => {
  const selectedCoverageCaseIds =
    requestedMode === 'full'
      ? caseIds.length
        ? coverageCaseIds.filter((id) => caseIds.includes(id))
        : [...coverageCaseIds]
      : [];
  const allCoverageCasesSelected =
    requestedMode === 'full' &&
    caseIds.length === 0 &&
    selectedCoverageCaseIds.length === coverageCaseIds.length;
  return {
    requestedMode,
    mode: requestedMode === 'full' && caseIds.length > 0 ? 'targeted' : requestedMode,
    caseIds: [...caseIds],
    selectedCoverageCaseIds,
    allCoverageCasesSelected,
  };
};

export const determineAchievedGate = (
  scope: TitanicGateScope,
  results: Array<{ id: string; outcome: GateOutcome }>,
  executionProven = false,
): TitanicAchievedGate => {
  const byId = new Map(results.map((result) => [result.id, result.outcome]));
  if (byId.get('inventory') !== 'PASS') return 'none';
  if (byId.get('hydration') !== 'PASS') return 'inventory';

  const selectedCaseIds =
    scope.requestedMode === 'smoke'
      ? results
          .filter(
            (result) =>
              !['inventory', 'hydration', 'workflow-immutability', 'cold-cache'].includes(
                result.id,
              ) &&
              !result.id.startsWith('disabled.'),
          )
          .map((result) => result.id)
      : scope.selectedCoverageCaseIds;
  if (!selectedCaseIds.length) return 'hydration';
  if (!selectedCaseIds.every((id) => byId.get(id) === 'PASS')) return 'hydration';
  if (byId.get('workflow-immutability') !== 'PASS') return 'hydration';
  if (scope.allCoverageCasesSelected) {
    return executionProven ? 'full-workflow-execution' : 'full-workflow-coverage';
  }
  return executionProven ? 'targeted-branch-execution' : 'targeted-branch-coverage';
};

export const extractHistoryPrompt = (
  historyEntry: Record<string, unknown>,
  promptId: string,
): Record<string, unknown> | null => {
  const promptTuple = historyEntry.prompt;
  if (!Array.isArray(promptTuple) || promptTuple[1] !== promptId) return null;
  return asRecord(promptTuple[2]);
};

export const normalizeExecutionTargetIds = (value: unknown): string[] | null => {
  if (!Array.isArray(value)) return null;
  const normalized: string[] = [];
  const seen = new Set<string>();
  for (const candidate of value) {
    if (typeof candidate !== 'string' && typeof candidate !== 'number') return null;
    const id = String(candidate);
    if (!id || seen.has(id)) return null;
    seen.add(id);
    normalized.push(id);
  }
  return normalized.sort((left, right) => left.localeCompare(right, undefined, { numeric: true }));
};

export const selectOwnedSubmissionPromptId = (
  capturedPromptId: unknown,
  contentBoundPromptIds: string[],
): string | null => {
  if (typeof capturedPromptId === 'string' && capturedPromptId.length > 0) {
    return capturedPromptId;
  }
  return contentBoundPromptIds.length === 1 ? contentBoundPromptIds[0] : null;
};

export const extractHistoryExecutionTargets = (
  historyEntry: Record<string, unknown>,
  promptId: string,
): string[] | null => {
  const promptTuple = historyEntry.prompt;
  if (!Array.isArray(promptTuple) || promptTuple[1] !== promptId) return null;
  return normalizeExecutionTargetIds(promptTuple[4]);
};

export const extractDatasetCellPreviewUrl = (
  nodeOutput: unknown,
  rowIndex: number,
  cellId: string,
): string | null => {
  const output = asRecord(nodeOutput);
  const lfOutput = output?.lf_output;
  if (!Array.isArray(lfOutput) || lfOutput.length !== 1) return null;
  const payload = asRecord(lfOutput[0]);
  const dataset = asRecord(payload?.dataset);
  const nodes = dataset?.nodes;
  if (!Array.isArray(nodes) || !Number.isInteger(rowIndex) || rowIndex < 0) return null;
  const row = asRecord(nodes[rowIndex]);
  const cells = asRecord(row?.cells);
  const cell = asRecord(cells?.[cellId]);
  for (const key of ['lfValue', 'value']) {
    const candidate = cell?.[key];
    if (typeof candidate === 'string' && candidate.startsWith('/view?')) return candidate;
  }
  return null;
};

export const validateExecutionTrace = (
  manifestCase: ManifestCase,
  trace: ExecutionTrace,
  interactionResumedAt?: number,
): string[] => {
  const errors: string[] = [];
  const executed = new Set(trace.executedNodeIds);
  const cached = new Set(trace.cachedNodeIds);
  for (const nodeId of manifestCase.execution?.requiredNodeIds ?? []) {
    const id = String(nodeId);
    if (!executed.has(id)) {
      errors.push(`node ${id} was not observed executing for prompt ${trace.promptId}`);
    }
  }
  for (const nodeId of manifestCase.execution?.forbiddenCachedNodeIds ?? []) {
    const id = String(nodeId);
    if (cached.has(id)) {
      errors.push(`node ${id} was served from cache for prompt ${trace.promptId}`);
    }
  }
  if (
    (manifestCase.execution?.requiredAfterInteractionNodeIds?.length ?? 0) > 0 &&
    (!Number.isFinite(interactionResumedAt) || Number(interactionResumedAt) <= 0)
  ) {
    errors.push('interaction resume timestamp is absent from execution evidence');
  } else {
    for (const nodeId of manifestCase.execution?.requiredAfterInteractionNodeIds ?? []) {
      const event = trace.executingEvents.find(
        (candidate) =>
          candidate.nodeId === String(nodeId) &&
          candidate.timestampMs >= Number(interactionResumedAt),
      );
      if (!event) {
        errors.push(`node ${nodeId} was not observed executing after interaction resume`);
      }
    }
  }
  if (!trace.started) {
    errors.push(`execution_start was not observed for prompt ${trace.promptId}`);
  }
  if (trace.terminalEvent !== 'execution_success') {
    errors.push(
      `execution_success was not observed for prompt ${trace.promptId} (saw ${trace.terminalEvent ?? 'no terminal event'})`,
    );
  }
  return errors;
};

const promptIdFromQueueEntry = (value: unknown): string | null => {
  if (Array.isArray(value)) {
    return typeof value[1] === 'string' && value[1].length > 0
      ? value[1]
      : null;
  }
  const record = asRecord(value);
  if (!record) return null;
  for (const key of ['prompt_id', 'promptId', 'id']) {
    if (typeof record[key] === 'string' && record[key].length > 0) {
      return record[key] as string;
    }
  }
  return null;
};

export const parseQueueSnapshot = (value: unknown): QueueSnapshot => {
  const snapshot: QueueSnapshot = {
    running: new Set<string>(),
    pending: new Set<string>(),
    malformed: [],
  };
  const record = asRecord(value);
  if (!record) {
    snapshot.malformed.push('queue response is not an object');
    return snapshot;
  }

  for (const [key, target] of [
    ['queue_running', snapshot.running],
    ['queue_pending', snapshot.pending],
  ] as const) {
    const entries = record[key];
    if (!Array.isArray(entries)) {
      snapshot.malformed.push(`${key} is not an array`);
      continue;
    }
    entries.forEach((entry, index) => {
      const promptId = promptIdFromQueueEntry(entry);
      if (promptId) target.add(promptId);
      else snapshot.malformed.push(`${key}[${index}] has no prompt id`);
    });
  }
  return snapshot;
};

export const queueIds = (snapshot: QueueSnapshot): Set<string> =>
  new Set([...snapshot.running, ...snapshot.pending]);

export const unwrapHistoryEntry = (
  value: unknown,
  promptId: string,
): Record<string, unknown> | null => {
  const record = asRecord(value);
  if (!record) return null;
  const nested = asRecord(record[promptId]);
  if (nested) return nested;
  return 'status' in record || 'outputs' in record ? record : null;
};

export const classifyHistoryEntry = (
  entry: Record<string, unknown> | null,
): HistoryClassification => {
  if (!entry) return 'missing';
  const status = asRecord(entry.status);
  if (!status) return 'incomplete';
  const statusString = String(status.status_str ?? '').toLowerCase();
  const completed = status.completed === true;
  if (completed && ['success', 'completed'].includes(statusString)) {
    return 'success';
  }
  if (
    completed ||
    ['error', 'failed', 'failure', 'interrupted', 'cancelled', 'canceled'].includes(
      statusString,
    )
  ) {
    return 'failure';
  }
  return 'incomplete';
};

export const classifyPostCancellation = (
  history: HistoryClassification,
  queueHasOwnedPrompt: boolean,
  queueMalformed: boolean,
  cancellationAcknowledged: boolean,
): PostCancellationDisposition => {
  if (queueMalformed || queueHasOwnedPrompt) return 'wait';
  if (history === 'success') return 'late-success';
  if (history === 'failure') return 'late-failure';
  return cancellationAcknowledged ? 'cancelled' : 'wait';
};

export const timedOutTerminalClassification = (
  disposition: PostCancellationDisposition,
): 'timeout' | null => (disposition === 'wait' ? null : 'timeout');

export const validateCoverage = (
  manifest: TitanicManifest,
  activeOutputIds: Array<number | string>,
): string[] => {
  const errors: string[] = [];
  const active = new Set(activeOutputIds.map(String));
  const seen = new Map<string, string>();
  for (const manifestCase of manifest.coverageCases) {
    for (const target of manifestCase.targets) {
      const key = String(target);
      const previous = seen.get(key);
      if (previous) {
        errors.push(`output ${key} is assigned to both ${previous} and ${manifestCase.id}`);
      } else {
        seen.set(key, manifestCase.id);
      }
    }
  }
  for (const target of seen.keys()) {
    if (!active.has(target)) errors.push(`manifest output ${target} is not active`);
  }
  for (const target of active) {
    if (!seen.has(target)) errors.push(`active output ${target} is unclassified`);
  }
  return errors.sort();
};

/** Static target ancestry only; live execution requires separate trace evidence. */
export const validateLfNodeCoverage = (
  workflow: {
    nodes: Array<{ id: number | string; type: string; mode?: number }>;
    links: Array<Array<number | string>>;
    extra?: { ue_links?: Array<{ downstream: number | string; upstream: number | string }> };
  },
  manifest: Pick<TitanicManifest, 'coverageCases' | 'coverageExemptions' | 'disabledNodes'>,
  publishedTypes: Iterable<string>,
): string[] => {
  const published = new Set(publishedTypes);
  const nodes = new Map(workflow.nodes.map((node) => [String(node.id), node]));
  const parents = new Map<string, string[]>();
  const addParent = (downstream: number | string, upstream: number | string) => {
    const key = String(downstream);
    parents.set(key, [...(parents.get(key) ?? []), String(upstream)]);
  };
  workflow.links.forEach((link) => addParent(link[3], link[1]));
  workflow.extra?.ue_links?.forEach((link) => addParent(link.downstream, link.upstream));
  const errors: string[] = [];
  const reached = new Set<string>();
  const pending = manifest.coverageCases.flatMap((item) => item.targets.map(String));
  while (pending.length) {
    const id = pending.pop()!;
    if (reached.has(id)) continue;
    const node = nodes.get(id);
    if (!node) {
      // Link integrity is separate; an absent endpoint covers no type.
      continue;
    }
    if (node.mode === 2) continue;
    reached.add(id);
    pending.push(...(parents.get(id) ?? []));
  }
  const covered = new Set([...reached].map((id) => nodes.get(id)!.type));
  for (const type of new Set(workflow.nodes.map((node) => node.type))) {
    if (type.startsWith('LF_') && !published.has(type)) {
      errors.push(`Workflow uses unknown LF node type ${type}`);
    }
  }
  const exemptions = [...(manifest.coverageExemptions ?? [])];
  for (const disabled of manifest.disabledNodes) {
    exemptions.push({ ...disabled, nodeIds: [disabled.id] });
    if (nodes.get(String(disabled.id))?.mode !== 2) {
      errors.push(`Disabled coverage node ${disabled.id} is not mode 2`);
    }
  }
  const exempted = new Set<string>();
  for (const exemption of exemptions) {
    const type = exemption.type;
    if (!exemption.reason.trim()) errors.push(`Coverage exemption for ${type} requires a reason`);
    if (!published.has(type)) errors.push(`Coverage exemption uses unknown LF node type ${type}`);
    const actualIds = workflow.nodes.filter((node) => node.type === type).map((node) => String(node.id)).sort();
    const exemptIds = [...new Set(exemption.nodeIds.map(String))].sort();
    if (JSON.stringify(actualIds) !== JSON.stringify(exemptIds)) {
      errors.push(`Coverage exemption node IDs do not match ${type}`);
    }
    if (covered.has(type)) errors.push(`Coverage exemption for ${type} is already reachable`);
    exempted.add(type);
  }
  for (const type of published) {
    if (!covered.has(type) && !exempted.has(type)) {
      errors.push(`LF node type ${type} is not reachable from coverage targets and has no exemption`);
    }
  }
  return [...new Set(errors)].sort();
};

const visit = (value: unknown, visitor: (record: Record<string, unknown>) => void) => {
  if (Array.isArray(value)) {
    value.forEach((item) => visit(item, visitor));
    return;
  }
  const record = asRecord(value);
  if (!record) return;
  visitor(record);
  Object.values(record).forEach((item) => visit(item, visitor));
};

export const collectReceiptSchemas = (value: unknown): Set<string> => {
  const schemas = new Set<string>();
  visit(value, (record) => {
    if (typeof record.schema === 'string' && record.schema.startsWith('lf.')) {
      schemas.add(record.schema);
    }
  });
  return schemas;
};

const stockModelPreviewUrl = (record: Record<string, unknown>): string | null => {
  const result = record.result;
  if (!Array.isArray(result) || typeof result[0] !== 'string') return null;
  const match = /^(preview3d_advanced_[A-Za-z0-9_-]+\.glb) \[(temp|input|output)\]$/.exec(result[0]);
  if (!match) return null;
  return `/view?${new URLSearchParams({ filename: match[1], type: match[2] })}`;
};

export const validatePreviewAssetBytes = (
  kind: 'image' | 'model-3d' | 'audio',
  contentType: string,
  bytes: Uint8Array,
): string[] => {
  if (kind === 'audio') {
    const riff = bytes.byteLength >= 12 &&
      new TextDecoder().decode(bytes.subarray(0, 4)) === 'RIFF' &&
      new TextDecoder().decode(bytes.subarray(8, 12)) === 'WAVE';
    return [
      ...(!contentType.startsWith('audio/') ? [`preview is not audio (${contentType || 'missing content-type'})`] : []),
      ...(!riff ? ['audio preview is not a RIFF WAVE file'] : []),
    ];
  }
  if (kind === 'image') {
    return [
      ...(!contentType.startsWith('image/') ? [`preview is not an image (${contentType || 'missing content-type'})`] : []),
      ...(bytes.byteLength === 0 ? ['preview is empty'] : []),
    ];
  }
  if (bytes.byteLength < 28) return ['3D preview has an invalid GLB 2 header or declared length'];
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2 ||
      view.getUint32(8, true) !== bytes.byteLength) {
    return ['3D preview has an invalid GLB 2 header or declared length'];
  }
  return [];
};

export interface LivePreviewWidget {
  nodeId: number;
  kind: 'image' | 'model-3d';
  found: boolean;
  hasElement: boolean;
  previewCount: number;
  /** Tabs of a chart widget that drew a dataset (lf-chart beside its tab bar). */
  chartTabCount?: number;
  /** Audio controls a Masonry widget rendered with a source. */
  audioCount?: number;
  modelLoaded?: boolean;
  modelUrl?: string;
}

export const validateLivePreviewWidget = (
  nodeId: string,
  expectation: NonNullable<ManifestCase['expect']>[string],
  live: LivePreviewWidget | undefined,
  historyPreviewUrls: string[] = [],
): string[] => {
  const kind = expectation.previewKind ?? 'image';
  if (!live?.found || !live.hasElement || live.kind !== kind) {
    return [`node ${nodeId} live ${kind === 'model-3d' ? 'native 3D viewport' : 'ui_widget'} is not hydrated`];
  }
  if (kind === 'model-3d' && (!live.modelLoaded || !live.modelUrl ||
      !historyPreviewUrls.some((url) => comfyArtifactKey(url) === comfyArtifactKey(live.modelUrl)))) {
    return [`node ${nodeId} live native 3D viewport has not loaded its terminal-history model`];
  }
  const minimumLivePreviewCount = expectation.minimumLivePreviewCount ?? expectation.minimumPreviewCount;
  if (kind === 'image' && minimumLivePreviewCount !== undefined &&
      live.previewCount < minimumLivePreviewCount) {
    return [`node ${nodeId} live widget has ${live.previewCount} previews; expected at least ${minimumLivePreviewCount}`];
  }
  const errors: string[] = [];
  if (expectation.minimumChartTabs !== undefined && (live.chartTabCount ?? 0) < expectation.minimumChartTabs) {
    errors.push(`node ${nodeId} live chart has ${live.chartTabCount ?? 0} drawn tabs; expected at least ${expectation.minimumChartTabs}`);
  }
  if (expectation.minimumAudioPreviewCount !== undefined &&
      (live.audioCount ?? 0) < expectation.minimumAudioPreviewCount) {
    errors.push(`node ${nodeId} live widget plays ${live.audioCount ?? 0} audio previews; expected at least ${expectation.minimumAudioPreviewCount}`);
  }
  return errors;
};

/** Audio previews LF's Masonry plays: ``audio`` lists of ``{filename, subfolder, type}`` in an LF payload. */
export const collectAudioPreviews = (value: unknown): Array<{ filename: string; subfolder: string; type: string }> => {
  const files: Array<{ filename: string; subfolder: string; type: string }> = [];
  visit(value, (record) => {
    if (!Array.isArray(record.audio)) return;
    for (const item of record.audio) {
      const file = asRecord(item);
      if (typeof file?.filename === 'string' && file.filename && typeof file.subfolder === 'string' &&
          typeof file.type === 'string') {
        files.push({ filename: file.filename, subfolder: file.subfolder, type: file.type });
      }
    }
  });
  return files;
};

export const audioPreviewUrl = (file: { filename: string; subfolder: string; type: string }): string =>
  `/view?${new URLSearchParams({ filename: file.filename, subfolder: file.subfolder, type: file.type })}`;

/** Chart datasets in an LF payload's ``datasets`` record (a tab each), counted when they hold nodes. */
export const countChartDatasets = (value: unknown): number => {
  let count = 0;
  visit(value, (record) => {
    const datasets = asRecord(record.datasets);
    if (!datasets) return;
    count += Object.values(datasets).filter((dataset) => Array.isArray(asRecord(dataset)?.nodes) &&
      (asRecord(dataset)!.nodes as unknown[]).length > 0).length;
  });
  return count;
};

export const collectPreviewUrls = (value: unknown): string[] => {
  const urls = new Set<string>();
  visit(value, (record) => {
    const modelUrl = stockModelPreviewUrl(record);
    if (modelUrl) urls.add(modelUrl);
    for (const key of ['lfValue', 'value']) {
      const candidate = record[key];
      if (typeof candidate === 'string' && candidate.startsWith('/view?')) {
        urls.add(candidate);
      }
    }
  });
  return [...urls].sort();
};

export const countPreviewReferences = (value: unknown): number => {
  let count = 0;
  visit(value, (record) => {
    if (stockModelPreviewUrl(record)) count += 1;
    if (
      ['lfValue', 'value'].some(
        (key) =>
          typeof record[key] === 'string' &&
          (record[key] as string).startsWith('/view?'),
      )
    ) {
      count += 1;
    }
  });
  return count;
};

const collectNamedValues = (value: unknown, name: string): unknown[] => {
  const values: unknown[] = [];
  visit(value, (record) => {
    if (Object.prototype.hasOwnProperty.call(record, name)) {
      values.push(record[name]);
    }
  });
  return values;
};

export const validateCaseOutputs = (
  manifestCase: ManifestCase,
  historyEntry: Record<string, unknown>,
): string[] => {
  const errors: string[] = [];
  if (!manifestCase.expect) return errors;
  const outputs = asRecord(historyEntry.outputs) ?? {};
  for (const [nodeId, expectation] of Object.entries(manifestCase.expect)) {
    const output = outputs[nodeId];
    if (!output) {
      errors.push(`history has no output for node ${nodeId}`);
      continue;
    }
    if (expectation.receiptSchema) {
      const schemas = collectReceiptSchemas(output);
      if (!schemas.has(expectation.receiptSchema)) {
        errors.push(
          `node ${nodeId} is missing receipt schema ${expectation.receiptSchema}`,
        );
      }
    }
    if (expectation.faceIdentity) {
      // Read the node's receipt directly: nested preview/tree values cannot prove identity.
      const payloads = asRecord(output)?.lf_output;
      const identity = Array.isArray(payloads) && payloads.length === 1
        ? asRecord(asRecord(payloads[0])?.identity) : null;
      const matrix = identity?.matrix;
      const pairs = identity?.pairs;
      const reference = identity?.reference_index;
      const floor = expectation.faceIdentity.minimumCrossCosine;
      const validMatrix = Array.isArray(matrix) && matrix.length === 2 &&
        matrix.every((row) => Array.isArray(row) && row.length === 2 &&
          row.every((value) => typeof value === 'number' && Number.isFinite(value) && value >= -1 && value <= 1)) &&
        Math.abs(matrix[0][1] - matrix[1][0]) <= 0.000001;
      const validPairs = validMatrix && (reference === 0 || reference === 1) &&
        Array.isArray(pairs) && pairs.length === 2 && pairs.every((pair, index) => {
          const item = asRecord(pair);
          return item?.image === index && item?.reference === reference &&
            typeof item?.cosine === 'number' && Number.isFinite(item.cosine) &&
            Math.abs(item.cosine - matrix[reference][index]) <= 0.000001;
        });
      if (!Number.isFinite(floor) || floor < -1 || floor > 1) {
        errors.push(`node ${nodeId} face identity minimumCrossCosine must be finite and between -1 and 1`);
      } else if (identity?.schema !== 'lf.face-identity.v1' || identity?.metric !== 'arcface_cosine' || !validPairs) {
        errors.push(`node ${nodeId} must expose one face identity receipt with two image pairs and a finite symmetric 2x2 cosine matrix`);
      } else if (matrix[0][1] < floor || matrix[1][0] < floor) {
        errors.push(`node ${nodeId} cross-image cosine ${matrix[0][1]} is below ${floor}`);
      }
    }
    if (expectation.minimumPreviewCount !== undefined) {
      const previewCount = countPreviewReferences(output);
      const urls = collectPreviewUrls(output);
      if (previewCount < expectation.minimumPreviewCount) {
        errors.push(
          `node ${nodeId} exposed ${previewCount} preview references; expected at least ${expectation.minimumPreviewCount}`,
        );
      }
      for (const url of urls) {
        const parsed = new URL(url, 'http://localhost');
        const expectedType = expectation.previewStorageType ?? 'input';
        if (parsed.searchParams.get('type') !== expectedType) {
          errors.push(
            `node ${nodeId} preview storage is not ${expectedType}: ${url}`,
          );
        }
      }
    }
    if (expectation.minimumChartTabs !== undefined) {
      const tabs = countChartDatasets(output);
      if (tabs < expectation.minimumChartTabs) {
        errors.push(`node ${nodeId} exposed ${tabs} chart datasets; expected at least ${expectation.minimumChartTabs}`);
      }
    }
    if (expectation.minimumAudioPreviewCount !== undefined) {
      const files = collectAudioPreviews(output);
      if (files.length < expectation.minimumAudioPreviewCount) {
        errors.push(
          `node ${nodeId} exposed ${files.length} audio previews; expected at least ${expectation.minimumAudioPreviewCount}`,
        );
      }
      const expectedType = expectation.previewStorageType ?? 'input';
      for (const file of files.filter((item) => item.type !== expectedType)) {
        errors.push(`node ${nodeId} audio preview storage is not ${expectedType}: ${audioPreviewUrl(file)}`);
      }
    }
    if (expectation.forbidTopLevelJsonKeys?.length) {
      const jsonValues = collectNamedValues(output, 'json')
        .map(asRecord)
        .filter((value): value is Record<string, unknown> => Boolean(value));
      if (!jsonValues.length) {
        errors.push(`node ${nodeId} exposed no JSON response value`);
      }
      for (const forbiddenKey of expectation.forbidTopLevelJsonKeys) {
        if (
          jsonValues.some((value) =>
            Object.prototype.hasOwnProperty.call(value, forbiddenKey),
          )
        ) {
          errors.push(
            `node ${nodeId} JSON response contains forbidden key ${JSON.stringify(forbiddenKey)}`,
          );
        }
      }
    }
    if (expectation.minimumStringLength !== undefined) {
      const strings = collectNamedValues(output, 'string').filter(
        (value): value is string => typeof value === 'string',
      );
      if (
        !strings.some(
          (value) => value.trim().length >= expectation.minimumStringLength!,
        )
      ) {
        errors.push(
          `node ${nodeId} exposed no string of at least ${expectation.minimumStringLength} characters`,
        );
      }
      for (const prefix of expectation.forbiddenStringPrefixes ?? []) {
        if (strings.some((value) => value.trimStart().startsWith(prefix))) {
          errors.push(
            `node ${nodeId} string begins with forbidden error prefix ${JSON.stringify(prefix)}`,
          );
        }
      }
    }
    for (const [name, expected] of Object.entries(
      expectation.requiredNamedValues ?? {},
    )) {
      const values = collectNamedValues(output, name);
      if (!values.some((value) => Object.is(value, expected))) {
        errors.push(
          `node ${nodeId} exposed no ${JSON.stringify(name)} value equal to ${JSON.stringify(expected)}`,
        );
      }
    }
  }
  return errors;
};

const RESOURCE_CLASS_FLAGS: Readonly<Record<string, readonly string[]>> = Object.freeze({
  'browser-interactive-gpu-model': ['allowGpu', 'allowModels', 'allowInteraction'],
  cpu: [],
  'durable-write': ['allowWrites'],
  'filesystem-unpinned': ['allowUnpinnedInputs'],
  gpu: ['allowGpu', 'allowModels'],
  'gpu-unpinned': ['allowGpu', 'allowModels', 'allowUnpinnedInputs'],
  'local-llm-gpu-write': ['allowGpu', 'allowModels', 'allowWrites', 'allowLocalLlm'],
  'local-llm-lifecycle-gpu-write': ['allowGpu', 'allowModels', 'allowWrites', 'allowLocalLlm'],
  'model-cpu': ['allowModels'],
  'model-gpu-write': ['allowGpu', 'allowModels', 'allowWrites'],
});

export const requiredFlagsForResourceClass = (resourceClass: string): string[] => {
  const required = RESOURCE_CLASS_FLAGS[resourceClass];
  if (!required) {
    throw new Error(`unknown Titanic resource class: ${JSON.stringify(resourceClass)}`);
  }
  return [...required];
};

export const validateLoadedModelFixture = (
  value: unknown,
  expectedModelKey: string,
  expectedInstanceId?: string,
): string[] => {
  const response = asRecord(value);
  if (!response || !Array.isArray(response.models)) {
    return ['LM Studio native model response has no models array'];
  }
  const loaded: Array<{
    modelKey: string;
    vision: boolean;
    instanceId: string;
  }> = [];
  for (const [modelIndex, candidate] of response.models.entries()) {
    const model = asRecord(candidate);
    if (!model || !Array.isArray(model.loaded_instances)) {
      return [`LM Studio model ${modelIndex} has malformed loaded_instances`];
    }
    for (const [instanceIndex, candidateInstance] of model.loaded_instances.entries()) {
      const instance = asRecord(candidateInstance);
      if (!instance || typeof instance.id !== 'string' || !instance.id) {
        return [
          `LM Studio loaded instance ${modelIndex}.${instanceIndex} has no id`,
        ];
      }
      const capabilities = asRecord(model.capabilities);
      loaded.push({
        modelKey: String(model.key ?? ''),
        vision: capabilities?.vision === true,
        instanceId: instance.id,
      });
    }
  }
  if (loaded.length !== 1) {
    return [`expected exactly one loaded local model instance, found ${loaded.length}`];
  }
  const [fixture] = loaded;
  const errors: string[] = [];
  if (fixture.modelKey !== expectedModelKey) {
    errors.push(
      `loaded model key ${JSON.stringify(fixture.modelKey)} does not match ${JSON.stringify(expectedModelKey)}`,
    );
  }
  if (expectedInstanceId && fixture.instanceId !== expectedInstanceId) {
    errors.push(
      `loaded instance ${JSON.stringify(fixture.instanceId)} does not match ${JSON.stringify(expectedInstanceId)}`,
    );
  }
  if (!fixture.vision) {
    errors.push('loaded local model does not advertise vision capability');
  }
  return errors;
};

export const validateLifecycleModelFixture = (
  value: unknown,
  expectedModelKey: string,
  expectedInstanceId?: string,
): string[] => {
  const response = asRecord(value);
  if (!response || !Array.isArray(response.models)) {
    return ['LM Studio native model response has no models array'];
  }
  const matches = response.models
    .map(asRecord)
    .filter(
      (model): model is Record<string, unknown> =>
        Boolean(model) && model?.key === expectedModelKey,
    );
  if (matches.length !== 1) {
    return [
      `expected exactly one downloaded local model with key ${JSON.stringify(expectedModelKey)}, found ${matches.length}`,
    ];
  }
  const [model] = matches;
  if (model.type !== 'llm') {
    return [
      `local model ${JSON.stringify(expectedModelKey)} is not an LLM`,
    ];
  }
  if (!Array.isArray(model.loaded_instances)) {
    return [
      `local model ${JSON.stringify(expectedModelKey)} has malformed loaded_instances`,
    ];
  }
  const instanceIds: string[] = [];
  for (const [index, candidate] of model.loaded_instances.entries()) {
    const instance = asRecord(candidate);
    if (!instance || typeof instance.id !== 'string' || !instance.id) {
      return [
        `local model ${JSON.stringify(expectedModelKey)} loaded instance ${index} has no id`,
      ];
    }
    instanceIds.push(instance.id);
  }
  const errors: string[] = [];
  if (instanceIds.length > 1) {
    errors.push(
      `local model ${JSON.stringify(expectedModelKey)} has multiple loaded instances (${instanceIds.length})`,
    );
  } else if (instanceIds.length === 1) {
    if (!expectedInstanceId) {
      errors.push(
        'an already-loaded lifecycle model requires --local-instance-id so the exact reusable instance is explicit',
      );
    } else if (instanceIds[0] !== expectedInstanceId) {
      errors.push(
        `loaded instance ${JSON.stringify(instanceIds[0])} does not match ${JSON.stringify(expectedInstanceId)}`,
      );
    }
  } else if (expectedInstanceId) {
    errors.push(
      `local instance ${JSON.stringify(expectedInstanceId)} was required but the lifecycle model is unloaded`,
    );
  }
  const capabilities = asRecord(model.capabilities);
  if (capabilities?.vision !== true) {
    errors.push('local lifecycle model does not advertise vision capability');
  }
  return errors;
};

const xmlEscape = (value: unknown): string =>
  String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&apos;');

export const createJUnitXml = (
  name: string,
  results: Array<{
    id: string;
    outcome: GateOutcome;
    durationSeconds?: number;
    message?: string;
  }>,
): string => {
  const failures = results.filter((item) => item.outcome === 'FAIL').length;
  const errors = results.filter((item) =>
    ['BLOCKED', 'ABORTED'].includes(item.outcome),
  ).length;
  const skipped = results.filter((item) => item.outcome === 'SKIPPED').length;
  const time = results.reduce((total, item) => total + (item.durationSeconds ?? 0), 0);
  const cases = results
    .map((item) => {
      const attrs = `name="${xmlEscape(item.id)}" time="${(
        item.durationSeconds ?? 0
      ).toFixed(3)}"`;
      const message = xmlEscape(item.message ?? item.outcome);
      if (item.outcome === 'FAIL') {
        return `  <testcase ${attrs}><failure message="${message}"/></testcase>`;
      }
      if (item.outcome === 'BLOCKED' || item.outcome === 'ABORTED') {
        return `  <testcase ${attrs}><error type="${item.outcome}" message="${message}"/></testcase>`;
      }
      if (item.outcome === 'SKIPPED') {
        return `  <testcase ${attrs}><skipped message="${message}"/></testcase>`;
      }
      return `  <testcase ${attrs}/>`;
    })
    .join('\n');
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    `<testsuite name="${xmlEscape(name)}" tests="${results.length}" failures="${failures}" errors="${errors}" skipped="${skipped}" time="${time.toFixed(3)}">`,
    cases,
    '</testsuite>',
    '',
  ].join('\n');
};
