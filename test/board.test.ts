import { describe, expect, it } from "vitest";
import { boardLayout, type BoardRow } from "../src/board";
import { buildTree } from "../src/model";
import type { CardConfig, NodeConfig, SourceConfig } from "../src/types";

const cable = { live: 2.5, cpc: 1.5, length: 20 };
const layout = (nodes: NodeConfig[], sources: SourceConfig[] = [], hasGrid = true) => {
  const config: CardConfig = { type: "x", supply: { name: "Grid", ze: 0.35 }, sources, nodes };
  return boardLayout(buildTree(config, true), hasGrid).map(({ node, upstream, supplies, rows }) => ({
    bar: node.name,
    upstream: upstream.map((n) => n.name),
    supplies: supplies.map((s) => (s.via ? `${s.node.name} via ${s.via.name}` : s.node.name)),
    rows: rows.map(({ node: n, depth, from }: BoardRow) =>
      from === undefined ? `${depth} ${n.name}` : `${depth} ${n.name} from ${rows[from]!.node.name}`,
    ),
  }));
};

describe("boardLayout", () => {
  it("lists circuits in the order entered, with what branches off them", () => {
    expect(
      layout([
        { id: "cu" },
        { id: "sockets", parent: "cu", cable },
        { id: "lights", parent: "cu", cable },
        { id: "spur", parent: "sockets", cable },
      ]),
    ).toEqual([
      { bar: "cu", upstream: [], supplies: ["Grid"], rows: ["0 sockets", "1 spur from sockets", "0 lights"] },
    ]);
  });

  it("puts what feeds the board beside the grid, and other sources where they join", () => {
    const nodes = [{ id: "cu" }, { id: "garage", parent: "cu", cable }];
    const sources: SourceConfig[] = [
      { id: "battery", type: "battery", connects_to: "cu" },
      { id: "solar", type: "solar", connects_to: "garage" },
    ];
    expect(layout(nodes, sources)[0]).toMatchObject({
      supplies: ["Grid", "battery"],
      rows: ["0 garage", "1 solar from garage"],
    });
    expect(layout(nodes, sources, false)[0]!.supplies).toEqual(["battery"]);
  });

  it("makes the consumer unit the bar, not the gateway before it", () => {
    const nodes: NodeConfig[] = [
      { id: "gateway", islanding_switch: true },
      { id: "cu", parent: "gateway", cable },
      { id: "a", parent: "cu", cable },
    ];
    expect(layout(nodes, [{ id: "battery", connects_to: "gateway" }])).toEqual([
      { bar: "cu", upstream: ["gateway"], supplies: ["Grid via gateway", "battery via gateway"], rows: ["0 a"] },
    ]);
    // With a circuit of its own, it is a board as well
    expect(layout([...nodes, { id: "b", parent: "gateway", cable }])[0]!.bar).toBe("gateway");
  });

  it("treats an islanding switch without circuits as part of the supplies", () => {
    const nodes = [{ id: "cu" }, { id: "switch", parent: "cu", islanding_switch: true }];
    expect(layout(nodes, [{ id: "battery", connects_to: "switch" }])[0]).toMatchObject({
      supplies: ["Grid", "battery via switch"],
      rows: [],
    });
    expect(layout(nodes)[0]!.supplies).toEqual(["Grid", "switch"]);
  });

  it("gives each board of a split supply a bar of its own", () => {
    expect(
      layout([
        { id: "tails" },
        { id: "house", parent: "tails", cable },
        { id: "annexe", parent: "tails", cable },
        { id: "a", parent: "house", cable },
        { id: "b", parent: "annexe", cable },
      ]).map(({ bar, upstream, rows }) => [bar, upstream, rows]),
    ).toEqual([["house", ["tails"], ["0 a"]], ["annexe", ["tails"], ["0 b"]]]);
  });
});
