import { describe, expect, it } from 'vitest';
import { putSettingsBack, widgetOrder } from './savedOrders';
import olderOrders from './savedOrders.json';

const INPUTS = {
  LF_Clarity: {
    required: {
      image: ['IMAGE', {}],
      clarity_strength: ['FLOAT', { default: 0.5 }],
      sharpen_amount: ['FLOAT', { default: 1 }],
      blur_kernel_size: ['INT', { default: 7 }],
    },
    optional: { clarity_amount: ['FLOAT', { default: 0 }], ui_widget: ['LF_COMPARE', { default: {} }] },
  },
  LF_LoraSelector: {
    required: {
      lora: [['None', 'a.safetensors'], { default: 'None' }],
      get_civitai_info: ['BOOLEAN', { default: true }],
      weight: ['FLOAT', { default: 1 }],
      randomize: ['BOOLEAN', { default: false }],
      filter: ['STRING', { default: '' }],
      seed: ['INT', { default: 42 }],
    },
    optional: { lora_stack: ['STRING', { forceInput: true }], ui_widget: ['LF_CARDS_WITH_CHIP', { default: {} }] },
  },
  LF_MarkdownDocGenerator: {
    required: {
      prompt: ['STRING', {}],
      temperature: ['FLOAT', { default: 0.7 }],
      max_tokens: ['INT', { default: 500 }],
      seed: ['INT', { default: 42 }],
      url: ['STRING', { default: 'http://localhost' }],
      extra_context: ['STRING', { default: '' }],
    },
    optional: { ui_widget: ['LF_CODE', { default: '' }] },
  },
  LF_String: {
    required: {
      string: ['STRING', { default: '' }],
      enable_history: ['BOOLEAN', { default: true }],
      randomize: ['BOOLEAN', { default: false }],
      seed: ['INT', { default: 42 }],
    },
    optional: { ui_widget: ['LF_HISTORY', { default: {} }] },
  },
} as Record<string, unknown> as Record<string, Partial<Input>>;
const inputOf = (type: string) => INPUTS[type];
const HISTORY = { nodes: [{ id: 'one' }] };

/** The settings of one saved node as the page will read them. */
const opened = (node: Record<string, unknown>) => {
  const graph = { nodes: [{ id: 1, ...node }] };
  const moved = putSettingsBack(graph, inputOf);
  return { moved: moved.length, node: graph.nodes[0] as Record<string, unknown> };
};

describe('settings of older files', () => {
  it('reads the order the page gives a node, the choice after a seed too', () => {
    expect(widgetOrder(INPUTS.LF_LoraSelector).map(({ name }) => name)).toEqual([
      'lora', 'get_civitai_info', 'weight', 'randomize', 'filter', 'seed', 'control_after_generate', 'ui_widget',
    ]);
  });

  it('gives a setting that came in the middle its default and the widget its own value back', () => {
    const { node } = opened({ type: 'LF_Clarity', widgets_values: [0.4, 0.6, 5, HISTORY] });
    expect(node.widgets_values).toEqual([0.4, 0.6, 5, 0, HISTORY]);
  });

  it('follows a node whose settings changed their order', () => {
    const { node } = opened({
      type: 'LF_LoraSelector',
      widgets_values: [false, 0.8, true, 'a*', 7, 'fixed', 'a.safetensors', '', HISTORY],
    });
    expect(node.widgets_values).toEqual(['a.safetensors', false, 0.8, true, 'a*', 7, 'fixed', HISTORY]);
  });

  it('finds the choice after a seed one place late', () => {
    const { node } = opened({
      type: 'LF_MarkdownDocGenerator',
      widgets_values: ['', 0.5, 2000, 58, 'http://localhost:5001/v1/', 'randomize', '', 'said'],
    });
    expect(node.widgets_values).toEqual(['', 0.5, 2000, 58, 'randomize', 'http://localhost:5001/v1/', '', 'said']);
  });

  it('empties a setting that a file saved again since keeps from its neighbour, by place and by name', () => {
    const values = ['a', true, HISTORY, 7, 'fixed', HISTORY];
    expect(opened({ type: 'LF_String', widgets_values: [...values] }).node.widgets_values).toEqual(['a', true, false, 7, 'fixed', HISTORY]);
    const { node } = opened({
      type: 'LF_String',
      widgets_values: [...values],
      widgets_values_named: { string: 'a', enable_history: true, randomize: HISTORY, seed: 7, control_after_generate: 'fixed', ui_widget: HISTORY },
    });
    expect(node.widgets_values_named).toMatchObject({ randomize: false, ui_widget: HISTORY });
    expect(node.widgets_values).toEqual(['a', true, false, 7, 'fixed', HISTORY]);
  });

  it.each([
    ['is in today\'s order', { type: 'LF_String', widgets_values: ['a', true, true, 7, 'fixed', HISTORY] }],
    ['lacks only the last ones', { type: 'LF_String', widgets_values: ['a', false] }],
    ['holds nothing where a value was', { type: 'LF_String', widgets_values: ['a', null, true, 7, 'fixed', null] }],
    ['names a model that is not here', { type: 'LF_LoraSelector', widgets_values: ['gone.safetensors', true, 1, false, '', 7, 'fixed', {}] }],
    ['has more than any version had', { type: 'LF_Clarity', widgets_values: [HISTORY, 1, 2, 3, 4, 5, 6, 7] }],
    ['is not ours', { type: 'KSampler', widgets_values: [HISTORY, HISTORY] }],
    ['is unknown to the page', { type: 'LF_Gone', widgets_values: [HISTORY] }],
    ['has no settings', { type: 'LF_String' }],
  ])('leaves a node alone that %s', (_why, given) => {
    const before = structuredClone(given);
    const { moved, node } = opened(given);
    expect(moved).toBe(0);
    expect(node).toEqual({ id: 1, ...before });
  });

  it('reaches the nodes of subgraphs and of group nodes', () => {
    const old = () => ({ nodes: [{ type: 'LF_Clarity', widgets_values: [0.4, 0.6, 5, HISTORY] }] });
    const graph = { nodes: [], definitions: { subgraphs: [{ ...old(), definitions: { subgraphs: [old()] } }] }, extra: { groupNodes: { mine: old() } } };
    expect(putSettingsBack(graph, inputOf)).toHaveLength(3);
    expect(graph.extra.groupNodes.mine.nodes[0].widgets_values).toEqual([0.4, 0.6, 5, 0, HISTORY]);
  });

  it('takes a second look at what it put right and changes nothing', () => {
    const graph = { nodes: [{ type: 'LF_Clarity', widgets_values: [0.4, 0.6, 5, HISTORY] }] };
    expect(putSettingsBack(graph, inputOf)).toHaveLength(1);
    expect(putSettingsBack(graph, inputOf)).toHaveLength(0);
  });

  it('knows each older order by names and kinds it can read', () => {
    for (const orders of Object.values(olderOrders)) {
      for (const order of orders) expect(order).toMatch(/^\w+:[BCNSW](,\w+:[BCNSW])*$/);
    }
  });
});
