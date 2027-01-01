import type { NodeConfig, TreeNode } from "./types";

export const COLUMN = 256;
export const ROW = 100;
export const RADIUS = 30;
const MARGIN_X = 60;
const MARGIN_Y = 44;
/** Distance from a node's centre to where links turn */
const BEND = RADIUS + 24;

export interface Point {
  x: number;
  y: number;
}

export interface PlacedNode extends Point {
  node: TreeNode;
  /** Node it is connected to, on the way to the supply */
  parent?: PlacedNode;
  link?: Link;
}

/** How the link between a node and its parent is drawn */
export interface Link {
  from: Point;
  to: Point;
  bend: number;
  /** Straight section with room for labels */
  label: { start: number; end: number; y: number };
  /** 1 when drawn from the parent to the node, -1 when drawn the other way */
  direction: 1 | -1;
}

export interface Layout {
  nodes: PlacedNode[];
  width: number;
  height: number;
}

/**
 * Left-to-right tree: one row per leaf, parents centred on their children.
 * With a single consumer unit, sources joining there are drawn beside the
 * supply. So is an islanding switch with no circuits beyond it, between the
 * consumer unit and its own sources. Other sources are drawn like circuits of
 * the node they join.
 */
export function layoutTree(root: TreeNode): Layout {
  const nodes: PlacedNode[] = [];
  let leaves = 0;
  let depthMax = 0;
  const hub = root.children.length === 1 ? root.children[0] : undefined;
  const switches = (hub?.children ?? []).filter(
    (n) => n.config?.islanding_switch && n.children.length === 0,
  );
  /** Column of the consumer unit, which leaves room for a switch before it */
  const hubDepth = switches.length > 0 ? 2 : 1;

  const place = (
    node: TreeNode,
    depth: number,
    parent?: PlacedNode,
  ): PlacedNode => {
    const placed: PlacedNode = {
      node,
      x: MARGIN_X + depth * COLUMN,
      y: 0,
      parent,
    };
    nodes.push(placed);
    depthMax = Math.max(depthMax, depth);
    const below = node === hub ? node.children.filter((c) => !switches.includes(c)) : [...node.children, ...node.sources];
    const children = below.map((c) => place(c, c === hub ? hubDepth : depth + 1, placed));
    const first = children[0];
    const last = children[children.length - 1];
    placed.y =
      first && last ? (first.y + last.y) / 2 : MARGIN_Y + leaves++ * ROW;
    return placed;
  };

  const supply = place(root, 0);
  const placedHub = nodes.find((n) => n.node === hub);
  if (hub && placedHub && hub.sources.length + switches.length > 0) {
    const before = (node: TreeNode, column: number, parent: PlacedNode): PlacedNode => {
      const placed = { node, x: MARGIN_X + column * COLUMN, y: 0, parent };
      nodes.push(placed);
      return placed;
    };
    // Each entry takes one row for each of its nodes in the first column.
    const entries = [
      ...hub.sources.map((node) => [before(node, 0, placedHub)]),
      ...switches.map((node) => {
        const own = before(node, 1, placedHub);
        const sources = node.sources.map((source) => before(source, 0, own));
        return sources.length > 0 ? sources : [own];
      }),
    ];
    // The supply stays in the middle, or just above it for an odd number.
    entries.splice(Math.floor(entries.length / 2), 0, [supply]);
    const rows = entries.flat();
    rows.forEach((n, i) => {
      n.y = placedHub.y + (i - (rows.length - 1) / 2) * ROW;
    });
    for (const own of nodes.filter((n) => switches.includes(n.node))) {
      const ys = rows.filter((n) => n.parent === own).map((n) => n.y);
      if (ys.length > 0) own.y = (ys[0]! + ys[ys.length - 1]!) / 2;
    }
    const above = MARGIN_Y - Math.min(...nodes.map((n) => n.y));
    if (above > 0) for (const n of nodes) n.y += above;
  }

  for (const placed of nodes) {
    const { parent } = placed;
    if (!parent) continue;
    if (placed !== placedHub && placed.x < parent.x) {
      placed.link = intoHub(placed, parent, -1);
    } else if (placed === placedHub) {
      placed.link = intoHub(parent, placed, 1);
    } else {
      const bend = parent.x + BEND;
      placed.link = {
        from: parent,
        to: placed,
        bend,
        label: { start: bend, end: placed.x - RADIUS, y: placed.y },
        direction: 1,
      };
    }
  }

  return {
    nodes,
    width: MARGIN_X * 2 + depthMax * COLUMN,
    height: Math.max(...nodes.map((n) => n.y)) + MARGIN_Y + 16,
  };
}

/** A link that turns just before the node it leads to, on the right */
function intoHub(from: Point, hub: Point, direction: 1 | -1): Link {
  const bend = hub.x - BEND;
  return {
    from,
    to: hub,
    bend,
    label: { start: from.x + RADIUS, end: bend, y: from.y },
    direction,
  };
}

const LINK_MIN = 1.5;
const LINK_MAX = 9;

/** Link thickness in proportion to its value, where `max` is the largest in the tree */
export function linkWidth(value: number, max: number): number {
  if (!(max > 0) || !(value > 0)) return LINK_MIN;
  return LINK_MIN + (LINK_MAX - LINK_MIN) * Math.min(1, value / max);
}

/**
 * Thickness of a cable in proportion to the diameter of its line conductor, so
 * 1 to 35 mm² stays within the same range. The thinnest if it is not known.
 */
export function cableWidth(config?: NodeConfig): number {
  return LINK_MIN * Math.sqrt(Math.max(1, config?.cable?.live ?? config?.size ?? 1));
}

/** The node and everything upstream of it, back to the supply */
export function upstreamOf(node?: PlacedNode): Set<PlacedNode> {
  const route = new Set<PlacedNode>();
  for (let n = node; n; n = n.parent) route.add(n);
  return route;
}

/**
 * SVG path from one node centre to another, turning at `bend` with rounded
 * corners. `offset` shifts the path sideways, so that two paths with opposite
 * offsets stay parallel around the corners.
 */
export function routePath(
  from: Point,
  to: Point,
  bend: number,
  offset = 0,
  radius = 14,
): string {
  const y1 = from.y - offset;
  const y2 = to.y - offset;
  if (from.y === to.y) return `M${from.x},${y1} H${to.x}`;
  const down = to.y > from.y ? 1 : -1;
  const r = Math.min(radius, Math.abs(to.y - from.y) / 2);
  const r1 = Math.max(0, r + down * offset);
  const r2 = Math.max(0, r - down * offset);
  const x = bend + down * offset;
  return [
    `M${from.x},${y1}`,
    `H${x - r1}`,
    `Q${x},${y1} ${x},${y1 + down * r1}`,
    `V${y2 - down * r2}`,
    `Q${x},${y2} ${x + r2},${y2}`,
    `H${to.x}`,
  ].join(" ");
}
