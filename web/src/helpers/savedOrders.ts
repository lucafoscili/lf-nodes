import olderOrders from './savedOrders.json';

/**
 * Files saved before ComfyUI wrote widget names hold a node's settings by their place alone. A setting that came in the
 * middle since then hands each one after it to its neighbour: a history widget's object lands in a switch, which then
 * reads as on. `savedOrders.json` holds the orders every LF node had in its older versions, newest first, and here each
 * setting goes back to its own name before the page reads the file.
 *
 * The orders are history: files saved today carry their names, so a node that changes needs no new line there.
 */

/** A switch, a choice, the choice after a seed, a number, a text, or a widget of ours. */
type Kind = 'B' | 'C' | 'G' | 'N' | 'S' | 'W';
interface Place {
  /** What a choice offers, where the page knows it. */
  choices?: unknown[];
  kind: Kind;
  name: string;
  /** What the widget holds in a new node. */
  value?: unknown;
}
interface SavedNode {
  id?: number | string;
  type?: string;
  widgets_values?: unknown;
  widgets_values_named?: unknown;
}
interface SavedGraph {
  definitions?: { subgraphs?: SavedGraph[] };
  extra?: { groupNodes?: Record<string, SavedGraph> };
  nodes?: SavedNode[];
}
/** What a node's settings were put back from, and what they are now. */
export interface PutBack {
  id: SavedNode['id'];
  is: unknown[];
  type: string;
  was: unknown[];
}

const CONTROL = 'control_after_generate';
const CONTROLS = ['fixed', 'increment', 'decrement', 'randomize'];
const EMPTY: Record<Kind, unknown> = { B: false, C: '', G: 'randomize', N: 0, S: '', W: {} };
const KINDS: Record<string, Kind> = { BOOLEAN: 'B', COMBO: 'C', FLOAT: 'N', INT: 'N', STRING: 'S' };
const SEEDS = ['noise_seed', 'seed'];

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);

/** Whether a widget of this kind can hold `value`. Nothing at all says nothing about whose it is. */
const fits = ({ choices, kind }: Place, value: unknown): boolean => {
  if (value === null || value === undefined) return true;
  switch (kind) {
    case 'B':
      return typeof value === 'boolean';
    case 'C':
      return choices?.length
        ? choices.some((choice) => typeof choice === typeof value)
        : typeof value === 'string' || typeof value === 'number';
    case 'G':
      return CONTROLS.includes(value as string);
    case 'N':
      return typeof value === 'number' || (typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Number(value)));
    case 'S':
      return typeof value === 'string';
    default:
      return typeof value === 'string' || typeof value === 'object';
  }
};

const misfits = (order: Place[], values: unknown[]): number =>
  values.filter((value, index) => order[index] && !fits(order[index], value)).length;

const withControls = (order: Place[]): Place[] =>
  order.flatMap((place) =>
    place.kind === 'N' && SEEDS.includes(place.name) ? [place, { kind: 'G' as Kind, name: CONTROL }] : [place],
  );

/** The same order as some old pages saved it, with the choice after a seed one place later. */
const lateControls = (order: Place[]): Place[][] => {
  const at = order.findIndex(({ kind }) => kind === 'G');
  if (at < 0 || at + 1 >= order.length) return [];
  const late = [...order];
  [late[at], late[at + 1]] = [late[at + 1], late[at]];
  return [late];
};

const OLDER = new Map<string, Place[][]>(
  Object.entries(olderOrders as Record<string, string[]>).map(([type, orders]) => [
    type,
    orders.map((order) =>
      withControls(
        order.split(',').map((place) => {
          const [name, kind] = place.split(':');
          return { kind: kind as Kind, name };
        }),
      ),
    ),
  ]),
);

/** The widgets a new node of this type has on the page, in their order. */
export const widgetOrder = (input: Partial<Input> | undefined): Place[] =>
  Object.entries({ ...input?.required, ...input?.optional }).flatMap(([name, given]) => {
    const [type, options = {}] = given as unknown as [string | unknown[], Record<string, unknown>?];
    if (options.forceInput) return [];
    const kind: Kind = Array.isArray(type) ? 'C' : KINDS[type] ?? (type.startsWith('LF_') ? 'W' : undefined);
    if (!kind) return [];
    const choices = Array.isArray(type) ? type : (options.options as unknown[] | undefined);
    const place = {
      choices: kind === 'C' ? choices : undefined,
      kind,
      name,
      value: options.default ?? (kind === 'C' ? choices?.[0] : undefined) ?? EMPTY[kind],
    };
    return type === 'INT' && (SEEDS.includes(name) || options.control_after_generate)
      ? [place, { kind: 'G' as Kind, name: CONTROL, value: EMPTY.G }]
      : [place];
  });

/** Today's settings of a node saved by place, or `null` where the page reads each one right by itself. */
const byPlace = (type: string, values: unknown[], today: Place[]): unknown[] | null => {
  const known = [today, ...(OLDER.get(type) ?? [])];
  const whole = [...known, ...known.flatMap(lateControls)].filter((order) => order.length === values.length);
  if (values.length < today.length) whole.push(today); // saved before the last ones came
  const [order] = whole.sort((one, other) => misfits(one, values) - misfits(other, values));
  if (!order) return null;

  const saved = new Map(values.map((value, index) => [order[index].name, value]));
  const own = today.map((place) => {
    const value = saved.get(place.name);
    return value !== undefined && fits(place, value) ? value : place.value;
  });
  return own.length >= values.length && values.every((value, index) => value === own[index]) ? null : own;
};

/** Puts the settings of every LF node in `graph` back to their own names, in place, and says which nodes had to move. */
export const putSettingsBack = (graph: unknown, inputOf: (type: string) => Partial<Input> | undefined): PutBack[] => {
  if (!isRecord(graph)) return [];
  const { definitions, extra, nodes } = graph as SavedGraph;
  const moved: PutBack[] = [];

  for (const node of Array.isArray(nodes) ? nodes : []) {
    const { type, widgets_values: values, widgets_values_named: named } = node ?? {};
    if (typeof type !== 'string' || !type.startsWith('LF_') || !Array.isArray(values)) continue;
    const today = widgetOrder(inputOf(type));
    if (!today.length || !values.length) continue;

    if (isRecord(named)) {
      // An older file that a newer page has saved again: the names are right, but a neighbour's value can stand there.
      const names = Object.keys(named);
      const wrong = today.filter((place) => place.name in named && !fits(place, named[place.name]));
      if (!wrong.length) continue;
      const was = [...values];
      for (const { name, value } of wrong) {
        named[name] = value;
        if (names.length === values.length) values[names.indexOf(name)] = value;
      }
      moved.push({ id: node.id, is: [...values], type, was });
      continue;
    }

    const is = byPlace(type, values, today);
    if (!is) continue;
    node.widgets_values = is;
    moved.push({ id: node.id, is, type, was: values });
  }

  const inner = [...(definitions?.subgraphs ?? []), ...Object.values(extra?.groupNodes ?? {})];
  return moved.concat(...inner.map((one) => putSettingsBack(one, inputOf)));
};
