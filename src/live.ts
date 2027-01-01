import { statusFor } from "./model";
import type {
  CardConfig,
  EntityList,
  SensorConfig,
  Status,
  TreeNode,
} from "./types";

export interface EntityState {
  state: string;
  attributes: Record<string, unknown>;
  last_updated?: string;
}
export type States = Record<string, EntityState | undefined>;

/** Live values for one node and the link feeding it */
export interface LiveNode {
  /**
   * Watts in the link. Positive is away from the supply for circuits, and
   * into the installation for sources.
   */
  flow?: number;
  /** Watts used at or below the node, including power from sources joining there */
  load?: number;
  amps?: number;
  /** Watts lost as heat in the link's line and neutral conductors, estimated */
  loss?: number;
  /** Measured volts at the node, with any correction applied */
  volts?: number;
  /** Volts added to the reading by `voltage_offset` */
  correction?: number;
  /**
   * State of the voltage sensor, if there is one. `missing` means it does not
   * report. `dead` means there is no voltage here, or at the last sensor
   * upstream when this node has no working one.
   */
  voltage?: "ok" | "missing" | "dead";
  /** The flow comes from the node's own sensor and not from adding others up */
  measured: boolean;
  /** Some circuits below have no reading, so the total is a minimum */
  partial: boolean;
  /** Watts at this node that no circuit below accounts for */
  remainder?: number;
  /** Readings disagree, usually because they were taken at different moments */
  settling: boolean;
  /** Share of the breaker's rating */
  ratio?: number;
  status: Status;
  /** False when the grid is off and no backup source feeds the node */
  supplied: boolean;
  /** Time of the oldest reading used here, in ms */
  updated?: number;
  stale: boolean;
}

export interface Live {
  nodes: Map<string, LiveNode>;
  /** Only when a sensor says so, or without a grid. Zero grid power is not proof. */
  gridOff: boolean;
}

const SCALE: Record<string, number> = {
  mW: 0.001,
  W: 1,
  kW: 1000,
  MW: 1_000_000,
  mA: 0.001,
  A: 1,
  mV: 0.001,
  V: 1,
  kV: 1000,
};
const GRID_OFF = ["off", "false", "disconnected", "off_grid", "off-grid", "island"];
/** Below this a circuit counts as having no voltage */
const DEAD_VOLTS = 50;

const list = (value?: EntityList): string[] =>
  value === undefined ? [] : Array.isArray(value) ? value : [value];

const sensorEntities = (sensors: SensorConfig): string[] => [
  ...list(sensors.power),
  ...list(sensors.current),
  ...list(sensors.voltage),
];

/** Every entity the card needs, so that it can ignore changes to others */
export function configuredEntities(config: CardConfig): string[] {
  const { power, current } = config.supply;
  return [
    ...sensorEntities({ power, current }),
    ...list(config.grid_status),
    ...(config.sources ?? []).flatMap(sensorEntities),
    ...config.nodes.flatMap(sensorEntities),
  ];
}

interface Reading {
  value: number;
  updated?: number;
}

function read(
  states: States,
  entities: EntityList | undefined,
  combine: (values: number[]) => number,
): Reading | undefined {
  const ids = list(entities);
  if (ids.length === 0) return undefined;
  const values: number[] = [];
  let updated: number | undefined;
  for (const id of ids) {
    const entity = states[id];
    const raw = entity?.state.trim();
    const value = raw ? Number(raw) : NaN;
    // One missing reading makes the whole total unknown, never too low.
    if (!entity || !Number.isFinite(value)) return undefined;
    const unit = String(entity.attributes["unit_of_measurement"] ?? "");
    values.push(value * (SCALE[unit] ?? 1));
    const time = Date.parse(entity.last_updated ?? "");
    if (Number.isFinite(time)) updated = Math.min(updated ?? time, time);
  }
  return { value: combine(values), updated };
}

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);
const lowest = (values: number[]) => Math.min(...values);

/** Works out the live values of every node from the current entity states */
export function readLive(
  root: TreeNode,
  config: CardConfig,
  states: States,
  now: number,
): Live {
  const nominal = config.supply.voltage ?? 230;
  const gridState =
    config.grid_status && states[config.grid_status]?.state.toLowerCase();
  const gridOff =
    !!config.supply.off_grid || (!!gridState && GRID_OFF.includes(gridState));
  const nodes = new Map<string, LiveNode>();

  const backed = new Set<string>();
  let backsAll = false;
  for (const source of config.sources ?? []) {
    if (source.backup === "all") backsAll = true;
    else for (const id of source.backup ?? []) backed.add(id);
  }

  const measure = (sensors: SensorConfig, upstreamVolts: number) => {
    const volts = read(states, sensors.voltage, lowest);
    // Checked before correcting, so that a dead circuit still counts as dead.
    const isLive = volts !== undefined && volts.value >= DEAD_VOLTS;
    const correction = (isLive && sensors.voltage_offset) || undefined;
    if (volts && correction) volts.value += correction;
    const power = read(states, sensors.power, sum);
    const current = read(states, sensors.current, sum);
    const reference = isLive ? volts.value : upstreamVolts;
    const sign = sensors.invert ? -1 : 1;
    let flow: number | undefined;
    if (power) flow = power.value * sign;
    else if (current) flow = current.value * reference * sign;
    const times = [volts, power, current]
      .map((r) => r?.updated)
      .filter((t) => t !== undefined);
    return {
      flow,
      amps: current && Math.abs(current.value),
      volts: volts?.value,
      correction,
      voltage: !sensors.voltage
        ? undefined
        : !volts
          ? ("missing" as const)
          : isLive
            ? ("ok" as const)
            : ("dead" as const),
      reference,
      updated: times.length ? Math.min(...times) : undefined,
    };
  };

  const finish = (
    node: TreeNode,
    values: Partial<LiveNode> & { reference: number },
    supplied: boolean,
  ): LiveNode => {
    const { reference, ...rest } = values;
    const amps =
      values.amps ??
      (values.flow === undefined ? undefined : Math.abs(values.flow) / reference);
    const ratio =
      amps !== undefined && node.rating ? amps / node.rating : undefined;
    const stale =
      config.stale_after !== undefined &&
      values.updated !== undefined &&
      now - values.updated > config.stale_after * 1000;
    const live: LiveNode = {
      measured: false,
      partial: false,
      settling: false,
      ...rest,
      amps,
      loss: amps !== undefined && node.linkLoop ? amps ** 2 * node.linkLoop : undefined,
      ratio,
      status: statusFor(ratio),
      supplied,
      stale,
    };
    nodes.set(node.id, live);
    return live;
  };

  const { power, current, invert } = config.supply;
  const grid = measure({ power, current, invert }, nominal);
  if (gridOff) {
    grid.flow = 0;
    grid.amps = 0;
  }

  const walk = (
    node: TreeNode,
    upstreamVolts: number,
    parentBacked: boolean,
    onlyChild: boolean,
    parentDead = false,
  ): LiveNode => {
    const isBacked = parentBacked || backed.has(node.id);
    const own = measure(node.config ?? {}, upstreamVolts);
    if (parentDead && own.voltage !== "ok") own.voltage = "dead";
    // The grid meter reads the link to the consumer unit.
    if (onlyChild && own.flow === undefined && grid.flow !== undefined) {
      own.flow = grid.flow;
      own.amps = grid.amps;
      own.updated ??= grid.updated;
    }
    const sources = node.sources.map((source) => {
      const s = measure(source.config ?? {}, own.reference);
      return finish(source, { ...s, load: s.flow, measured: s.flow !== undefined }, true);
    });
    const children = node.children.map((child) =>
      walk(child, own.reference, isBacked, false, own.voltage === "dead"),
    );

    const known = children.filter((c) => c.flow !== undefined);
    const flows = known.map((c) => c.flow!);
    // Loads add up, except several meters on one appliance, such as its plug and its own
    const isSingle = !!node.config?.single_load && known.length > 0;
    const below = isSingle ? Math.max(...flows) : sum(flows);
    const partial = isSingle
      ? known.every((c) => c.partial)
      : !!node.config?.own_load || children.some((c) => c.flow === undefined || c.partial);
    const supplying = sources.every((s) => s.flow !== undefined)
      ? sum(sources.map((s) => s.flow!))
      : undefined;

    const values: Partial<LiveNode> & { reference: number } = { ...own };
    if (own.flow !== undefined) {
      values.measured = true;
      values.load = supplying === undefined ? undefined : own.flow + supplying;
    } else if (known.length > 0) {
      values.load = below;
      values.partial = partial;
      values.flow = supplying === undefined ? undefined : below - supplying;
    }
    if (values.load !== undefined) {
      const tolerance = Math.max(50, Math.abs(below) * 0.05);
      values.settling =
        values.load < -tolerance ||
        (values.measured === true && below > values.load + tolerance);
      values.load = Math.max(0, values.load);
      if (values.measured && known.length > 0 && !values.settling) {
        values.remainder = Math.max(0, values.load - below);
      }
    }
    return finish(node, values, !gridOff || backsAll || isBacked);
  };

  const children = root.children.map((child) =>
    walk(child, nominal, false, root.children.length === 1),
  );
  if (grid.flow === undefined && children.every((c) => c.flow !== undefined)) {
    grid.flow = sum(children.map((c) => c.flow!));
    finish(root, { ...grid, load: grid.flow, partial: children.some((c) => c.partial) }, !gridOff);
  } else {
    finish(root, { ...grid, load: grid.flow, measured: grid.flow !== undefined }, !gridOff);
  }
  return { nodes, gridOff };
}

/**
 * Links that carry power to a node at this moment, back to every source now
 * supplying. Each link is given as the id of the node it belongs to. The link
 * between the supply and a circuit belongs to the circuit.
 */
export function feedingLinks(root: TreeNode, id: string, live: Live): Set<string> {
  const parents = new Map<string, TreeNode>();
  const byId = new Map<string, TreeNode>();
  (function index(node: TreeNode) {
    byId.set(node.id, node);
    for (const next of [...node.children, ...node.sources]) {
      parents.set(next.id, node);
      index(next);
    }
  })(root);

  const flow = (node: TreeNode) => live.nodes.get(node.id)?.flow;
  const links = new Set<string>();
  const seen = new Set<string>();

  const visit = (node: TreeNode) => {
    if (seen.has(node.id)) return;
    seen.add(node.id);
    const parent = parents.get(node.id);
    if (parent && !node.source) {
      const f = flow(node);
      const fed =
        parent === root
          ? !live.gridOff && (f === undefined || f > 0)
          : f === undefined || f >= 0;
      if (fed) {
        links.add(node.id);
        visit(parent);
      }
    }
    for (const child of node.children) {
      if ((flow(child) ?? 0) < 0 && !seen.has(child.id)) {
        links.add(child.id);
        visit(child);
      }
    }
    for (const source of node.sources) {
      if ((flow(source) ?? 0) > 0) links.add(source.id);
    }
  };

  const start = byId.get(id);
  if (!start) return links;
  if (start === root) {
    // Importing: show where it enters. Exporting: show what supplies it.
    if (live.gridOff) return links;
    seen.add(root.id);
    for (const child of root.children) {
      links.add(child.id);
      if ((flow(child) ?? 0) < 0) visit(child);
    }
  } else if (start.source) {
    links.add(start.id);
    if ((flow(start) ?? 0) < 0) visit(parents.get(start.id)!);
  } else {
    visit(start);
  }
  return links;
}

/**
 * Links that lead only to a node whose voltage sensor has failed, so nothing
 * confirms them. Going back from that node, they end at a working voltage
 * sensor or where something else joins. Given as the id of the node each link
 * belongs to. None of those nodes has a working sensor, so none shows a Zs.
 */
export function unprobedLinks(root: TreeNode, live: Live): Set<string> {
  const links = new Set<string>();
  const voltage = (node: TreeNode) => live.nodes.get(node.id)?.voltage;
  const visit = (node: TreeNode, path: TreeNode[]) => {
    const state = voltage(node);
    if (state === "missing" || state === "dead") {
      links.add(node.id);
      for (const above of [...path].reverse()) {
        const isShared = above.children.length + above.sources.length > 1;
        if (above === root || isShared || voltage(above) === "ok") break;
        links.add(above.id);
      }
    }
    for (const next of [...node.children, ...node.sources]) {
      visit(next, [...path, node]);
    }
  };
  visit(root, []);
  return links;
}
