import { describe, expect, it } from "vitest";
import { boardLayout } from "../src/board";
import { buildTree } from "../src/model";
import type { CardConfig, NodeConfig, SourceConfig } from "../src/types";

const cable = { live: 2.5, cpc: 1.5, length: 20 };
/** One text for each line: "column name", with what it branches off or hides */
const layout = (nodes: NodeConfig[], sources: SourceConfig[] = [], hasGrid = true) => {
  const config: CardConfig = { type: "x", supply: { name: "Grid", ze: 0.35 }, sources, nodes };
  return boardLayout(buildTree(config, true), hasGrid).map(({ bars, rows, lines }) => ({
    bars: bars.map(({ node, column, first, last }) => `${column} ${node.name} ${first}-${last}`),
    supplies: bars.flatMap(({ node, supplies }) =>
      supplies.map((s) => `${s.at} ${s.node.name}${s.via ? ` via ${s.via.name}` : ""} to ${node.name}`),
    ),
    rows: rows.map(({ node, at, column, from, isBoard, beyond }) =>
      [at, column, node.name, from !== undefined && `from ${from}`, isBoard && "(board)", ...beyond.map((b) => `+${b.name}`)]
        .filter((part) => part !== false)
        .join(" "),
    ),
    lines,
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
      {
        bars: ["0 cu 0-1"],
        supplies: ["0.5 Grid to cu"],
        rows: ["0 0 sockets +spur +plug", "1 0 lights +charger"],
        lines: 2,
      },
    ]);
  });

  it("puts boards in the order they feed each other, with circuits where they are fed", () => {
    const nodes: NodeConfig[] = [
      { id: "gateway", islanding_switch: true },
      { id: "cu", parent: "gateway", cable },
      { id: "sockets", parent: "cu", protection },
      { id: "garage", parent: "cu", protection },
      { id: "immersion", parent: "cu", protection },
      { id: "a", parent: "garage", protection },
    ];
    const sources: SourceConfig[] = [
      { id: "solar", type: "solar", connects_to: "gateway" },
      { id: "battery", type: "battery", connects_to: "gateway" },
    ];
    expect(layout(nodes, sources)).toEqual([
      {
        bars: ["0 gateway 0-2", "1 cu 0-4", "2 garage 2-3"],
        supplies: ["0 Grid to gateway", "1 solar to gateway", "2 battery to gateway"],
        rows: ["0 0 cu (board)", "1 1 sockets", "2 1 garage (board)", "3 2 a", "4 1 immersion"],
        lines: 5,
      },
    ]);
    expect(layout(nodes, sources, false)[0]!.supplies).toHaveLength(2);
  });

  it("makes room for the supplies of a sub-board", () => {
    const nodes: NodeConfig[] = [
      { id: "cu" },
      { id: "garage", parent: "cu", protection },
      { id: "lights", parent: "cu", protection },
      { id: "a", parent: "garage", protection },
    ];
    const sources = ["s1", "s2"].map((id): SourceConfig => ({ id, type: "solar", connects_to: "garage" }));
    expect(layout(nodes, sources)[0]).toMatchObject({
      bars: ["0 cu 0-3", "1 garage 0-2"],
      supplies: ["1.5 Grid to cu", "1 s1 to garage", "2 s2 to garage"],
      rows: ["0 0 garage (board)", "1 1 a", "3 0 lights"],
    });
  });

  it("believes what it is told about boards", () => {
    const nodes = (joint: Partial<NodeConfig>, unit: Partial<NodeConfig>): NodeConfig[] => [
      { id: "cu" },
      { id: "x", parent: "cu", ...joint },
      { id: "y", parent: "x", protection, ...unit },
      { id: "z", parent: "y" },
    ];
    // A fused spur does not make a circuit a board
    expect(layout(nodes({ own_load: true }, {}))[0]!.rows).toEqual(["0 0 x +y +z"]);
    // A board beyond a joint is still drawn, though its breakers are not known
    expect(layout(nodes({ board: false }, { board: true }))[0]).toMatchObject({
      bars: ["0 cu 0-0", "1 y 1-2"],
      rows: ["0 0 x", "1 0 y from 0 (board)", "2 1 z"],
    });
  });

  it("puts an islanding switch that only connects supplies on their side", () => {
    const nodes = [{ id: "cu" }, { id: "switch", parent: "cu", islanding_switch: true }];
    expect(layout(nodes, [{ id: "battery", connects_to: "switch" }])).toEqual([
      { bars: ["0 cu 0-1"], supplies: ["0 Grid to cu", "1 battery via switch to cu"], rows: [], lines: 2 },
    ]);
    expect(layout(nodes)[0]!.supplies).toEqual(["0 Grid to cu", "1 switch to cu"]);
  });
});
