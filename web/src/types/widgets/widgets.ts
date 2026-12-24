import { LfSyntaxUnescapeJSONPayload } from '@lf-widgets/foundations/dist';
import { Card, CardDeserializedValue } from './card';
import { CardsWithChip, CardsWithChipDeserializedValue } from './cardsWithChip';
import { Carousel, CarouselDeserializedValue } from './carousel';
import { Chat, ChatDeserializedValue } from './chat';
import { Chip, ChipDeserializedValue } from './chip';
import { Code, CodeDeserializedValue } from './code';
import { Compare, CompareDeserializedValue } from './compare';
import { ControlPanel, ControlPanelDeserializedValue } from './controlPanel';
import { CountBarChart, CountBarChartDeserializedValue } from './countBarChart';
import { History, HistoryDeserializedValue } from './history';
import { ImageEditor, ImageEditorDeserializedValue } from './imageEditor';
import { Id, IdentityDeserializedValue, Ref } from './identity';
import { Masonry, MasonryDeserializedValue } from './masonry';
import { Messenger, MessengerDeserializedValue } from './messenger';
import { Progressbar, ProgressbarDeserializedValue } from './progressbar';
import { TabBarChart, TabBarChartDeserializedValue } from './tabBarChart';
import { Textarea, TextareaDeserializedValue } from './textarea';
import { Tree, TreeDeserializedValue } from './tree';
import { Upload, UploadDeserializedValue } from './upload';

//#region Enums
export enum ComfyWidgetName {
  boolean = 'BOOLEAN',
  combo = 'COMBO',
  customtext = 'CUSTOMTEXT',
  float = 'FLOAT',
  integer = 'INTEGER',
  json = 'JSON',
  number = 'NUMBER',
  seed = 'SEED',
  string = 'STRING',
  text = 'TEXT',
  toggle = 'TOGGLE',
}
export enum CustomWidgetName {
  card = 'LF_CARD',
  cardsWithChip = 'LF_CARDS_WITH_CHIP',
  carousel = 'LF_CAROUSEL',
  chat = 'LF_CHAT',
  chip = 'LF_CHIP',
  code = 'LF_CODE',
  compare = 'LF_COMPARE',
  controlPanel = 'LF_CONTROL_PANEL',
  countBarChart = 'LF_COUNT_BAR_CHART',
  history = 'LF_HISTORY',
  id = 'LF_ID',
  imageEditor = 'LF_IMAGE_EDITOR',
  masonry = 'LF_MASONRY',
  messenger = 'LF_MESSENGER',
  progressbar = 'LF_PROGRESSBAR',
  ref = 'LF_REF',
  tabBarChart = 'LF_TAB_BAR_CHART',
  textarea = 'LF_TEXTAREA',
  tree = 'LF_TREE',
  upload = 'LF_UPLOAD',
}
export enum NodeName {
  videoToMotion = 'LF_VideoToMotion',
  motionToVideo = 'LF_MotionToVideo',
  retargetMotion = 'LF_RetargetMotion',
  aceStepRemix = 'LF_ACEStepRemix',
  voiceCloneSpeech = 'LF_VoiceCloneSpeech',
  voiceConvert = 'LF_VoiceConvert',
  speechMatch = 'LF_SpeechMatch',
  speechTranscribe = 'LF_SpeechTranscribe',
  applyTextureToGLB = 'LF_ApplyTextureToGLB',
  scaleGLBNodes = 'LF_ScaleGLBNodes',
  composeImageLayers = 'LF_ComposeImageLayers',
  composeImageRegions = 'LF_ComposeImageRegions',
  extractImageRegions = 'LF_ExtractImageRegions',
  textRegionMasks = 'LF_TextRegionMasks',
  regionColorStats = 'LF_RegionColorStats',
  regionFeatureSimilarity = 'LF_RegionFeatureSimilarity',
  visionPatchEncode = 'LF_VisionPatchEncode',
  faceAlign = 'LF_FaceAlign',
  faceZones = 'LF_FaceZones',
  gradeSplit = 'LF_GradeSplit',
  lumaRatioMap = 'LF_LumaRatioMap',
  toneProfile = 'LF_ToneProfile',
  regionReads = 'LF_RegionReads',
  intrinsicLayers = 'LF_IntrinsicLayers',
  patchProbe = 'LF_PatchProbe',
  imageDiff = 'LF_ImageDiff',
  regionMeasure = 'LF_RegionMeasure',
  imageRating = 'LF_ImageRating',
  plotChart = 'LF_PlotChart',
  faceIdentity = 'LF_FaceIdentity',
  edgePadding = 'LF_EdgePadding',
  maskedLabGrade = 'LF_MaskedLabGrade',
  detailTransfer = 'LF_DetailTransfer',
  normalMapRepack = 'LF_NormalMapRepack',
  backgroundRemover = 'LF_BackgroundRemover',
  blend = 'LF_Blend',
  blobToImage = 'LF_BlobToImage',
  bloom = 'LF_Bloom',
  blurImages = 'LF_BlurImages',
  boolean = 'LF_Boolean',
  brightness = 'LF_Brightness',
  captionImageWD14 = 'LF_CaptionImageWD14',
  characterImpersonator = 'LF_CharacterImpersonator',
  checkpointSelector = 'LF_CheckpointSelector',
  civitaiMetadataSetup = 'LF_CivitAIMetadataSetup',
  clarity = 'LF_Clarity',
  cleanLoopCutout = 'LF_CleanLoopCutout',
  colorAnalysis = 'LF_ColorAnalysis',
  compareImages = 'LF_CompareImages',
  contrast = 'LF_Contrast',
  controlPanel = 'LF_ControlPanel',
  createMask = 'LF_CreateMask',
  detectRegions = 'LF_DetectRegions',
  desaturation = 'LF_Desaturation',
  diffusionModelSelector = 'LF_DiffusionModelSelector',
  displayBoolean = 'LF_DisplayBoolean',
  displayFloat = 'LF_DisplayFloat',
  displayInteger = 'LF_DisplayInteger',
  displayJson = 'LF_DisplayJSON',
  displayPrimitiveAsJson = 'LF_DisplayPrimitiveAsJSON',
  displayString = 'LF_DisplayString',
  markdownDocGenerator = 'LF_MarkdownDocGenerator',
  filmGrain = 'LF_FilmGrain',
  float = 'LF_Float',
  embeddingSelector = 'LF_EmbeddingSelector',
  emptyImage = 'LF_EmptyImage',
  extractPromptFromLoraTag = 'LF_ExtractPromptFromLoraTag',
  extractString = 'LF_ExtractString',
  gaussianBlur = 'LF_GaussianBlur',
  geminiAPI = 'LF_GeminiAPI',
  getValueFromJson = 'LF_GetValueFromJSON',
  getRandomKeyFromJson = 'LF_GetRandomKeyFromJSON',
  getKeyFromJsonByIndex = 'LF_GetKeyFromJSONByIndex',
  h3PromptMaker = 'LF_H3PromptMaker',
  iconFramer = 'LF_IconFramer',
  imageClassifier = 'LF_ImageClassifier',
  imageGrid = 'LF_ImageGrid',
  animatedGrid = 'LF_AnimatedGrid',
  imageList = 'LF_ImageList',
  imageListFromJSON = 'LF_ImageListFromJSON',
  imageHistogram = 'LF_ImageHistogram',
  imagesEditingBreakpoint = 'LF_ImagesEditingBreakpoint',
  imagesSlideshow = 'LF_ImagesSlideshow',
  imageToSvg = 'LF_ImageToSVG',
  isoDiamondTiles = 'LF_IsoDiamondTiles',
  inpaint = 'LF_Inpaint',
  inpaintAdvanced = 'LF_InpaintAdvanced',
  integer = 'LF_Integer',
  isLandscape = 'LF_IsLandscape',
  jsonPromptCombinator = 'LF_JSONPromptCombinator',
  keywordCounter = 'LF_KeywordCounter',
  keywordToggleFromJson = 'LF_KeywordToggleFromJSON',
  line = 'LF_Line',
  localChatCompletions = 'LF_LocalChatCompletions',
  llmChat = 'LF_LLMChat',
  llmMessenger = 'LF_LLMMessenger',
  lmsLoadModel = 'LF_LMSLoadModel',
  lmsUnloadModel = 'LF_LMSUnloadModel',
  loadAndEditImages = 'LF_LoadAndEditImages',
  loadClipSegModel = 'LF_LoadCLIPSegModel',
  loadFileOnce = 'LF_LoadFileOnce',
  loadImages = 'LF_LoadImages',
  loadLocalJSON = 'LF_LoadLocalJSON',
  loadPng = 'LF_LoadPNG',
  loadLoraTags = 'LF_LoadLoraTags',
  loadMetadata = 'LF_LoadMetadata',
  loadWd14Model = 'LF_LoadWD14Model',
  loadWd14Onnx = 'LF_LoadWD14Onnx',
  loraAndEmbeddingSelector = 'LF_LoraAndEmbeddingSelector',
  loraSelector = 'LF_LoraSelector',
  lutApplication = 'LF_LUTApplication',
  lutGeneration = 'LF_LUTGeneration',
  loadImageLayers = 'LF_LoadImageLayers',
  mathOperation = 'LF_MathOperation',
  multipleImageResizeForWeb = 'LF_MultipleImageResizeForWeb',
  normalizeSpriteBatch = 'LF_NormalizeSpriteBatch',
  notify = 'LF_Notify',
  onnxSelector = 'LF_ONNXSelector',
  openAIAPI = 'LF_OpenAIAPI',
  paletteMap = 'LF_PaletteMap',
  parsePromptWithLoraTags = 'LF_ParsePromptWithLoraTags',
  periodicImageBatchSampler = 'LF_PeriodicImageBatchSampler',
  pixelOE = 'LF_PixelOE',
  randomBoolean = 'LF_RandomBoolean',
  registerOutputFile = 'LF_RegisterOutputFile',
  regexReplace = 'LF_RegexReplace',
  regionExtractor = 'LF_RegionExtractor',
  regionMask = 'LF_RegionMask',
  resizeImageByEdge = 'LF_ResizeImageByEdge',
  resizeImageToDimension = 'LF_ResizeImageToDimension',
  resizeImageToSquare = 'LF_ResizeImageToSquare',
  resolutionSwitcher = 'LF_ResolutionSwitcher',
  samplerSelector = 'LF_SamplerSelector',
  saturation = 'LF_Saturation',
  saveAudio = 'LF_SaveAudio',
  saveImageForCivitai = 'LF_SaveImageForCivitAI',
  saveDds = 'LF_SaveDDS',
  saveJson = 'LF_SaveJSON',
  savePng = 'LF_SavePNG',
  saveMarkdown = 'LF_SaveMarkdown',
  saveSvg = 'LF_SaveSVG',
  saveText = 'LF_SaveText',
  schedulerSelector = 'LF_SchedulerSelector',
  seamlessTile = 'LF_SeamlessTile',
  selectLoopSegment = 'LF_SelectLoopSegment',
  selectSettledImageFrame = 'LF_SelectSettledImageFrame',
  sepia = 'LF_Sepia',
  sideBySide = 'LF_SideBySide',
  sequentialSeedsGenerator = 'LF_SequentialSeedsGenerator',
  setValueInJson = 'LF_SetValueInJSON',
  shuffleJsonKeys = 'LF_ShuffleJSONKeys',
  something2Number = 'LF_Something2Number',
  something2String = 'LF_Something2String',
  sortJsonKeys = 'LF_SortJSONKeys',
  sortTags = 'LF_SortTags',
  splitTone = 'LF_SplitTone',
  stabilityAPI = 'LF_StabilityAPI',
  string = 'LF_String',
  stringReplace = 'LF_StringReplace',
  stringTemplate = 'LF_StringTemplate',
  stringToJson = 'LF_StringToJSON',
  switchFloat = 'LF_SwitchFloat',
  switchImage = 'LF_SwitchImage',
  switchInteger = 'LF_SwitchInteger',
  switchJson = 'LF_SwitchJSON',
  switchMask = 'LF_SwitchMask',
  switchString = 'LF_SwitchString',
  tiledSuperRes = 'LF_TiledSuperRes',
  tiltShift = 'LF_TiltShift',
  unsharpMask = 'LF_UnsharpMask',
  updateUsageStatistics = 'LF_UpdateUsageStatistics',
  uploadImages = 'LF_UploadImages',
  upscaleModelSelector = 'LF_UpscaleModelSelector',
  urandomSeedGenerator = 'LF_UrandomSeedGenerator',
  usageStatistics = 'LF_UsageStatistics',
  vaeDecode = 'LF_VAEDecode',
  vaeEncode = 'LF_VAEEncode',
  vaeSelector = 'LF_VAESelector',
  vnCompile = 'LF_VNCompile',
  vnSceneSpec = 'LF_SceneSpec',
  vnState = 'LF_VNState',
  vnSwitch = 'LF_VNSwitch',
  viewImages = 'LF_ViewImages',
  viewSVGs = 'LF_ViewSVGs',
  vibrance = 'LF_Vibrance',
  vignette = 'LF_Vignette',
  wallOfText = 'LF_WallOfText',
  writeJson = 'LF_WriteJSON',
  youtubeReference = 'LF_YouTubeReference',
}
/** Texture nodes whose Compare result keeps a visible summary and hydrates from history. */
export const TEXTURE_RESULT_NODES: readonly NodeName[] = [
  NodeName.edgePadding,
  NodeName.maskedLabGrade,
  NodeName.detailTransfer,
  NodeName.normalMapRepack,
];
// Tone-reading results: compare grids whose labels carry the measured numbers.
export const READING_RESULT_NODES: readonly NodeName[] = [
  NodeName.gradeSplit,
  NodeName.lumaRatioMap,
  NodeName.regionReads,
  NodeName.faceZones,
  NodeName.intrinsicLayers,
  NodeName.patchProbe,
  NodeName.imageDiff,
];
// Nodes whose Masonry plays their audio results and restores them from history.
export const AUDIO_RESULT_NODES: readonly NodeName[] = [
  NodeName.saveAudio,
  NodeName.voiceCloneSpeech,
  NodeName.voiceConvert,
];
// Results drawn as charts from their numbers, each dataset with its own layout; they hydrate from history.
export const CHART_RESULT_NODES: readonly NodeName[] = [
  NodeName.regionMeasure,
  NodeName.plotChart,
  NodeName.imageRating,
];
export enum TagName {
  Div = 'div',
  LfAccordion = 'lf-accordion',
  LfArticle = 'lf-article',
  LfButton = 'lf-button',
  LfCard = 'lf-card',
  LfCarousel = 'lf-carousel',
  LfChat = 'lf-chat',
  LfChart = 'lf-chart',
  LfCheckbox = 'lf-checkbox',
  LfChip = 'lf-chip',
  LfCode = 'lf-code',
  LfCompare = 'lf-compare',
  LfImageviewer = 'lf-imageviewer',
  LfList = 'lf-list',
  LfMasonry = 'lf-masonry',
  LfMessenger = 'lf-messenger',
  LfMultiinput = 'lf-multiinput',
  LfProgressbar = 'lf-progressbar',
  LfSelect = 'lf-select',
  LfSlider = 'lf-slider',
  LfSnackbar = 'lf-snackbar',
  LfSpinner = 'lf-spinner',
  LfTabbar = 'lf-tabbar',
  LfTextfield = 'lf-textfield',
  LfToggle = 'lf-toggle',
  LfTree = 'lf-tree',
  LfUpload = 'lf-upload',
  Textarea = 'textarea',
}
//#endregion

//#region Maps
export type ComfyWidgetMap = {
  [ComfyWidgetName.boolean]: ComfyWidget;
  [ComfyWidgetName.combo]: ComfyWidget;
  [ComfyWidgetName.customtext]: ComfyWidget;
  [ComfyWidgetName.float]: ComfyWidget;
  [ComfyWidgetName.integer]: ComfyWidget;
  [ComfyWidgetName.json]: ComfyWidget;
  [ComfyWidgetName.number]: ComfyWidget;
  [ComfyWidgetName.seed]: ComfyWidget;
  [ComfyWidgetName.string]: ComfyWidget;
  [ComfyWidgetName.text]: ComfyWidget;
  [ComfyWidgetName.toggle]: ComfyWidget;
};
export type CustomWidgetMap = {
  [CustomWidgetName.card]: Card;
  [CustomWidgetName.carousel]: Carousel;
  [CustomWidgetName.cardsWithChip]: CardsWithChip;
  [CustomWidgetName.chat]: Chat;
  [CustomWidgetName.chip]: Chip;
  [CustomWidgetName.code]: Code;
  [CustomWidgetName.compare]: Compare;
  [CustomWidgetName.controlPanel]: ControlPanel;
  [CustomWidgetName.countBarChart]: CountBarChart;
  [CustomWidgetName.history]: History;
  [CustomWidgetName.id]: Id;
  [CustomWidgetName.imageEditor]: ImageEditor;
  [CustomWidgetName.masonry]: Masonry;
  [CustomWidgetName.messenger]: Messenger;
  [CustomWidgetName.progressbar]: Progressbar;
  [CustomWidgetName.ref]: Ref;
  [CustomWidgetName.tabBarChart]: TabBarChart;
  [CustomWidgetName.textarea]: Textarea;
  [CustomWidgetName.tree]: Tree;
  [CustomWidgetName.upload]: Upload;
};
export type CustomWidgetDeserializedValuesMap<Name extends CustomWidgetName> = {
  [CustomWidgetName.card]: CardDeserializedValue;
  [CustomWidgetName.cardsWithChip]: CardsWithChipDeserializedValue;
  [CustomWidgetName.carousel]: CarouselDeserializedValue;
  [CustomWidgetName.chat]: ChatDeserializedValue;
  [CustomWidgetName.chip]: ChipDeserializedValue;
  [CustomWidgetName.code]: CodeDeserializedValue;
  [CustomWidgetName.compare]: CompareDeserializedValue;
  [CustomWidgetName.controlPanel]: ControlPanelDeserializedValue;
  [CustomWidgetName.countBarChart]: CountBarChartDeserializedValue;
  [CustomWidgetName.history]: HistoryDeserializedValue;
  [CustomWidgetName.id]: IdentityDeserializedValue;
  [CustomWidgetName.imageEditor]: ImageEditorDeserializedValue;
  [CustomWidgetName.masonry]: MasonryDeserializedValue;
  [CustomWidgetName.messenger]: MessengerDeserializedValue;
  [CustomWidgetName.progressbar]: ProgressbarDeserializedValue;
  [CustomWidgetName.ref]: IdentityDeserializedValue;
  [CustomWidgetName.tabBarChart]: TabBarChartDeserializedValue;
  [CustomWidgetName.textarea]: TextareaDeserializedValue;
  [CustomWidgetName.tree]: TreeDeserializedValue;
  [CustomWidgetName.upload]: UploadDeserializedValue;
}[Name];
export type NodeWidgetMap = {
  [N in NodeName]: CustomWidgetName[];
};
//#endregion

//#region Helpers
export type ComfyWidget = Widget<ComfyWidgetName>;
export type CustomWidget = Card;
export type GenericWidget = ComfyWidget | CustomWidget;
export type NormalizeValueCallback<
  V extends CustomWidgetDeserializedValuesMap<CustomWidgetName>,
  S extends BaseWidgetState = BaseWidgetState,
> = (origValue: V, unescaped: LfSyntaxUnescapeJSONPayload, state?: S) => void;
export type GenericWidgetCallback = ComfyWidgetCallback | CustomWidgetCallback;
export type CustomWidgetConstructor = (
  node: NodeType,
  inputName?: string,
  inputData?: unknown,
  app?: unknown,
  widgetName?: string,
) => { widget: GenericWidget };
export type CustomWidgetCallback = <T extends CustomWidgetName>(
  node: NodeType,
  name: T,
) => { widget: CustomWidget };
export type ComfyWidgetCallback = <T extends ComfyWidgetName>(
  node: NodeType,
  name: T,
) => { widget: ComfyWidget };
export interface WidgetFactory<
  V extends CustomWidgetDeserializedValuesMap<CustomWidgetName> = CustomWidgetDeserializedValuesMap<CustomWidgetName>,
  S extends BaseWidgetState = BaseWidgetState,
> {
  options: (wrapper: HTMLDivElement) => WidgetOptions<V, S>;
  render: CustomWidgetConstructor;
  state: WeakMap<HTMLDivElement, S>;
}
export interface WidgetOptions<
  V extends CustomWidgetDeserializedValuesMap<CustomWidgetName> = CustomWidgetDeserializedValuesMap<CustomWidgetName>,
  S extends BaseWidgetState = BaseWidgetState,
> {
  hideOnZoom: boolean;
  getState: () => S;
  getValue: () => V;
  setValue(value: string | V): void;
}
export interface BaseWidgetState {
  node: NodeType;
  wrapper: HTMLDivElement;
}
export type WidgetSetter = {
  [W in CustomWidgetName]: CustomWidgetCallback;
};
//#endregion
