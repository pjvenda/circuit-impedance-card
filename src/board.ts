import type { TreeNode } from "./types";

/** One circuit of the schematic, or something behind it */
export interface BoardRow {
  node: TreeNode;
  /** How many items it is behind, seen from the board */
  depth: number;
  /** Position of the row it branches off, if it is behind another */
  from?: number;
}

/** Something that feeds the board, drawn on its left */
export interface BoardSupply {
  node: TreeNode;
  /** What it passes through on the way, such as an islanding switch */
  via?: TreeNode;
}

export interface Board {
  /** Drawn as the bar that the circuits leave from */
  node: TreeNode;
  /** What is between the grid and the bar, starting at the grid */
  upstream: TreeNode[];
  supplies: BoardSupply[];
  rows: BoardRow[];
}

const isSupplySwitch = (node: TreeNode) =>
  !!node.config?.islanding_switch && node.children.length === 0;

/** Only passes power on to boards, so the bar is further along */
const passesOn = ({ config, children }: TreeNode) =>
  children.length > 0 &&
  children.every((child) => child.children.length > 0) &&
  (!!config?.islanding_switch || children.length > 1);

/**
 * Lists an installation as one schematic for each board, with the circuits in
 * the order they were entered. As in the tree, an islanding switch with no
 * circuits beyond it belongs with the supplies.
 */
export function boardLayout(root: TreeNode, hasGrid = true): Board[] {
  const find = (node: TreeNode, upstream: TreeNode[]): Board[] =>
    passesOn(node)
      ? node.children.flatMap((child) => find(child, [...upstream, node]))
      : [describe(node, upstream)];

  const describe = (node: TreeNode, upstream: TreeNode[]): Board => {
    const supplies: BoardSupply[] = [];
    const rows: BoardRow[] = [];
    const add = (next: TreeNode, depth: number, from?: number) => {
      const own = rows.push({ node: next, depth, from }) - 1;
      for (const child of [...next.children, ...next.sources]) add(child, depth + 1, own);
    };
    for (const via of upstream) supplies.push(...via.sources.map((source) => ({ node: source, via })));
    supplies.push(...node.sources.map((source) => ({ node: source })));
    for (const child of node.children) {
      if (!isSupplySwitch(child)) add(child, 0);
      else if (child.sources.length === 0) supplies.push({ node: child });
      else supplies.push(...child.sources.map((source) => ({ node: source, via: child })));
    }
    // The grid stays in the middle, as on the tree
    if (hasGrid) {
      supplies.splice(Math.floor(supplies.length / 2), 0, { node: root, via: upstream[0] });
    }
    return { node, upstream, supplies, rows };
  };

  return root.children.flatMap((top) => find(top, []));
}
