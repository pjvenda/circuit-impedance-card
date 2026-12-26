import { SOURCE_TYPES, VIEWS } from "./types";
import type {
  CableConfig,
  CardConfig,
  NodeConfig,
  ProtectionConfig,
  SensorConfig,
  SourceConfig,
  Status,
  TreeNode,
} from "./types";

/** Copper conductor resistance, mΩ/m at 20 °C, by size in mm² */
export const COPPER_MOHM_PER_M: Readonly<Record<string, number>> = {
  "1": 18.1,
  "1.5": 12.1,
  "2.5": 7.41,
  "4": 4.61,
  "6": 3.08,
  "10": 1.83,
  "16": 1.15,
  "25": 0.727,
  "35": 0.524,
};

/** Upper bound of the instantaneous trip range, as a multiple of rated current */
const TRIP_MULTIPLE = { B: 5, C: 10, D: 20 } as const;

/** Minimum voltage factor */
const C_MIN = 0.95;

/** Readings are taken with cold conductors, so they get 80% of the limit */
export const MEASURED_LIMIT_FACTOR = 0.8;

const WARN_RATIO = 0.8;

function requirePositive(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    throw new Error(`${label} must be a number greater than 0`);
  }
  return value;
}

function requireNonNegative(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    throw new Error(`${label} must be a number of 0 or more`);
  }
  return value;
}

function conductor(size: number, label: string): number {
  const value = COPPER_MOHM_PER_M[String(size)];
  if (value === undefined) {
    const sizes = Object.keys(COPPER_MOHM_PER_M)
      .sort((a, b) => Number(a) - Number(b))
      .join(", ");
    throw new Error(`${label}: unknown size ${size} mm² (use ${sizes})`);
  }
  return value;
}

/** R1+R2 for a cable, in ohms at 20 °C */
export function cableResistance(cable: CableConfig, label = "cable"): number {
  const length = requirePositive(cable.length, `${label}.length`);
  const perMetre =
    conductor(cable.live, `${label}.live`) +
    conductor(cable.cpc, `${label}.cpc`);
  const total = (perMetre * length) / 1000;
  return cable.ring ? total / 4 : total;
}

/** Maximum Zs in ohms at operating temperature */
export function maxZs(
  protection: ProtectionConfig,
  voltage: number,
  label = "protection",
): number {
  if (protection.max_zs !== undefined) {
    return requirePositive(protection.max_zs, `${label}.max_zs`);
  }
  const multiple = protection.type && TRIP_MULTIPLE[protection.type];
  if (!multiple) {
    throw new Error(`${label}.type must be B, C or D unless max_zs is set`);
  }
  const rating = requirePositive(protection.rating, `${label}.rating`);
  return (voltage * C_MIN) / (multiple * rating);
}

function protectionLabel(p: ProtectionConfig): string {
  return p.type && p.rating ? `${p.type}${p.rating}` : "Custom limit";
}

function statusFor(ratio: number | undefined): Status {
  if (ratio === undefined) return "none";
  if (ratio > 1) return "over";
  return ratio > WARN_RATIO ? "warn" : "ok";
}

function checkSensors(sensors: SensorConfig, label: string): void {
  for (const key of ["power", "current", "voltage"] as const) {
    const value = sensors[key];
    if (value === undefined) continue;
    const ids: unknown[] = Array.isArray(value) ? value : [value];
    if (!ids.length || !ids.every((id) => typeof id === "string" && id.includes("."))) {
      throw new Error(`${label}.${key} must be an entity id or a list of them`);
    }
  }
}

/** Validates the config and returns the supply node with the full tree below it */
export function buildTree(config: CardConfig): TreeNode {
  if (!config.supply) throw new Error("supply is required");
  const ze = requireNonNegative(config.supply.ze, "supply.ze");
  const voltage = requirePositive(
    config.supply.voltage ?? 230,
    "supply.voltage",
  );
  const factor = requirePositive(
    config.temperature_factor ?? 1.2,
    "temperature_factor",
  );
  if (!Array.isArray(config.nodes) || config.nodes.length === 0) {
    throw new Error("nodes must contain at least one entry");
  }

  const ids = new Set<string>();
  for (const node of config.nodes) {
    if (!node?.id) throw new Error("every node needs an id");
    if (ids.has(node.id)) throw new Error(`duplicate node id: ${node.id}`);
    ids.add(node.id);
    checkSensors(node, node.id);
  }
  const { power, current } = config.supply;
  checkSensors({ power, current }, "supply");
  if (config.default_view !== undefined && !VIEWS.includes(config.default_view)) {
    throw new Error(`default_view must be one of: ${VIEWS.join(", ")}`);
  }
  if (config.stale_after !== undefined) {
    requirePositive(config.stale_after, "stale_after");
  }

  const childrenOf = new Map<string | undefined, NodeConfig[]>();
  for (const node of config.nodes) {
    if (node.parent !== undefined && !ids.has(node.parent)) {
      throw new Error(`${node.id}: unknown parent ${node.parent}`);
    }
    const siblings = childrenOf.get(node.parent) ?? [];
    siblings.push(node);
    childrenOf.set(node.parent, siblings);
  }

  const sourcesAt = new Map<string, SourceConfig[]>();
  const sourceIds = new Set<string>();
  for (const source of config.sources ?? []) {
    if (!source?.id) throw new Error("every source needs an id");
    if (ids.has(source.id) || sourceIds.has(source.id)) {
      throw new Error(`duplicate id: ${source.id}`);
    }
    sourceIds.add(source.id);
    if (source.type !== undefined && !SOURCE_TYPES.includes(source.type)) {
      throw new Error(`${source.id}.type must be one of: ${SOURCE_TYPES.join(", ")}`);
    }
    const at = source.connects_to ?? childrenOf.get(undefined)?.[0]?.id;
    if (at === undefined || !ids.has(at)) {
      throw new Error(`${source.id}: unknown connects_to ${at}`);
    }
    const { backup } = source;
    if (backup !== undefined && backup !== "all") {
      if (!Array.isArray(backup)) {
        throw new Error(`${source.id}.backup must be all or a list of node ids`);
      }
      const unknown = backup.find((id) => !ids.has(id));
      if (unknown !== undefined) {
        throw new Error(`${source.id}.backup: unknown node ${unknown}`);
      }
    }
    checkSensors(source, source.id);
    if (source.ze !== undefined) requireNonNegative(source.ze, `${source.id}.ze`);
    if (source.fault_current !== undefined) {
      requirePositive(source.fault_current, `${source.id}.fault_current`);
    }
    sourcesAt.set(at, [...(sourcesAt.get(at) ?? []), source]);
  }

  let visited = 0;

  const build = (
    node: NodeConfig,
    parent: TreeNode,
    inherited?: ProtectionConfig,
  ): TreeNode => {
    visited++;
    let linkCold = 0;
    if (node.r1_r2 !== undefined) {
      linkCold = requireNonNegative(node.r1_r2, `${node.id}.r1_r2`);
    } else if (node.cable) {
      linkCold = cableResistance(node.cable, `${node.id}.cable`);
    }
    const linkHot = linkCold * factor;
    const zsHot = parent.zsHot + linkHot;

    const protection = node.protection ?? inherited;
    const limit = protection
      ? maxZs(protection, voltage, `${node.id}.protection`)
      : undefined;
    const measured =
      node.measured?.zs === undefined
        ? undefined
        : requirePositive(node.measured.zs, `${node.id}.measured.zs`);

    let ratio: number | undefined;
    if (limit !== undefined) {
      ratio =
        measured !== undefined
          ? measured / (limit * MEASURED_LIMIT_FACTOR)
          : zsHot / limit;
    }

    const result: TreeNode = {
      id: node.id,
      name: node.name ?? node.id,
      config: node,
      children: [],
      sources: [],
      linkCold,
      linkHot,
      zsCold: parent.zsCold + linkCold,
      zsHot,
      measured,
      limit,
      ratio,
      status: statusFor(ratio),
      protectionLabel: protection && protectionLabel(protection),
      rating: protection?.rating,
    };
    result.children = (childrenOf.get(node.id) ?? []).map((child) =>
      build(child, result, protection),
    );
    // Like a circuit, a source has a cable and a Zs at its far end. It does
    // not inherit protection, because its own device is usually separate.
    result.sources = (sourcesAt.get(node.id) ?? []).map((source) => {
      const {
        connects_to: _at,
        backup: _backup,
        type: _type,
        ze: _ze,
        fault_current: _fault,
        ...rest
      } = source;
      visited--;
      return { ...build(rest, result), source };
    });
    return result;
  };

  const supply: TreeNode = {
    id: "",
    name: config.supply.name ?? "Supply",
    children: [],
    sources: [],
    linkCold: 0,
    linkHot: 0,
    zsCold: ze,
    zsHot: ze,
    status: "none",
  };
  supply.children = (childrenOf.get(undefined) ?? []).map((node) =>
    build(node, supply),
  );

  // Nodes in a parent loop are never reached from the supply.
  if (visited !== config.nodes.length) {
    throw new Error("nodes contain a parent loop");
  }
  return supply;
}

export interface IslandStep {
  node: TreeNode;
  /** Ohms added on the way to this node, at operating temperature */
  adds: number;
  /** Id of the node that the link just crossed belongs to */
  link?: string;
}

/** Loop impedance at a node when a source feeds it without the grid */
export interface IslandResult {
  source: TreeNode;
  /** Ohms at operating temperature */
  zs: number;
  /** Amps the protective device needs to trip in time */
  needed?: number;
  /** Amps available, limited by the loop and by the source */
  available?: number;
  /** Needed current as a share of the available current */
  ratio?: number;
  status: Status;
  /** From the source to the node */
  route: IslandStep[];
}

/**
 * Results with the grid disconnected, for every node that a source with
 * `backup` feeds. Where several do, the worst result is kept. There is no
 * status unless the source's fault current is known, because an inverter
 * limits it and a low impedance alone does not show that a breaker trips.
 */
export function islandResults(
  root: TreeNode,
  config: CardConfig,
): Map<string, IslandResult> {
  const minVoltage = (config.supply.voltage ?? 230) * C_MIN;
  const results = new Map<string, IslandResult>();
  const parents = new Map<TreeNode, TreeNode>();
  const all: TreeNode[] = [];
  (function index(node: TreeNode) {
    if (node !== root) all.push(node);
    for (const next of [...node.children, ...node.sources]) {
      parents.set(next, node);
      index(next);
    }
  })(root);
  const upTo = (node: TreeNode) => {
    const path: TreeNode[] = [];
    for (let n: TreeNode | undefined = node; n && n !== root; n = parents.get(n)) {
      path.push(n);
    }
    return path;
  };
  // Links in the order crossed: up from the source, then down to the target.
  const routeBetween = (source: TreeNode, target: TreeNode): IslandStep[] | undefined => {
    const up = upTo(source);
    const down = upTo(target);
    const meet = up.find((n) => down.includes(n));
    if (!meet) return undefined;
    const steps: IslandStep[] = [{ node: source, adds: source.source?.ze ?? 0 }];
    for (const n of up.slice(0, up.indexOf(meet))) {
      steps.push({ node: parents.get(n)!, adds: n.linkHot, link: n.id });
    }
    for (const n of down.slice(0, down.indexOf(meet)).reverse()) {
      steps.push({ node: n, adds: n.linkHot, link: n.id });
    }
    return steps;
  };

  for (const source of all) {
    const backup = source.source?.backup;
    if (!backup) continue;
    for (const target of all) {
      const covered =
        target === source ||
        backup === "all" ||
        upTo(target).some((n) => backup.includes(n.id));
      const route = covered ? routeBetween(source, target) : undefined;
      if (!route) continue;
      const zs = route.reduce((total, step) => total + step.adds, 0);
      const limit = target === source ? undefined : target.limit;
      const needed = limit === undefined ? undefined : minVoltage / limit;
      const fault = source.source?.fault_current;
      const available =
        fault === undefined ? undefined : zs > 0 ? Math.min(fault, minVoltage / zs) : fault;
      const ratio =
        needed === undefined || available === undefined ? undefined : needed / available;
      const old = results.get(target.id);
      const isWorse =
        !old ||
        target === source ||
        (old.source !== target &&
          (ratio === undefined
            ? old.ratio !== undefined || zs > old.zs
            : old.ratio !== undefined && ratio > old.ratio));
      if (isWorse) {
        results.set(target.id, {
          source, zs, needed, available, ratio, status: statusFor(ratio), route,
        });
      }
    }
  }
  return results;
}
