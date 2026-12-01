import { apiCall, cardPlaceholders } from '../helpers/card';
import { setProgress } from '../helpers/imageEditor/status';
import { APIMetadataEntry } from '../types/api/api';
import { CardPayload, NotifyPayload, WidgetPayloadMap } from '../types/events/events';
import { LogSeverity } from '../types/manager/manager';
import { Card } from '../types/widgets/card';
import { CardsWithChip, CardsWithChipDeserializedValue } from '../types/widgets/cardsWithChip';
import { ImageEditorState } from '../types/widgets/imageEditor';
import {
  CustomWidgetConstructor,
  CustomWidgetName,
  NodeName,
  CHART_RESULT_NODES,
  READING_RESULT_NODES,
  TEXTURE_RESULT_NODES,
  WidgetFactory,
} from '../types/widgets/widgets';
import {
  getApiRoutes,
  getComfyAPI,
  getCustomWidget,
  getLfManager,
  resolveNodeId,
} from '../utils/common';
import { resolveLfExtensionUrl } from '../utils/extensionUrl';
import { cardFactory } from '../widgets/card';
import { cardsWithChipFactory } from '../widgets/cardsWithChip';
import { carouselFactory } from '../widgets/carousel';
import { chatFactory } from '../widgets/chat';
import { chipFactory } from '../widgets/chip';
import { codeFactory } from '../widgets/code';
import { compareFactory } from '../widgets/compare';
import { controlPanelFactory } from '../widgets/controlPanel';
import { countBarChartFactory } from '../widgets/countBarChart';
import { historyFactory } from '../widgets/history';
import { imageEditorFactory } from '../widgets/imageEditor';
import { idFactory, refFactory } from '../widgets/identity';
import { masonryFactory } from '../widgets/masonry';
import { messengerFactory } from '../widgets/messenger';
import { progressbarFactory } from '../widgets/progressbar';
import { tabBarChartFactory } from '../widgets/tabBarChart';
import { textareaFactory } from '../widgets/textarea';
import { treeFactory } from '../widgets/tree';
import { uploadFactory } from '../widgets/upload';

export class LFWidgets {
  #FACTORIES: Record<CustomWidgetName, WidgetFactory> = {
    [CustomWidgetName.card]: cardFactory,
    [CustomWidgetName.carousel]: carouselFactory,
    [CustomWidgetName.cardsWithChip]: cardsWithChipFactory,
    [CustomWidgetName.chat]: chatFactory,
    [CustomWidgetName.chip]: chipFactory,
    [CustomWidgetName.code]: codeFactory,
    [CustomWidgetName.compare]: compareFactory,
    [CustomWidgetName.controlPanel]: controlPanelFactory,
    [CustomWidgetName.countBarChart]: countBarChartFactory,
    [CustomWidgetName.history]: historyFactory,
    [CustomWidgetName.id]: idFactory,
    [CustomWidgetName.imageEditor]: imageEditorFactory,
    [CustomWidgetName.masonry]: masonryFactory,
    [CustomWidgetName.messenger]: messengerFactory,
    [CustomWidgetName.progressbar]: progressbarFactory,
    [CustomWidgetName.ref]: refFactory,
    [CustomWidgetName.tabBarChart]: tabBarChartFactory,
    [CustomWidgetName.textarea]: textareaFactory,
    [CustomWidgetName.tree]: treeFactory,
    [CustomWidgetName.upload]: uploadFactory,
  };

  //#region render
  render = (name: CustomWidgetName): CustomWidgetConstructor => (node, ...args) => {
    const nodeName = node.comfyClass as NodeName;
    const regionResult = [
      NodeName.textRegionMasks,
      NodeName.regionColorStats,
      NodeName.regionFeatureSimilarity,
      NodeName.visionPatchEncode,
      ...TEXTURE_RESULT_NODES,
      ...READING_RESULT_NODES,
      ...CHART_RESULT_NODES,
      NodeName.toneProfile,
      NodeName.speechMatch,
      NodeName.speechTranscribe,
    ].includes(nodeName);
    const rendered = this.#FACTORIES[name].render(node, ...args);
    if (regionResult) {
      // Comfy restores history through onExecuted; hydrate the result view from lf_output.
      const outputNode = node as NodeType & {
        onExecuted?: (output: unknown, ...args: unknown[]) => unknown;
      };
      const previous = outputNode.onExecuted;
      outputNode.onExecuted = (output, ...executionArgs) => {
        const result = previous?.apply(node, [output, ...executionArgs]);
        const entries = (output as { lf_output?: WidgetPayloadMap[typeof name][] })?.lf_output;
        if (!Array.isArray(entries) || !entries.length || entries.some((entry) => !entry)) {
          getLfManager().log(`${nodeName}: missing lf_output widget result.`, {}, LogSeverity.Error);
          return result;
        }
        const payload = { ...entries[0], node: String(node.id) };
        // Core can map the encoder over IMAGE lists. Retain every invocation's grid.
        if (entries.length > 1 && 'dataset' in payload) {
          payload.dataset = {
            ...payload.dataset,
            nodes: entries.flatMap((entry, index) =>
              ('dataset' in entry ? entry.dataset.nodes || [] : []).map((item) => ({
                ...item, id: `${index}:${item.id}`, value: `Image ${index + 1}: ${item.value}`,
              })),
            ),
          };
        }
        this.onEvent(nodeName, new CustomEvent('lf-result', { detail: payload }), [name]);
        return result;
      };
    }
    return rendered;
  };
  //#endregion

  //#region Decorators
  decorators = {
    card: <W extends Card | CardsWithChip>(payload: CardPayload, widget: W) => {
      const { apiFlags, datasets, hashes, paths, chip } = payload;

      cardPlaceholders(widget as Card, 1);

      const value: CardsWithChipDeserializedValue = {
        props: [],
        chip,
      };
      const models: APIMetadataEntry[] = [];
      for (let index = 0; index < datasets?.length; index++) {
        const apiFlag = apiFlags[index];
        const dataset = datasets[index];
        const hash = hashes[index];
        const path = paths[index];

        models.push({ dataset, hash, path, apiFlag });
      }

      apiCall(models).then((r) => {
        for (let index = 0; index < r.length; index++) {
          const cardProps = r[index];
          if (cardProps.lfDataset) {
            value.props.push(cardProps);
          } else {
            value.props.push({
              ...cardProps,
              lfDataset: models[index].dataset,
            });
          }
        }

        widget.options.setValue(JSON.stringify(value));
        getApiRoutes().comfy.redraw();
      });
    },
  };
  //#endregion

  //#region onEvent
  onEvent = <N extends NodeName, W extends CustomWidgetName>(
    name: N,
    event: CustomEvent<WidgetPayloadMap[W]>,
    widgets: Array<W>,
  ) => {
    const lfManager = getLfManager();

    const payload = event.detail;
    const id = resolveNodeId(payload);
    if (!id) {
      lfManager.log(
        `Event '${name}' missing node identifier; present keys: ${Object.keys(payload).join(', ')}`,
        { payload, name },
        LogSeverity.Warning,
      );
      return;
    }
    const node = lfManager.getApiRoutes().comfy.getNodeById(id);

    if (node) {
      lfManager.log(
        `${node.comfyClass} (#${node.id}): event '${name}' fired`,
        { payload, node },
        LogSeverity.Info,
      );

      switch (name) {
        case NodeName.notify:
          if ('action' in payload) {
            this.#notifications.show(payload as NotifyPayload);
          }
          break;
      }

      for (let index = 0; index < widgets.length; index++) {
        const widgetName = widgets[index];
        const widget = getCustomWidget(node, widgetName);

        switch (widgetName) {
          case CustomWidgetName.imageEditor: {
            const state = widget?.options?.getState?.() as ImageEditorState | undefined;

            switch (name) {
              case NodeName.imagesEditingBreakpoint:
              case NodeName.loadAndEditImages:
                if ('value' in payload && widget) {
                  const { value } = payload;

                  lfManager.log(`Initiating JSON data fetch from path: ${value}`, {
                    widget,
                    value,
                  });

                  getApiRoutes()
                    .json.get(value)
                    .then((r) => {
                      if (r.status === LogSeverity.Success) {
                        lfManager.log(
                          'JSON data fetched successfully.',
                          { data: r.data },
                          LogSeverity.Success,
                        );

                        widget.options.setValue(JSON.stringify(r.data));
                      } else {
                        lfManager.log(
                          `Failed to fetch JSON data: ${r.message}`,
                          { response: r },
                          LogSeverity.Error,
                        );
                      }
                    })
                    .catch((error) => {
                      lfManager.log(
                        `Error during JSON fetch from path: ${error.toString()}`,
                        { error },
                        LogSeverity.Error,
                      );
                    });
                }
                break;
              default:
                if (widget && 'dataset' in payload) {
                  const { dataset } = payload;
                  widget.options.setValue(JSON.stringify(dataset));
                }
                break;
            }

            if (state && 'progress' in payload && typeof payload.progress === 'number') {
              setProgress(state, payload.progress);
            }
            break;
          }
          case CustomWidgetName.card:
          case CustomWidgetName.cardsWithChip:
            if (widget && 'apiFlags' in payload) {
              this.decorators.card(payload, widget as Card | CardsWithChip);
            }
            break;
          case CustomWidgetName.code:
          case CustomWidgetName.upload:
            if (widget && 'value' in payload) {
              const { value } = payload;
              widget.options.setValue(value);
            }
            break;
          case CustomWidgetName.masonry:
          case CustomWidgetName.progressbar:
            if (widget) {
              widget.options.setValue(JSON.stringify(payload));
            }
            break;
          case CustomWidgetName.countBarChart:
          case CustomWidgetName.tabBarChart:
            if (widget && 'datasets' in payload) {
              const { datasets } = payload;
              widget.options.setValue(JSON.stringify(datasets));
            }
            break;
          default:
            if (widget && 'dataset' in payload) {
              const { dataset } = payload;
              widget.options.setValue(JSON.stringify(dataset));
            }
            break;
        }
      }

      lfManager.getApiRoutes().comfy.redraw();
    } else {
      lfManager.log(
        `Event '${name}' was fired but its related node (#${id}) wasn't found in the graph! Skipping handling the event.`,
        { payload, name },
        LogSeverity.Warning,
      );
    }
  };
  //#endregion

  //#region Notifications
  #notifications = {
    decorate: (payload: NotifyPayload) => {
      const { action, image, message, silent, tag, title } = payload;

      const icon =
        action === 'focus tab'
          ? 'photo-search'
          : action === 'interrupt'
          ? 'x'
          : action === 'interrupt and queue'
          ? 'refresh'
          : action === 'queue prompt'
          ? 'stack-push'
          : '';

      const options: NotificationOptions = {
        body: message,
        icon: icon
          ? resolveLfExtensionUrl(`assets/svg/${icon}.svg`, {
              api: getComfyAPI(),
            })
          : undefined,
        requireInteraction: action === 'none' ? false : true,
        silent,
        tag,
      };

      if ('image' in Notification.prototype && image) {
        options.image = image;
      }

      if (Notification.permission === 'granted') {
        const notification = new Notification(title, options);

        notification.addEventListener('click', () => {
          const lfManager = getLfManager();

          const routes = getApiRoutes().comfy;
          switch (action) {
            case 'focus tab':
              window.focus();
              break;
            case 'interrupt':
              routes.interrupt();
              break;
            case 'interrupt and queue':
              routes.interrupt();
              routes.queuePrompt();
              lfManager.log(
                'New prompt queued from notification after interrupting.',
                {},
                LogSeverity.Success,
              );
              break;
            case 'queue prompt':
              routes.queuePrompt();
              lfManager.log('New prompt queued from notification.', {}, LogSeverity.Success);
              break;
          }
        });
      }
    },
    show: (payload: NotifyPayload) => {
      const lfManager = getLfManager();

      if (Notification.permission !== 'granted') {
        Notification.requestPermission().then((permission) => {
          if (permission === 'granted') {
            this.#notifications.decorate(payload);
          } else {
            lfManager.log('Notification permission denied.', {}, LogSeverity.Warning);
          }
        });
      } else {
        this.#notifications.decorate(payload);
      }
    },
  };
  //#endregion
}
