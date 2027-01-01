import { describe, expect, it } from "vitest";
import { cableWidth, layoutTree, linkWidth, routePath, upstreamOf } from "../src/layout";
import { buildTree } from "../src/model";

const from = { x: 0, y: 100 };

describe("routePath", () => {
  it("is a straight line between nodes on the same row", () => {
    expect(routePath(from, { x: 200, y: 100 }, 50)).toBe("M0,100 H200");
  });
  it("rounds both corners going down and up", () => {
    expect(routePath(from, { x: 200, y: 200 }, 50, 0, 10)).toBe(
      "M0,100 H40 Q50,100 50,110 V190 Q50,200 60,200 H200",
    );
    expect(routePath(from, { x: 200, y: 0 }, 50, 0, 10)).toBe(
      "M0,100 H40 Q50,100 50,90 V10 Q50,0 60,0 H200",
    );
  });
  it("shrinks the corners when rows are close together", () => {
    expect(routePath(from, { x: 200, y: 108 }, 50, 0, 10)).toBe(
      "M0,100 H46 Q50,100 50,104 V104 Q50,108 54,108 H200",
    );
  });
  it("keeps offset paths parallel around the corners", () => {
    expect(routePath(from, { x: 200, y: 0 }, 50, 4, 10)).toBe(
      "M0,96 H40 Q46,96 46,90 V10 Q46,-4 60,-4 H200",
    );
    expect(routePath(from, { x: 200, y: 0 }, 50, -4, 10)).toBe(
      "M0,104 H40 Q54,104 54,90 V10 Q54,4 60,4 H200",
    );
  });
});

describe("upstreamOf", () => {
  const { nodes } = layoutTree(
    buildTree({
      type: "custom:circuit-impedance-card",
      supply: { ze: 0.35 },
      nodes: [
        { id: "cu" },
        { id: "garage", parent: "cu" },
        { id: "sockets", parent: "garage" },
        { id: "lights", parent: "cu" },
      ],
    }),
  );
  const route = (id: string) =>
    [...upstreamOf(nodes.find((n) => n.node.id === id))].map((n) => n.node.id);

  it("runs from the node back to the supply, without siblings", () => {
    expect(route("sockets")).toEqual(["sockets", "garage", "cu", ""]);
  });
  it("is only the supply when the supply is selected", () => {
    expect(route("")).toEqual([""]);
  });
  it("is empty when nothing is selected", () => {
    expect(upstreamOf(undefined).size).toBe(0);
  });
});

describe("linkWidth", () => {
  it("grows in proportion to the value", () => {
    const [none, half, full] = [0, 0.5, 1].map((v) => linkWidth(v, 1));
    expect(none).toBeLessThan(half!);
    expect(half! - none!).toBeCloseTo(full! - half!);
  });
  it("stays thin but visible when there is nothing to compare", () => {
    expect(linkWidth(0, 0)).toBe(linkWidth(0, 1));
    expect(linkWidth(0, 0)).toBeGreaterThan(0);
  });
});

describe("cableWidth", () => {
  const width = (live: number) => cableWidth({ id: "a", cable: { live, cpc: 1, length: 1 } });
  it("follows the diameter of the conductor", () => {
    expect(width(4)).toBeCloseTo(2 * width(1));
    expect(width(35)).toBeLessThan(9);
  });
  it("needs no length, and is the thinnest without a size", () => {
    expect(cableWidth({ id: "a", size: 10 })).toBe(width(10));
    expect(cableWidth({ id: "a" })).toBe(width(1));
    expect(cableWidth(undefined)).toBe(width(1));
  });
});

describe("an islanding switch", () => {
  const draw = (nodes: object[], sources: object[]) => {
    const layout = layoutTree(
      buildTree({
        type: "custom:circuit-impedance-card",
        supply: { ze: 0.35 },
        nodes: [{ id: "cu" }, { id: "lights", parent: "cu" }, ...nodes],
        sources,
      } as Parameters<typeof buildTree>[0]),
    );
    return { layout, at: (id: string) => layout.nodes.find((n) => n.node.id === id)! };
  };
  const gateway = { id: "gateway", parent: "cu", islanding_switch: true };
  const battery = { id: "battery", type: "battery", connects_to: "gateway" };

  it("is drawn between the consumer unit and its sources", () => {
    const solar = { id: "solar", type: "solar", connects_to: "gateway" };
    const { layout, at } = draw([gateway], [battery, solar]);
    expect(at("battery").x).toBe(at("").x);
    expect(at("solar").x).toBe(at("").x);
    expect(at("battery").x).toBeLessThan(at("gateway").x);
    expect(at("gateway").x).toBeLessThan(at("cu").x);
    expect(at("cu").x).toBeLessThan(at("lights").x);
    expect(at("gateway").y).toBe((at("battery").y + at("solar").y) / 2);
    // Nothing overlaps, and the supply cable does not pass through the switch
    expect(new Set(layout.nodes.map((n) => `${n.x},${n.y}`)).size).toBe(layout.nodes.length);
    expect(at("gateway").y).not.toBe(at("").y);
    expect(Math.min(...layout.nodes.map((n) => n.y))).toBeGreaterThan(0);
    expect(Math.max(...layout.nodes.map((n) => n.x))).toBeLessThan(layout.width);
    // Power from the sources runs against the link, whose origin is the unit
    expect([at("battery"), at("gateway")].map((n) => n.link!.direction)).toEqual([-1, -1]);
    expect(at("gateway").link!.to).toBe(at("cu"));
  });

  it("still leads to its circuits when it has any", () => {
    const { at } = draw([gateway, { id: "backed", parent: "gateway" }], [battery]);
    expect(at("cu").x).toBeLessThan(at("gateway").x);
    expect(at("gateway").x).toBeLessThan(at("backed").x);
  });

  it("changes nothing for any other board", () => {
    const { at } = draw([{ ...gateway, islanding_switch: undefined }], [battery]);
    expect(at("cu").x).toBeLessThan(at("gateway").x);
  });
});
