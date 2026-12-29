import { describe, expect, it } from "vitest";
import { boardLayout } from "../src/board";
import { buildTree } from "../src/model";
import type { CardConfig, NodeConfig, SourceConfig } from "../src/types";

const cable = { live: 2.5, cpc: 1.5, length: 20 };
const layout = (nodes: NodeConfig[], sources: SourceConfig[] = [], hasGrid = true) => {
  const config: CardConfig = { type: "x", supply: { name: "Grid", ze: 0.35 }, sources, nodes };
  return boardLayout(buildTree(config, true), hasGrid).map(({ node, supplies, rows, feeds }) => ({
    bar: node.name,
    supplies: supplies.map(({ name }) => name),
    rows: rows.map((row) =>
      [row.node.name, row.isBoard && "(board)", ...row.beyond.map(({ name }) => `+${name}`)]
        .filter(Boolean)
        .join(" "),
    ),
    ...(feeds ? { feeds: feeds.name } : {}),
  }));
};
const protection = { type: "B", rating: 16 } as const;

describe("boardLayout", () => {
  it("lists only the ways of a board, and says what is further along", () => {
    expect(
      layout(
        [
          { id: "cu" },
          { id: "sockets", parent: "cu", protection },
          { id: "lights", parent: "cu", protection },
          { id: "spur", parent: "sockets", cable },
          { id: "plug", parent: "spur", plug: true },
        ],
        [{ id: "charger", connects_to: "lights" }],
      ),
    ).toEqual([
      { bar: "cu", supplies: ["Grid"], rows: ["sockets +spur +plug", "lights +charger"] },
    ]);
  });

  it("draws a sub-board in the same way, after the board that feeds it", () => {
    const nodes: NodeConfig[] = [
      { id: "cu" },
      { id: "garage", parent: "cu", protection },
      { id: "lights", parent: "cu", protection },
      { id: "a", parent: "garage", protection },
    ];
    expect(layout(nodes, [{ id: "solar", type: "solar", connects_to: "garage" }])).toEqual([
      { bar: "cu", supplies: ["Grid"], rows: ["garage (board)", "lights"] },
      { bar: "garage", supplies: ["cu", "solar"], rows: ["a"] },
    ]);
  });

  it("draws a gateway as a board, with supplies on one side and feeds on the other", () => {
    const nodes: NodeConfig[] = [
      { id: "gateway", islanding_switch: true },
      { id: "cu", parent: "gateway", cable },
      { id: "a", parent: "cu", protection },
    ];
    const sources: SourceConfig[] = [
      { id: "solar", type: "solar", connects_to: "gateway" },
      { id: "battery", type: "battery", connects_to: "gateway" },
    ];
    expect(layout(nodes, sources)).toEqual([
      { bar: "gateway", supplies: ["solar", "Grid", "battery"], rows: ["cu (board)"] },
      { bar: "cu", supplies: ["gateway"], rows: ["a"] },
    ]);
    expect(layout(nodes, sources, false)[0]!.supplies).toEqual(["solar", "battery"]);
  });

  it("believes what it is told about boards", () => {
    const nodes = (joint: Partial<NodeConfig>, unit: Partial<NodeConfig>): NodeConfig[] => [
      { id: "cu" },
      { id: "x", parent: "cu", ...joint },
      { id: "y", parent: "x", protection, ...unit },
      { id: "z", parent: "y" },
    ];
    // A fused spur does not make a circuit a board
    expect(layout(nodes({ own_load: true }, {}))[0]!.rows).toEqual(["x +y +z"]);
    // A board beyond a joint is still drawn, though its breakers are not known
    expect(layout(nodes({ board: false }, { board: true }))).toEqual([
      { bar: "cu", supplies: ["Grid"], rows: ["x"] },
      { bar: "y", supplies: ["x"], rows: ["z"] },
    ]);
  });

  it("puts an islanding switch that only connects supplies before the board it feeds", () => {
    const nodes = [{ id: "cu" }, { id: "switch", parent: "cu", islanding_switch: true }];
    expect(layout(nodes, [{ id: "battery", connects_to: "switch" }])).toEqual([
      { bar: "switch", supplies: ["battery"], rows: [], feeds: "cu" },
      { bar: "cu", supplies: ["Grid", "switch"], rows: [] },
    ]);
    expect(layout(nodes)).toHaveLength(1);
  });
});
