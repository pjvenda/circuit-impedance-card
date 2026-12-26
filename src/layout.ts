import type { TreeNode } from "./types";

export const COLUMN = 224;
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
