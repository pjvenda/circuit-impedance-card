import type { TreeNode } from "./types";

/** One line of the consumer unit schematic */
export interface BoardRow {
  node: TreeNode;
  /** How many items it is behind, seen from the board */
  depth: number;
}

export interface BoardLayout {
  /** The grid, then whatever else feeds the board directly */
  supplies: BoardRow[];
  /** More than one if the supply is split before the boards */
  boards: { node: TreeNode; rows: BoardRow[] }[];
}

/**
 * Lists an installation as rows, in the order it was entered. As in the tree,
 * an islanding switch with no circuits beyond it belongs with the supplies.
 * A source that joins elsewhere is listed after the circuits there.
 */
export function boardLayout(root: TreeNode): BoardLayout {
  const supplies: BoardRow[] = [{ node: root, depth: 0 }];
  const isSupplySwitch = (node: TreeNode) =>
    !!node.config?.islanding_switch && node.children.length === 0;

  const boards = root.children.map((board) => {
    const rows: BoardRow[] = [];
    const add = (node: TreeNode, depth: number) => {
      rows.push({ node, depth });
      for (const next of [...node.children, ...node.sources]) add(next, depth + 1);
    };
    supplies.push(...board.sources.map((node) => ({ node, depth: 0 })));
    for (const child of board.children) {
      if (isSupplySwitch(child)) {
        supplies.push({ node: child, depth: 0 });
        supplies.push(...child.sources.map((node) => ({ node, depth: 1 })));
      } else {
        add(child, 0);
      }
    }
    return { node: board, rows };
  });
  return { supplies, boards };
}
