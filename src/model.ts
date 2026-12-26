import type {
  CableConfig,
  CardConfig,
  NodeConfig,
  ProtectionConfig,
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
      linkCold,
      linkHot,
      zsCold: parent.zsCold + linkCold,
      zsHot,
      measured,
      limit,
      ratio,
      status: statusFor(ratio),
      protectionLabel: protection && protectionLabel(protection),
    };
    result.children = (childrenOf.get(node.id) ?? []).map((child) =>
      build(child, result, protection),
    );
    return result;
  };

  const supply: TreeNode = {
    id: "",
    name: "Supply",
    children: [],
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
