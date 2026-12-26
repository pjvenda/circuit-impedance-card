import type { TreeNode } from "./types";

export const COLUMN = 256;
export const ROW = 100;
const MARGIN_X = 60;
const MARGIN_Y = 44;

export interface PlacedNode {
  node: TreeNode;
  x: number;
  y: number;
  parent?: PlacedNode;
}

export interface Layout {
  nodes: PlacedNode[];
  width: number;
  height: number;
}

/** Left-to-right tree: one row per leaf, parents centred on their children */
export function layoutTree(root: TreeNode): Layout {
  const nodes: PlacedNode[] = [];
  let leaves = 0;
  let depthMax = 0;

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
    const children = node.children.map((c) => place(c, depth + 1, placed));
    const first = children[0];
    const last = children[children.length - 1];
    placed.y =
      first && last ? (first.y + last.y) / 2 : MARGIN_Y + leaves++ * ROW;
    return placed;
  };

  place(root, 0);
  return {
    nodes,
    width: MARGIN_X * 2 + depthMax * COLUMN,
    height: MARGIN_Y * 2 + (leaves - 1) * ROW + 16,
  };
}

const LINK_MIN = 1.5;
const LINK_MAX = 9;

/** Link thickness in proportion to its value, where `max` is the largest in the tree */
export function linkWidth(value: number, max: number): number {
  if (!(max > 0) || !(value > 0)) return LINK_MIN;
  return LINK_MIN + (LINK_MAX - LINK_MIN) * Math.min(1, value / max);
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
  from: { x: number; y: number },
  to: { x: number; y: number },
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
