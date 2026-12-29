import type { TreeNode } from "./types";

/** One way of a board: a circuit, or the cable to another board */
export interface BoardRow {
  node: TreeNode;
  /** It has a bar of its own */
  isBoard: boolean;
  /** What is further along the circuit, which is not drawn */
  beyond: TreeNode[];
}

export interface Board {
  /** Drawn as the bar that the ways leave from */
  node: TreeNode;
  /** The grid or the item before it. Also one of the supplies. */
  incoming?: TreeNode;
  /** Everything that feeds it, drawn on its left */
  supplies: TreeNode[];
  rows: BoardRow[];
  /** Set if it only connects supplies to this board */
  feeds?: TreeNode;
}

const isSupplySwitch = (node: TreeNode) =>
  !!node.config?.islanding_switch && node.children.length === 0;

/**
 * Whether an item is a board, and not a circuit or a joint. The integration
 * says so. Otherwise a board is recognised by the breakers in it.
 */
export const isBoard = ({ config, children }: TreeNode): boolean =>
  config?.board ??
  (!!config?.islanding_switch ||
    (!config?.own_load && children.some((child) => !!child.config?.protection)));

/**
 * Lists the boards of an installation, starting at the supply, each with its
 * own supplies and ways in the order they were entered.
 */
export function boardLayout(root: TreeNode, hasGrid = true): Board[] {
  const describe = (node: TreeNode, incoming?: TreeNode): Board[] => {
    const switches = node.children.filter(isSupplySwitch);
    const supplies = [...node.sources, ...switches];
    // The one from the grid stays in the middle, as on the tree
    if (incoming) supplies.splice(Math.floor(supplies.length / 2), 0, incoming);
    const before = switches
      .filter(({ sources }) => sources.length > 0)
      .map((next): Board => ({ node: next, supplies: next.sources, rows: [], feeds: node }));
    const after: Board[] = [];

    const follow = (item: TreeNode): TreeNode[] => [
      ...item.sources,
      ...item.children.flatMap((child) => {
        if (!isBoard(child)) return [child, ...follow(child)];
        after.push(...describe(child, item));
        return [];
      }),
    ];
    const rows = node.children
      .filter((child) => !isSupplySwitch(child))
      .map((child): BoardRow => {
        if (!isBoard(child)) return { node: child, isBoard: false, beyond: follow(child) };
        after.push(...describe(child, node));
        return { node: child, isBoard: true, beyond: [] };
      });
    return [...before, { node, incoming, supplies, rows }, ...after];
  };

  return root.children.flatMap((top) => describe(top, hasGrid ? root : undefined));
}
