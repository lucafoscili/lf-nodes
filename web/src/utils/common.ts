import {
  LfButtonInterface,
  LfCanvasInterface,
  LfChartInterface,
  LfComponent,
  LfImageInterface,
  LfListInterface,
  LfMasonryInterface,
  LfTextfieldInterface,
  LfToggleInterface,
  LfTreeInterface,
} from '@lf-widgets/foundations';
import { LFManager } from '../managers/manager';
import { APIUploadDirectory } from '../types/api/api';
import { BaseEventPayload } from '../types/events/events';
import { FreeHookAPI } from '../types/hooks/free';
import { InterruptHookAPI } from '../types/hooks/interrupt';
import { RefreshHookApp } from '../types/hooks/refresh';
import { LogSeverity } from '../types/manager/manager';
import {
  ComfyWidgetMap,
  ComfyWidgetName,
  CustomWidgetDeserializedValuesMap,
  CustomWidgetMap,
  CustomWidgetName,
  NormalizeValueCallback,
  WidgetOptions,
} from '../types/widgets/widgets';
import { protectDOMWidgetWidth } from './domWidget';
import { hookDOMWidgetSerialization } from './serialization';

declare global {
  interface Window {
    [LF_MANAGER_SYMBOL]: LFManager;
  }
}
// #region Constants
export enum LFFreeFlags {
  PatchedFree = '_lf_patched_freeMemory',
  OriginalFreeRef = '_lf_original_freeMemory',
  PatchedFetch = '_lf_patched_fetchApi_free',
  InBeforeFree = '_lf_in_beforeFree',
}
export enum LFInterruptFlags {
  PatchedInterrupt = '_lf_patched_interrupt',
  OriginalInterruptRef = '_lf_original_interrupt',
  InBeforeInterrupt = '_lf_in_beforeInterrupt',
}
export enum LFRefreshFlags {
  PatchedRefresh = '_lf_patched_refreshComboInNodes',
  OriginalRefreshRef = '_lf_original_refreshComboInNodes',
  InBeforeRefresh = '_lf_in_beforeRefreshComboInNodes',
}
const LF_MANAGER_SYMBOL_ID = '__LfManager__';
const LF_MANAGER_SYMBOL: unique symbol = Symbol.for(LF_MANAGER_SYMBOL_ID);
const DEFAULT_WIDGET_NAME = 'ui_widget';
//#endregion

//#region Variables
let timer: ReturnType<typeof setTimeout>;
//#endregion

//#region Components
export const isButton = (comp: LfComponent): comp is LfButtonInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-button';
};
export const isCanvas = (comp: LfComponent): comp is LfCanvasInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-canvas';
};
export const isChart = (comp: LfComponent): comp is LfChartInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-chart';
};
export const isImage = (comp: LfComponent): comp is LfImageInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-image';
};
export const isList = (comp: LfComponent): comp is LfListInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-list';
};
export const isMasonry = (comp: LfComponent): comp is LfMasonryInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-masonry';
};
export const isTextfield = (comp: LfComponent): comp is LfTextfieldInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-textfield';
};
export const isTree = (comp: LfComponent): comp is LfTreeInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-tree';
};
export const isToggle = (comp: LfComponent): comp is LfToggleInterface => {
  return comp.rootElement.tagName.toLowerCase() === 'lf-toggle';
};
//#endregion

//#region Managers
export const getApiRoutes = () => {
  return getLfManager().getApiRoutes();
};
export const getComfyAPI = () => {
  return comfyAPI['api'].api;
};
export const getComfyClientId = (): string | undefined => {
  const clientId = (getComfyAPI() as { clientId?: unknown }).clientId;
  return typeof clientId === 'string' && clientId.trim() ? clientId.trim() : undefined;
};
export const getComfyAPP = () => {
  return comfyAPI['app'].app;
};
/** Puts an error on screen as a ComfyUI toast; where the toast is missing, the error goes to the log instead. */
export const showComfyError = (detail: string) => {
  try {
    getComfyAPP().extensionManager.toast.add({ detail, life: 10000, severity: 'error', summary: 'LF Nodes' });
  } catch (error) {
    getLfManager().log(`Not shown on screen (${error}): ${detail}`, { error }, LogSeverity.Error);
  }
};
export const getLfData = () => {
  return getLfManager().getManagers().lfFramework?.data;
};
export const getLfManager = () => {
  return window[LF_MANAGER_SYMBOL];
};
export const getLfThemes = () => {
  return getLfManager().getManagers().lfFramework.theme.get.themes().asDataset;
};
export const initLfManager = () => {
  if (!window[LF_MANAGER_SYMBOL]) {
    window[LF_MANAGER_SYMBOL] = new LFManager();
  }
};
export function isFreeHookAPI(obj: unknown): obj is FreeHookAPI {
  if (!obj || typeof obj !== 'object') return false;
  const o = obj as Record<string, unknown>;
  return (
    typeof o['freeMemory'] === 'function' ||
    typeof o['fetchApi'] === 'function' ||
    LFFreeFlags.PatchedFree in o ||
    LFFreeFlags.PatchedFetch in o
  );
}
export function isRefreshHookApp(obj: unknown): obj is RefreshHookApp {
  if (!obj || typeof obj !== 'object') return false;
  const o = obj as Record<string, unknown>;
  return (
    typeof o['refreshComboInNodes'] === 'function' ||
    'refreshComboInNodes' in o ||
    LFRefreshFlags.PatchedRefresh in o
  );
}
export function isInterruptHookAPI(obj: unknown): obj is InterruptHookAPI {
  if (!obj || typeof obj !== 'object') return false;
  const o = obj as Record<string, unknown>;
  return (
    typeof o['interrupt'] === 'function' ||
    'interrupt' in o ||
    LFInterruptFlags.PatchedInterrupt in o
  );
}
export const log = () => {
  return window[LF_MANAGER_SYMBOL].log;
};
//#endregion

//#region Nodes
export const getInput = (node: NodeType, type: ComfyWidgetName | CustomWidgetName): SlotInfo => {
  return node?.inputs?.find((w) => w.type.toLowerCase() === type.toLowerCase()) as SlotInfo;
};
export const getOutput = (node: NodeType, type: ComfyWidgetName | CustomWidgetName): SlotInfo => {
  return node?.outputs?.find((w) => w.type.toLowerCase() === type.toLowerCase()) as SlotInfo;
};
export const resolveNodeId = (p: BaseEventPayload | undefined | null): string | null => {
  if (!p) {
    return null;
  }
  return p.node ?? p.id ?? p.node_id ?? null;
};
//#endregion

//#region Number
export const clampPercent = (value: number | null | undefined) => {
  if (typeof value !== 'number' || Number.isNaN(value) || !Number.isFinite(value)) {
    return 0;
  }
  return Math.min(100, Math.max(0, value));
};
export const isValidNumber = (n: number) => {
  return !isNaN(n) && typeof n === 'number';
};
export const toNumber = (value: unknown) => {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value;
  }
  return 0;
};
//#endregion

//#region String
export const asString = (value: unknown): string | undefined =>
  typeof value === 'string' ? value : undefined;
export const capitalize = (input: string) => {
  return input
    .toLowerCase()
    .split(' ')
    .map((word) => word.charAt(0).toUpperCase() + word.substring(1))
    .join(' ');
};
export const formatBytes = (bytes: number): string => {
  if (!bytes) {
    return '0 B';
  }

  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / Math.pow(1024, index);

  return `${value.toFixed(2)} ${units[index]}`;
};
export const isString = (value: unknown): value is string => typeof value === 'string';
export const normalizeDirectoryRequest = (value: unknown): string =>
  typeof value === 'string' ? value : '';
export const percentLabel = (value: number | null | undefined) =>
  `${clampPercent(value).toFixed(1)}%`;
export const splitByLastSpaceBeforeAnyBracket = (input: string) => {
  const match = input.match(/\s+(.+)\[.*?\]/);

  if (match && match[1]) {
    return match[1];
  }

  return input;
};
//#endregion

//#region Widgets
export const canvasToBase64 = (canvas: HTMLCanvasElement) => {
  return canvas.toDataURL('image/png');
};
export const createDOMWidget = (
  type: CustomWidgetName,
  element: HTMLDivElement,
  node: NodeType,
  options: WidgetOptions,
  inputName?: string,
) => {
  getLfManager().log(`Creating '${type}'`, { element });
  try {
    let name = inputName || DEFAULT_WIDGET_NAME;

    if (!inputName) {
      const { nodeData } = Object.getPrototypeOf(node).constructor as NodeType;

      for (const inputGroup of Object.values(nodeData?.input ?? {})) {
        for (const [candidateName, candidateSpec] of Object.entries(inputGroup ?? {})) {
          if (Array.isArray(candidateSpec) && candidateSpec[0] === type) {
            name = candidateName;
            break;
          }
        }
        if (name !== DEFAULT_WIDGET_NAME) {
          break;
        }
      }
    }

    const widget = hookDOMWidgetSerialization(
      node,
      node.addDOMWidget(name, type, element, options),
    );
    return protectDOMWidgetWidth(widget as Widget<any> & { width?: number });
  } catch (error) {
    getLfManager().log(
      `Couldn't find a widget of type ${type}`,
      { error, node },
      LogSeverity.Warning,
    );
    const widget = hookDOMWidgetSerialization(
      node,
      node.addDOMWidget(DEFAULT_WIDGET_NAME, type, element, options),
    );
    return protectDOMWidgetWidth(widget as Widget<any> & { width?: number });
  }
};
export const debounce = <T extends (...args: any[]) => void>(func: T, delay: number) => {
  return (...args: Parameters<T>) => {
    clearTimeout(timer);
    timer = setTimeout(() => func(...args), delay);
  };
};
export const findWidget = <T extends CustomWidgetName>(
  node: NodeType,
  type: T,
): CustomWidgetMap[T] => {
  return node?.widgets?.find((w) => w.type === type) as CustomWidgetMap[T];
};
export const getCustomWidget = <T extends CustomWidgetName>(
  node: NodeType,
  type: T,
): CustomWidgetMap[T] => {
  return node?.widgets?.find(
    (w) => w.type.toLowerCase() === type.toLowerCase(),
  ) as CustomWidgetMap[T];
};
export const getWidget = <T extends ComfyWidgetName>(
  node: NodeType,
  type: T,
): ComfyWidgetMap[T] => {
  return node?.widgets?.find(
    (w) => w.type.toLowerCase() === type.toLowerCase(),
  ) as ComfyWidgetMap[T];
};
export const isValidObject = (obj: unknown) => {
  return obj && typeof obj === 'object' && Object.keys(obj).length > 0;
};
export const normalizeValue = <
  W extends CustomWidgetName,
  V extends CustomWidgetDeserializedValuesMap<W>,
>(
  value: V | string,
  callback: NormalizeValueCallback<V | string>,
  widget: W,
  onException?: () => void,
) => {
  const { syntax } = getLfManager().getManagers().lfFramework;
  try {
    callback(value, syntax.json.unescape(value));
  } catch (error) {
    if (onException) {
      onException();
    }
    getLfManager().log(`Normalization error!`, { error, widget }, LogSeverity.Error);
  }
};
export const refreshChart = (node: NodeType) => {
  try {
    const domWidget =
      findWidget(node, CustomWidgetName.countBarChart)?.element ||
      findWidget(node, CustomWidgetName.tabBarChart)?.element;
    if (domWidget) {
      const chart = domWidget.querySelector('lf-chart') as HTMLLfChartElement;
      if (chart) {
        const canvas = chart.shadowRoot.querySelector('canvas');
        const isSmaller =
          canvas?.clientWidth < chart.clientWidth || canvas?.clientHeight < chart.clientHeight;
        const isBigger =
          canvas?.clientWidth > chart.clientWidth || canvas?.clientHeight > chart.clientHeight;
        if (isSmaller || isBigger) {
          chart.refresh();
        }
      }
    }
  } catch (error) {
    getLfManager().log('Whoops! It seems there is no chart. :V', { error }, LogSeverity.Error);
  }
};
export const uploadFiles = async (
  files: File[],
  uploadEl: HTMLLfUploadElement,
  dir: APIUploadDirectory = 'temp',
) => {
  const fileNames: Set<string> = new Set();

  for (let index = 0; index < files.length; index++) {
    const file = files[index];
    try {
      const new_file = new File([file], file.name, {
        type: file.type,
        lastModified: file.lastModified,
      });

      const resp = await getApiRoutes().image.upload(new_file, dir);

      if (
        resp &&
        resp.status === 'success' &&
        Array.isArray(resp.payload?.paths) &&
        resp.payload.paths.length > 0
      ) {
        getLfManager().log('Upload result', { paths: resp.payload.paths }, LogSeverity.Success);
        fileNames.add(file.name);
        uploadEl.dataset.files = uploadEl.dataset.files + ';' + file.name;
      } else {
        const detail = resp.message || 'upload_failed';
        getLfManager().log('POST failed', { detail }, LogSeverity.Error);
      }
    } catch (error) {
      alert(`Upload failed: ${error}`);
    }
  }

  return { files: Array.from(fileNames), filesStr: Array.from(fileNames).join(';') };
};
//#endregion
