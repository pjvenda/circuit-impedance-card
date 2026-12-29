import { describe, expect, it } from "vitest";
import { boardLayout, type BoardRow } from "../src/board";
import { buildTree } from "../src/model";
import type { CardConfig, NodeConfig, SourceConfig } from "../src/types";

const cable = { live: 2.5, cpc: 1.5, length: 20 };
const layout = (nodes: NodeConfig[], sources: SourceConfig[] = []) => {
  const config: CardConfig = { type: "x", supply: { name: "Grid", ze: 0.35 }, sources, nodes };
  const { supplies, boards } = boardLayout(buildTree(config, true));
  const names = (rows: BoardRow[]) => rows.map(({ node, depth }) => `${depth} ${node.name}`);
  return {
    supplies: names(supplies),
    boards: boards.map(({ node, rows }) => [node.name, names(rows)]),
  };
};

describe("boardLayout", () => {
  it("lists circuits in the order entered, with what is behind them", () => {
    expect(
      layout([
        { id: "cu" },
        { id: "sockets", parent: "cu", cable },
        { id: "lights", parent: "cu", cable },
        { id: "spur", parent: "sockets", cable },
      ]).boards,
    ).toEqual([["cu", ["0 sockets", "1 spur", "0 lights"]]]);
  });

  it("puts what feeds the board directly with the grid, and other sources where they join", () => {
    const { supplies, boards } = layout(
      [{ id: "cu" }, { id: "garage", parent: "cu", cable }],
      [
        { id: "battery", type: "battery", connects_to: "cu" },
        { id: "solar", type: "solar", connects_to: "garage" },
      ],
    );
    expect(supplies).toEqual(["0 Grid", "0 battery"]);
    expect(boards).toEqual([["cu", ["0 garage", "1 solar"]]]);
  });

  it("treats an islanding switch without circuits as a supply, and one with them as a row", () => {
    const at = (...more: NodeConfig[]) =>
      layout(
        [{ id: "cu" }, { id: "switch", parent: "cu", islanding_switch: true }, ...more],
        [{ id: "battery", connects_to: "switch" }],
      );
    expect(at()).toEqual({ supplies: ["0 Grid", "0 switch", "1 battery"], boards: [["cu", []]] });
    expect(at({ id: "a", parent: "switch", cable })).toEqual({
      supplies: ["0 Grid"],
      boards: [["cu", ["0 switch", "1 a", "1 battery"]]],
    });
  });

  it("gives each board of a split supply its own section", () => {
    expect(layout([{ id: "a" }, { id: "b" }, { id: "c", parent: "b", cable }]).boards).toEqual([
      ["a", []],
      ["b", ["0 c"]],
    ]);
  });
});
