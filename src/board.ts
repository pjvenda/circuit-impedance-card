import type { TreeNode } from "./types";

/** One way of a board: a circuit, or the cable to another board */
export interface BoardRow {
  node: TreeNode;
  /** Line of the drawing, counted from the top */
  at: number;
  /** Column of the bar it leaves from */
  column: number;
  /** Line of the circuit it branches off, if it does not leave from the bar */
  from?: number;
  /** It leads to a bar of its own, in the next column */
  isBoard: boolean;
  /** What is further along the circuit, which is not drawn */
  beyond: TreeNode[];
}

export interface BoardSupply {
  node: TreeNode;
  at: number;
  /** The islanding switch it passes through, if that is all the switch does */
  via?: TreeNode;
}

export interface Bar {
  node: TreeNode;
  column: number;
  /** The lines it covers */
  first: number;
  last: number;
  /** The last line it covers if its supplies are drawn elsewhere */
  lastWay: number;
  /** What feeds it, besides the board before it */
  supplies: BoardSupply[];
}

/** Boards in the order they feed each other, from left to right */
export interface Schematic {
  bars: Bar[];
  rows: BoardRow[];
  /** Number of lines */
  lines: number;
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
 * Places the boards of an installation, starting at the supply. The circuits
 * of a sub-board come straight after the way that feeds it.
 */
export function boardLayout(root: TreeNode, hasGrid = true): Schematic[] {
  return root.children.map((top) => place(top, hasGrid ? root : undefined));
}

function place(top: TreeNode, grid?: TreeNode): Schematic {
  const bars: Bar[] = [];
  const rows: BoardRow[] = [];
  let next = 0;

  const addBoard = (node: TreeNode, column: number, feed?: number) => {
    const start = next;
    const bar: Bar = { node, column, first: feed ?? start, last: feed ?? start, lastWay: feed ?? start, supplies: [] };
    bars.push(bar);
    for (const child of node.children) {
      if (!isSupplySwitch(child)) bar.last = addWay(child, column);
    }
    bar.lastWay = bar.last;
    const supplies: Omit<BoardSupply, "at">[] = [
      ...(grid && feed === undefined ? [{ node: grid }] : []),
      ...node.sources.map((source) => ({ node: source })),
      ...node.children
        .filter(isSupplySwitch)
        .flatMap((via) =>
          via.sources.length > 0 ? via.sources.map((source) => ({ node: source, via })) : [{ node: via }],
        ),
    ];
    if (supplies.length === 0) return;
    // In the middle of the bar, if it is long enough
    const spare = bar.last - start + 1 - supplies.length;
    const from = start + Math.max(0, spare / 2);
    bar.supplies = supplies.map((supply, i) => ({ ...supply, at: from + i }));
    bar.last = Math.max(bar.last, from + supplies.length - 1);
    next = Math.max(next, start + supplies.length);
  };

  const addWay = (node: TreeNode, column: number, from?: number): number => {
    const at = next++;
    if (isBoard(node)) {
      rows.push({ node, at, column, from, isBoard: true, beyond: [] });
      addBoard(node, column + 1, at);
      return at;
    }
    const boards: TreeNode[] = [];
    const follow = (item: TreeNode): TreeNode[] => [
      ...item.sources,
      ...item.children.flatMap((child) => {
        if (!isBoard(child)) return [child, ...follow(child)];
        boards.push(child);
        return [];
      }),
    ];
    rows.push({ node, at, column, from, isBoard: false, beyond: follow(node) });
    for (const board of boards) addWay(board, column, at);
    return at;
  };

  addBoard(top, 0);
  return { bars, rows, lines: Math.max(next, 1) };
}
