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

// The published figures below match reference.json in the integration, which
// gives their sources. A test compares them.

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

/**
 * Permitted voltage drop on a public supply, as a fraction of nominal.
 * Recommended in BS 7671 Appendix 4, as reported by the IET.
 */
const DROP_LIMIT = { lighting: 0.03, other: 0.05 } as const;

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

/** Line plus neutral resistance of a cable, in ohms at 20 °C */
export function cableLoop(cable: CableConfig, label = "cable"): number {
  const cpc = cable.neutral ?? cable.live;
  conductor(cpc, `${label}.neutral`);
  return cableResistance({ ...cable, cpc }, label);
}

/** Whether its cable is a ring final, also when its size or length is not known */
export function isRing(config: NodeConfig | undefined): boolean {
  return !!(config?.cable?.ring ?? config?.ring);
}

/** Maximum Zs in ohms at operating temperature. Unknown without a type or `max_zs`. */
export function maxZs(
  protection: ProtectionConfig,
  voltage: number,
  label = "protection",
): number | undefined {
  if (protection.max_zs !== undefined) {
    return requirePositive(protection.max_zs, `${label}.max_zs`);
  }
  // A rating alone is enough for the Load view, but gives no Zs limit.
  if (protection.type === undefined && protection.rating !== undefined) {
    requirePositive(protection.rating, `${label}.rating`);
    return undefined;
  }
  const multiple = protection.type && TRIP_MULTIPLE[protection.type];
  if (!multiple) {
    throw new Error(`${label}.type must be B, C or D unless max_zs is set`);
  }
  const rating = requirePositive(protection.rating, `${label}.rating`);
  return (voltage * C_MIN) / (multiple * rating);
}

function protectionLabel(p: ProtectionConfig): string {
  if (p.type && p.rating) return `${p.type}${p.rating}`;
  return p.rating ? `${p.rating} A` : "Custom limit";
}

export function statusFor(ratio: number | undefined): Status {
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
  const { voltage_offset: offset } = sensors;
  if (offset === undefined) return;
  if (typeof offset !== "number" || !Number.isFinite(offset)) {
    throw new Error(`${label}.voltage_offset must be a number of volts`);
  }
  if (sensors.voltage === undefined) {
    throw new Error(`${label}.voltage_offset needs a voltage sensor`);
  }
}

/**
 * Validates the config and returns the supply node with the full tree below
 * it. Only an installation from the integration may lack a Ze.
 */
export function buildTree(config: CardConfig, fromIntegration = false): TreeNode {
  if (!config.supply) throw new Error("supply is required");
  const zeKnown = !fromIntegration || config.supply.ze !== undefined;
  const ze = zeKnown ? requireNonNegative(config.supply.ze, "supply.ze") : 0;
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
    sourcesAt.set(at, [...(sourcesAt.get(at) ?? []), source]);
  }

  let visited = 0;

  const build = (
    node: NodeConfig,
    parent: TreeNode,
    inherited?: ProtectionConfig | null,
    parentLighting = false,
  ): TreeNode => {
    visited++;
    // On the supply itself, no cable means that `ze` already includes it.
    const isMissing =
      node.missing ??
      (!fromIntegration && !node.cable && node.r1_r2 === undefined && parent !== supply);
    let linkCold = 0;
    if (node.r1_r2 !== undefined) {
      linkCold = requireNonNegative(node.r1_r2, `${node.id}.r1_r2`);
    } else if (node.cable) {
      linkCold = cableResistance(node.cable, `${node.id}.cable`);
    }
    const linkHot = linkCold * factor;
    let linkLoop: number | undefined = 0;
    if (node.cable) linkLoop = cableLoop(node.cable, `${node.id}.cable`) * factor;
    else if (linkCold > 0) linkLoop = undefined;
    // Voltage drop is measured from the consumer unit if its cable is not known.
    else if ((isMissing && parent !== supply) || node.plug) linkLoop = undefined;
    const lighting = node.lighting ?? parentLighting;
    const zsHot = parent.zsHot + linkHot;

    const guesses = node.guess
      ? [...parent.guesses, { name: node.name ?? node.id, basis: node.guess }]
      : parent.guesses;
    const missing = isMissing
      ? [...parent.missing, node.name ?? node.id]
      : parent.missing;

    const protection = node.protection === undefined ? inherited : node.protection;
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
      // A guess proves nothing, and a Zs with parts left out only that it is too high.
      const isCertain = guesses.length === 0 && zeKnown && !node.plug;
      if (measured === undefined && (!isCertain || (missing.length > 0 && ratio <= 1))) {
        ratio = undefined;
      }
    }

    const result: TreeNode = {
      id: node.id,
      name: node.name ?? node.id,
      config: node,
      children: [],
      sources: [],
      linkCold,
      linkHot,
      linkLoop,
      dropLimit: lighting ? DROP_LIMIT.lighting : DROP_LIMIT.other,
      zsCold: parent.zsCold + linkCold,
      zsHot,
      measured,
      guesses,
      isMissing,
      missing,
      zeKnown,
      limit,
      ratio,
      status: statusFor(ratio),
      protectionLabel: protection ? protectionLabel(protection) : undefined,
      rating: protection?.rating,
    };
    result.children = (childrenOf.get(node.id) ?? []).map((child) =>
      build(child, result, protection, lighting),
    );
    // Like a circuit, a source has a cable and a Zs at its far end. It does
    // not inherit protection, because its own device is usually separate.
    result.sources = (sourcesAt.get(node.id) ?? []).map((source) => {
      const {
        connects_to: _at,
        backup: _backup,
        type: _type,
        ze: _ze,
        ze_unknown: _zeUnknown,
        ...rest
      } = source;
      visited--;
      const ze_unknown = source.ze_unknown ?? (!!source.backup && source.ze === undefined);
      return {
        ...build(rest, result),
        source: { ...source, ze_unknown },
        dropLimit: undefined,
      };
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
    guesses: config.supply.guess
      ? [{ name: config.supply.name ?? "Supply", basis: config.supply.guess }]
      : [],
    isMissing: false,
    missing: [],
    zeKnown,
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
  isGuess: boolean;
  /** Name of the part whose impedance is not known, if this is one */
  missing?: string;
}

/** Loop impedance at a node when a source feeds it without the grid */
export interface IslandResult {
  source: TreeNode;
  /** Ohms at operating temperature */
  zs: number;
  /** From the source to the node */
  route: IslandStep[];
  /** Some of the route rests on a guess */
  isGuess: boolean;
  /** Parts of the route that are not known and are left out */
  missing: string[];
}

/**
 * Results with the grid disconnected, for every node that a source with
 * `backup` feeds. Where several do, the highest Zs is kept. It is
 * not compared with the breaker's limit, which assumes a grid supply.
 */
export function islandResults(root: TreeNode): Map<string, IslandResult> {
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
    const across = (link: TreeNode, node: TreeNode): IslandStep => ({
      node,
      adds: link.linkHot,
      link: link.id,
      isGuess: link.config?.guess !== undefined,
      missing: link.isMissing ? link.name : undefined,
    });
    const steps: IslandStep[] = [
      {
        node: source,
        adds: source.source?.ze ?? 0,
        isGuess: false,
        missing: source.source?.ze_unknown ? source.name : undefined,
      },
    ];
    for (const n of up.slice(0, up.indexOf(meet))) steps.push(across(n, parents.get(n)!));
    for (const n of down.slice(0, down.indexOf(meet)).reverse()) steps.push(across(n, n));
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
      const isGuess = route.some((step) => step.isGuess);
      const missing = [...new Set(route.flatMap((step) => step.missing ?? []))];
      const old = results.get(target.id);
      if (!old || target === source || (old.source !== target && zs > old.zs)) {
        results.set(target.id, { source, zs, route, isGuess, missing });
      }
    }
  }
  return results;
}

/**
 * What is missing from a cable whose details do not add up to a resistance.
 * `known` is the part that was entered, as the integration writes it.
 */
export function missingCable(known: string | undefined): string {
  if (!known) return "cable data";
  if (!/mm²|\d\/\d/.test(known)) return / m$/.test(known) ? "cable size" : "cable data";
  return / m$/.test(known) ? "earth size" : "cable length";
}

/**
 * The entered part of an incomplete cable, with what is missing. A length is
 * often not known, which is no mistake, so it is not pointed out.
 */
export function partialCable(known: string): string {
  const missing = missingCable(known);
  return missing === "cable length" ? known : `${known}, no ${missing}`;
}
