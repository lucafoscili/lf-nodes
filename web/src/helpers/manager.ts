import { LfMessengerDataset } from '@lf-widgets/foundations';
import { LogSeverity } from '../types/manager/manager';
import { ChipState } from '../types/widgets/chip';
import { ImageEditorDataset, ImageEditorState } from '../types/widgets/imageEditor';
import { MessengerCSS, MessengerState } from '../types/widgets/messenger';
import {
  ComfyWidgetName,
  CustomWidgetName,
  GenericWidget,
  NodeName,
  NodeWidgetMap,
} from '../types/widgets/widgets';
import {
  getApiRoutes,
  getCustomWidget,
  getInput,
  getLfManager,
  refreshChart,
} from '../utils/common';
import { applyEditorConfigToDataset } from './imageEditor/dataset';
import { installH3References } from './h3PromptMaker';

//#region Node-Widget map
export const NODE_WIDGET_MAP: NodeWidgetMap = {
  LF_VideoToMotion: [CustomWidgetName.code],
  LF_MotionToVideo: [CustomWidgetName.code],
  LF_RetargetMotion: [CustomWidgetName.code],
  LF_ACEStepRemix: [],
  LF_VoiceCloneSpeech: [CustomWidgetName.masonry],
  LF_VoiceConvert: [CustomWidgetName.masonry],
  LF_SpeechMatch: [CustomWidgetName.tree],
  LF_SpeechTranscribe: [CustomWidgetName.tree],
  LF_ApplyTextureToGLB: [],
  LF_ScaleGLBNodes: [],
  LF_ComposeImageLayers: [],
  LF_ComposeImageRegions: [],
  LF_ExtractImageRegions: [],
  LF_TextRegionMasks: [CustomWidgetName.compare],
  LF_RegionColorStats: [CustomWidgetName.compare],
  LF_RegionFeatureSimilarity: [CustomWidgetName.tree],
  LF_VisionPatchEncode: [CustomWidgetName.compare],
  LF_FaceAlign: [CustomWidgetName.compare],
  LF_FaceZones: [CustomWidgetName.compare],
  LF_GradeSplit: [CustomWidgetName.compare],
  LF_LumaRatioMap: [CustomWidgetName.compare],
  LF_ToneProfile: [CustomWidgetName.tree],
  LF_RegionReads: [CustomWidgetName.compare],
  LF_IntrinsicLayers: [CustomWidgetName.compare],
  LF_PatchProbe: [CustomWidgetName.compare],
  LF_ImageDiff: [CustomWidgetName.compare],
  LF_RegionMeasure: [CustomWidgetName.tabBarChart],
  LF_ImageRating: [CustomWidgetName.tabBarChart],
  LF_PlotChart: [CustomWidgetName.tabBarChart],
  LF_FaceIdentity: [CustomWidgetName.tree],
  LF_EdgePadding: [CustomWidgetName.compare],
  LF_MaskedLabGrade: [CustomWidgetName.compare],
  LF_DetailTransfer: [CustomWidgetName.compare],
  LF_NormalMapRepack: [CustomWidgetName.compare],
  LF_BackgroundRemover: [CustomWidgetName.compare],
  LF_Blend: [CustomWidgetName.compare],
  LF_BlobToImage: [CustomWidgetName.code],
  LF_Bloom: [CustomWidgetName.compare],
  LF_BlurImages: [CustomWidgetName.masonry],
  LF_Boolean: [CustomWidgetName.history],
  LF_Brightness: [CustomWidgetName.compare],
  LF_CaptionImageWD14: [CustomWidgetName.countBarChart],
  LF_CharacterImpersonator: [CustomWidgetName.code],
  LF_CheckpointSelector: [CustomWidgetName.card],
  LF_CivitAIMetadataSetup: [CustomWidgetName.code],
  LF_Clarity: [CustomWidgetName.compare],
  LF_CleanLoopCutout: [CustomWidgetName.masonry],
  LF_ColorAnalysis: [CustomWidgetName.tabBarChart],
  LF_CompareImages: [CustomWidgetName.compare],
  LF_Contrast: [CustomWidgetName.compare],
  LF_ControlPanel: [CustomWidgetName.controlPanel],
  LF_CreateMask: [CustomWidgetName.compare],
  LF_DetectRegions: [CustomWidgetName.compare],
  LF_Desaturation: [CustomWidgetName.compare],
  LF_DiffusionModelSelector: [CustomWidgetName.card],
  LF_DisplayBoolean: [CustomWidgetName.code],
  LF_DisplayFloat: [CustomWidgetName.code],
  LF_DisplayInteger: [CustomWidgetName.code],
  LF_DisplayJSON: [CustomWidgetName.code],
  LF_DisplayPrimitiveAsJSON: [CustomWidgetName.code],
  LF_DisplayString: [CustomWidgetName.code],
  LF_EmbeddingSelector: [CustomWidgetName.card],
  LF_EmptyImage: [CustomWidgetName.masonry],
  LF_ExtractPromptFromLoraTag: [CustomWidgetName.code],
  LF_ExtractString: [CustomWidgetName.code],
  LF_FilmGrain: [CustomWidgetName.compare],
  LF_Float: [CustomWidgetName.history],
  LF_GaussianBlur: [CustomWidgetName.compare],
  LF_GeminiAPI: [CustomWidgetName.code],
  LF_GetRandomKeyFromJSON: [CustomWidgetName.code],
  LF_GetKeyFromJSONByIndex: [CustomWidgetName.code],
  LF_GetValueFromJSON: [CustomWidgetName.code],
  LF_H3PromptMaker: [CustomWidgetName.code],
  LF_IconFramer: [CustomWidgetName.compare],
  LF_ImageClassifier: [CustomWidgetName.code],
  LF_ImageGrid: [CustomWidgetName.masonry],
  LF_AnimatedGrid: [CustomWidgetName.masonry],
  LF_ImageHistogram: [CustomWidgetName.tabBarChart],
  LF_ImageList: [CustomWidgetName.masonry],
  LF_ImageListFromJSON: [CustomWidgetName.masonry],
  LF_ImagesEditingBreakpoint: [CustomWidgetName.imageEditor],
  LF_ImagesSlideshow: [CustomWidgetName.carousel],
  LF_IsoDiamondTiles: [CustomWidgetName.masonry],
  LF_ImageToSVG: [CustomWidgetName.compare],
  LF_Inpaint: [CustomWidgetName.compare],
  LF_InpaintAdvanced: [CustomWidgetName.compare],
  LF_Integer: [CustomWidgetName.history],
  LF_IsLandscape: [CustomWidgetName.tree],
  LF_JSONPromptCombinator: [CustomWidgetName.code],
  LF_KeywordCounter: [CustomWidgetName.countBarChart],
  LF_KeywordToggleFromJSON: [CustomWidgetName.chip],
  LF_Line: [CustomWidgetName.compare],
  LF_LocalChatCompletions: [CustomWidgetName.code],
  LF_LLMChat: [CustomWidgetName.chat],
  LF_LLMMessenger: [CustomWidgetName.messenger],
  LF_LMSLoadModel: [],
  LF_LMSUnloadModel: [],
  LF_LoadAndEditImages: [CustomWidgetName.imageEditor],
  LF_LoadCLIPSegModel: [CustomWidgetName.code],
  LF_LoadFileOnce: [CustomWidgetName.history],
  LF_LoadImages: [CustomWidgetName.masonry],
  LF_LoadLocalJSON: [CustomWidgetName.tree],
  LF_LoadPNG: [CustomWidgetName.masonry],
  LF_LoadLoraTags: [CustomWidgetName.cardsWithChip],
  LF_LoadMetadata: [CustomWidgetName.upload],
  LF_LoadWD14Model: [CustomWidgetName.code],
  LF_LoadWD14Onnx: [CustomWidgetName.code],
  LF_LoraAndEmbeddingSelector: [CustomWidgetName.card],
  LF_LoraSelector: [CustomWidgetName.card],
  LF_LUTApplication: [CustomWidgetName.compare],
  LF_LUTGeneration: [CustomWidgetName.tabBarChart],
  LF_LoadImageLayers: [],
  LF_MarkdownDocGenerator: [CustomWidgetName.code],
  LF_MathOperation: [CustomWidgetName.code],
  LF_MultipleImageResizeForWeb: [CustomWidgetName.tree],
  LF_NormalizeSpriteBatch: [CustomWidgetName.masonry],
  LF_Notify: [],
  LF_ONNXSelector: [CustomWidgetName.history],
  LF_OpenAIAPI: [CustomWidgetName.code],
  LF_PaletteMap: [CustomWidgetName.masonry],
  LF_ParsePromptWithLoraTags: [CustomWidgetName.code],
  LF_PeriodicImageBatchSampler: [CustomWidgetName.masonry],
  LF_PixelOE: [CustomWidgetName.masonry],
  LF_RandomBoolean: [CustomWidgetName.progressbar],
  LF_RegisterOutputFile: [CustomWidgetName.tree],
  LF_RegexReplace: [CustomWidgetName.code],
  LF_RegionExtractor: [CustomWidgetName.history],
  LF_RegionMask: [CustomWidgetName.compare],
  LF_ResizeImageByEdge: [CustomWidgetName.tree],
  LF_ResizeImageToDimension: [CustomWidgetName.tree],
  LF_ResizeImageToSquare: [CustomWidgetName.tree],
  LF_ResolutionSwitcher: [CustomWidgetName.progressbar],
  LF_SamplerSelector: [CustomWidgetName.history],
  LF_Saturation: [CustomWidgetName.compare],
  LF_SaveAudio: [CustomWidgetName.masonry],
  LF_SaveDDS: [CustomWidgetName.tree],
  LF_SaveImageForCivitAI: [CustomWidgetName.masonry],
  LF_SaveJSON: [CustomWidgetName.tree],
  LF_SavePNG: [CustomWidgetName.masonry],
  LF_SaveMarkdown: [CustomWidgetName.tree],
  LF_SaveSVG: [CustomWidgetName.masonry],
  LF_SaveText: [CustomWidgetName.tree],
  LF_SchedulerSelector: [CustomWidgetName.history],
  LF_SeamlessTile: [CustomWidgetName.masonry],
  LF_SelectLoopSegment: [CustomWidgetName.masonry],
  LF_SelectSettledImageFrame: [CustomWidgetName.masonry],
  LF_Sepia: [CustomWidgetName.compare],
  LF_SideBySide: [CustomWidgetName.masonry],
  LF_SequentialSeedsGenerator: [CustomWidgetName.history],
  LF_SetValueInJSON: [CustomWidgetName.code],
  LF_ShuffleJSONKeys: [CustomWidgetName.code],
  LF_Something2Number: [CustomWidgetName.code],
  LF_Something2String: [CustomWidgetName.code],
  LF_SortJSONKeys: [CustomWidgetName.code],
  LF_SortTags: [CustomWidgetName.code],
  LF_SplitTone: [CustomWidgetName.compare],
  LF_StabilityAPI: [CustomWidgetName.code],
  LF_String: [CustomWidgetName.history],
  LF_StringReplace: [CustomWidgetName.code],
  LF_StringTemplate: [CustomWidgetName.code],
  LF_StringToJSON: [CustomWidgetName.code],
  LF_SwitchFloat: [CustomWidgetName.progressbar],
  LF_SwitchImage: [CustomWidgetName.progressbar],
  LF_SwitchInteger: [CustomWidgetName.progressbar],
  LF_SwitchJSON: [CustomWidgetName.progressbar],
  LF_SwitchMask: [CustomWidgetName.progressbar],
  LF_SwitchString: [CustomWidgetName.progressbar],
  LF_TiledSuperRes: [CustomWidgetName.compare],
  LF_TiltShift: [CustomWidgetName.compare],
  LF_UnsharpMask: [CustomWidgetName.compare],
  LF_UpdateUsageStatistics: [CustomWidgetName.code],
  LF_UploadImages: [CustomWidgetName.upload],
  LF_UpscaleModelSelector: [CustomWidgetName.history],
  LF_UsageStatistics: [CustomWidgetName.tabBarChart],
  LF_UrandomSeedGenerator: [CustomWidgetName.tree],
  LF_VAEDecode: [CustomWidgetName.code],
  LF_VAEEncode: [CustomWidgetName.code],
  LF_VAESelector: [CustomWidgetName.history],
  LF_VNCompile: [CustomWidgetName.id, CustomWidgetName.ref, CustomWidgetName.code],
  LF_SceneSpec: [CustomWidgetName.id, CustomWidgetName.textarea],
  LF_VNState: [CustomWidgetName.id, CustomWidgetName.textarea, CustomWidgetName.ref],
  LF_VNSwitch: [CustomWidgetName.id, CustomWidgetName.textarea],
  LF_Vibrance: [CustomWidgetName.compare],
  LF_ViewImages: [CustomWidgetName.masonry],
  LF_ViewSVGs: [CustomWidgetName.masonry],
  LF_Vignette: [CustomWidgetName.compare],
  LF_WallOfText: [CustomWidgetName.code],
  LF_WriteJSON: [CustomWidgetName.textarea],
  LF_YouTubeReference: [CustomWidgetName.code],
};
//#endregion

//#region onAfterGraphConfigured
/**
 * Accepts any class (not strictly requiring NodeType) to minimize casting at call sites.
 */
export const onAfterGraphConfigured = async <T extends abstract new (...args: any) => any>(
  ctor: T,
  cb: (instance: InstanceType<T>) => void,
) => {
  const proto = ctor.prototype;
  const original: (() => void) | undefined = proto.onAfterGraphConfigured;
  proto.onAfterGraphConfigured = function () {
    const r = original?.apply(this, arguments as any);
    try {
      cb(this as InstanceType<T>);
    } catch (err) {
      getLfManager()?.log?.('onAfterGraphConfigured hook error', { err }, LogSeverity.Warning);
    }
    return r as any;
  };
};
//#endregion

//#region onConnectionsChange
export const onConnectionsChange = async (nodeType: NodeType) => {
  const onConnectionsChange = nodeType.prototype.onConnectionsChange;
  nodeType.prototype.onConnectionsChange = function () {
    const r = onConnectionsChange?.apply(this, arguments);
    const node = this;

    switch (node.comfyClass) {
      case NodeName.keywordToggleFromJson:
        chipCb(node);
        break;

      case NodeName.llmMessenger:
        messengerCb(node);
        break;

      case NodeName.imagesEditingBreakpoint:
      case NodeName.loadAndEditImages:
        imageEditorConfigCb(node);
        break;
    }

    return r;
  };
};
//#endregion

//#region onDrawBackground
export const onDrawBackground = async (nodeType: NodeType) => {
  const onDrawBackground = nodeType.prototype.onDrawBackground;
  nodeType.prototype.onDrawBackground = function () {
    const r = onDrawBackground?.apply(this, arguments);
    const node = this;

    refreshChart(node);

    return r;
  };
};
//#endregion

//#region onNodeCreated
/**
 * Comfy's text replacement utility expects a string, but older workflow
 * snapshots can hydrate text-like widgets with numbers, null, or structured
 * values. Normalize at the LF boundary so queue serialization remains
 * compatible with both old and current workflows.
 */
export const normalizeTextWidgetValue = (value: unknown): string => {
  if (value === null || value === undefined) {
    return '';
  }
  if (typeof value === 'string') {
    return value;
  }
  if (typeof value === 'number' || typeof value === 'boolean' || typeof value === 'bigint') {
    return String(value);
  }
  return '';
};

export const onNodeCreated = async (nodeType: NodeType) => {
  const onNodeCreated = nodeType.prototype.onNodeCreated;

  nodeType.prototype.onNodeCreated = function () {
    const r = onNodeCreated ? onNodeCreated.apply(this, arguments) : void 0;
    const node = this;

    if (node.comfyClass === NodeName.h3PromptMaker) installH3References(node);

    for (let index = 0; index < node.widgets?.length; index++) {
      const w: GenericWidget = node.widgets[index];

      switch (w.type.toUpperCase()) {
        case CustomWidgetName.imageEditor:
          const ds = getApiRoutes().comfy.getDragAndScale();
          if (ds) {
            const onredraw = ds.onredraw;

            ds.onredraw = function () {
              const r = onredraw ? onredraw.apply(this, arguments) : void 0;
              const state = w.options.getState() as ImageEditorState;
              setCanvasSizeCb(state.elements.imageviewer);
              return r;
            };
          }
          break;
        case ComfyWidgetName.customtext:
        case ComfyWidgetName.string:
        case ComfyWidgetName.text:
          w.serializeValue = () => {
            const comfy = getApiRoutes().comfy.comfyUi();
            return comfy.utils.applyTextReplacements(
              comfy.app.app,
              normalizeTextWidgetValue(w.value),
            );
          };
          break;
      }
    }
    return r;
  };
};
//#endregion

//#region chipCb
const chipCb = (node: NodeType) => {
  const lfManager = getLfManager();
  const { syntax } = lfManager.getManagers().lfFramework;
  const routes = getApiRoutes().comfy;
  const textarea = getInput(node, ComfyWidgetName.json);
  const linkInput = routes.getLinkById(textarea?.link?.toString());
  const nodeInput = routes.getNodeById(linkInput?.origin_id?.toString());
  if (!textarea || !linkInput || !nodeInput) {
    return;
  }
  const chipW = getCustomWidget(node, CustomWidgetName.chip);
  const datasetW = nodeInput?.widgets?.[linkInput.origin_slot];
  if (!chipW.options?.getState || !datasetW.options?.getValue) {
    lfManager.log('Missing options', { chipW, datasetW }, LogSeverity.Warning);
    return;
  }

  const dataset = datasetW.options.getValue();
  const chip = (chipW.options.getState() as ChipState).chip;
  try {
    const newData = syntax.json.unescape(dataset).parsedJSON;

    if (syntax.json.isValid(newData) && syntax.json.isValid(chip.lfDataset)) {
      if (!syntax.json.areEqual(newData, chip.lfDataset)) {
        chip.lfDataset = newData;
        lfManager.log('Updated chip data', { dataset }, LogSeverity.Info);
      }
    } else {
      if (syntax.json.isValid(newData)) {
        chip.lfDataset = newData;
        lfManager.log('Set chip data', { dataset }, LogSeverity.Info);
      } else {
        lfManager.log('Invalid JSON data', { dataset, error: 'Invalid JSON' }, LogSeverity.Warning);
      }
    }
  } catch (error) {
    lfManager.log('Error processing chip data', { dataset, error }, LogSeverity.Error);
  }
};
//#endregion

//#region messengerCb
const messengerCb = (node: NodeType) => {
  const textarea = getInput(node, ComfyWidgetName.json);
  const linkInput = getApiRoutes().comfy.getLinkById(textarea?.link?.toString());
  const nodeInput = getApiRoutes().comfy.getNodeById(linkInput?.origin_id?.toString());
  if (!textarea || !linkInput || !nodeInput) {
    return;
  }

  const messengerW = getCustomWidget(node, CustomWidgetName.messenger);
  const datasetW = nodeInput?.widgets?.[linkInput.origin_slot];
  if (!datasetW?.options?.getValue) {
    return;
  }

  const dataset = datasetW.options.getValue();
  const messenger = (messengerW?.options?.getState() as MessengerState).elements.messenger;
  try {
    const { syntax } = getLfManager().getManagers().lfFramework;
    const newData = syntax.json.unescape(dataset).parsedJSON;

    if (syntax.json.isValid(newData) && syntax.json.isValid(messenger.lfDataset)) {
      if (!syntax.json.areEqual(newData, messenger.lfDataset)) {
        messenger.lfDataset = newData as unknown as LfMessengerDataset;
        messenger.reset();
        getLfManager().log('Updated messenger data', { dataset }, LogSeverity.Info);
      }
    } else {
      if (syntax.json.isValid(newData)) {
        messenger.lfDataset = newData as unknown as LfMessengerDataset;
        messenger.reset();
        getLfManager().log('Set messenger data', { dataset }, LogSeverity.Info);
      } else {
        getLfManager().log(
          'Invalid JSON data',
          { dataset, error: 'Invalid JSON' },
          LogSeverity.Warning,
        );
      }
    }
    const placeholder = messenger.nextSibling || messenger.previousSibling;
    if (messenger.lfDataset?.nodes?.[0]) {
      (placeholder as HTMLDivElement).classList.add(MessengerCSS.PlaceholderHidden);
    } else {
      (placeholder as HTMLDivElement).classList.remove(MessengerCSS.PlaceholderHidden);
    }
  } catch (error) {
    getLfManager().log('Error processing messenger data', { dataset, error }, LogSeverity.Error);
  }
};
//#endregion

//#region imageEditorConfigCb
const imageEditorConfigCb = (node: NodeType) => {
  const lfManager = getLfManager();
  const routes = getApiRoutes().comfy;

  const configInput = getInput(node, ComfyWidgetName.json);
  const linkInput = routes.getLinkById(configInput?.link?.toString());
  const sourceNode = routes.getNodeById(linkInput?.origin_id?.toString());

  if (!configInput || !linkInput || !sourceNode) {
    lfManager.log(
      'Missing config input or source node',
      { configInput, linkInput, sourceNode },
      LogSeverity.Warning,
    );
    return;
  }

  const editorWidget = getCustomWidget(node, CustomWidgetName.imageEditor);
  const configWidget = sourceNode.widgets?.[linkInput.origin_slot];

  if (
    !editorWidget?.options?.getValue ||
    !editorWidget.options.setValue ||
    !configWidget?.options?.getValue
  ) {
    lfManager.log(
      'Missing editor or config widget options',
      { editorWidget, configWidget },
      LogSeverity.Warning,
    );
    return;
  }

  const { syntax } = lfManager.getManagers().lfFramework;

  const currentDatasetRaw = editorWidget.options.getValue();
  const configRaw = configWidget.options.getValue();

  let datasetJson: ImageEditorDataset | undefined;
  try {
    datasetJson = syntax.json.unescape(currentDatasetRaw).parsedJSON as ImageEditorDataset;
  } catch {
    datasetJson = { nodes: [] } as ImageEditorDataset;
  }

  let configJson: unknown;
  try {
    configJson = syntax.json.unescape(configRaw).parsedJSON;
  } catch (error) {
    lfManager.log(
      'Invalid image editor config JSON; skipping reactive update.',
      { error, configRaw },
      LogSeverity.Warning,
    );
    return;
  }

  const nextDataset = applyEditorConfigToDataset(datasetJson, configJson);
  if (!nextDataset) {
    lfManager.log(
      'Failed to apply image editor config to dataset: nextDataset is undefined.',
      { datasetJson, configJson },
      LogSeverity.Warning,
    );
    return;
  }

  try {
    const serialized = JSON.stringify(nextDataset);
    editorWidget.options.setValue(serialized);
  } catch (error) {
    lfManager.log(
      'Failed to apply image editor config to dataset.',
      { error, nextDataset },
      LogSeverity.Warning,
    );
  }
};
//#endregion

//#region setCanvasSizeCb
const setCanvasSizeCb = (imageviewer: HTMLLfImageviewerElement) => {
  requestAnimationFrame(async () => {
    try {
      const { canvas } = (await imageviewer.getComponents()).details;
      canvas?.resizeCanvas();
    } catch (error) {}
  });
};
//#endregion

//#region getLogStyle
export const getLogStyle = () => {
  return {
    fontFamily: 'var(--lf-font-family-monospace)',
    margin: '0',
    maxWidth: '100%',
    overflow: 'hidden',
    padding: '4px 8px',
    textOverflow: 'ellipsis',
  };
};
//#endregion
