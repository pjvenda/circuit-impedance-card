import { describe, expect, it } from "vitest";
import { buildTree, cableResistance, isRing, maxZs, missingCable, partialCable } from "../src/model";
import type { CardConfig, NodeConfig } from "../src/types";

const config = (nodes: NodeConfig[]): CardConfig => ({
  type: "custom:circuit-impedance-card",
  supply: { ze: 0.35 },
  nodes,
});
const cable = { live: 2.5, cpc: 1.5, length: 25 };

describe("resistance and limits", () => {
  it("calculates R1+R2 for a radial", () => {
    expect(cableResistance(cable)).toBeCloseTo(0.48775, 5);
  });
  it("divides a ring final by four", () => {
    expect(cableResistance({ ...cable, ring: true })).toBeCloseTo(0.12194, 5);
  });
  it.each([
    ["B", 6, 7.28],
    ["B", 32, 1.37],
    ["C", 32, 0.68],
    ["D", 32, 0.34],
  ] as const)("limits %s%i to about %f ohms", (type, rating, expected) => {
    expect(Math.abs(maxZs({ type, rating }, 230)! - expected)).toBeLessThan(0.01);
  });
  it("lets max_zs override the calculated limit", () => {
    expect(maxZs({ type: "B", rating: 32, max_zs: 1667 }, 230)).toBe(1667);
  });
});

describe("tree", () => {
  it("accumulates Zs down the path and inherits protection", () => {
    const supply = buildTree(
      config([
        { id: "cu" },
        {
          id: "a",
          parent: "cu",
          cable,
          protection: { type: "B", rating: 20 },
        },
        { id: "b", parent: "a", r1_r2: 0.1 },
      ]),
    );
    const a = supply.children[0]!.children[0]!;
    const b = a.children[0]!;
    expect(a.zsHot).toBeCloseTo(0.9353, 4);
    expect(a.zsCold).toBeCloseTo(0.83775, 5);
    expect(b.zsHot).toBeCloseTo(1.0553, 4);
    expect(b.limit).toBeCloseTo(2.185, 3);
    expect(b.status).toBe("ok");
  });

  it("holds measured values to 80% of the limit", () => {
    const status = (zs: number) =>
      buildTree(
        config([
          {
            id: "a",
            protection: { type: "B", rating: 32 },
            measured: { zs },
          },
        ]),
      ).children[0]!.status;
    expect(status(0.5)).toBe("ok");
    expect(status(1.0)).toBe("warn");
    expect(status(1.2)).toBe("over");
  });

  it.each([
    ["duplicate id", [{ id: "a" }, { id: "a" }], /duplicate/],
    ["unknown parent", [{ id: "a", parent: "x" }], /unknown parent/],
    [
      "loop",
      [{ id: "r" }, { id: "a", parent: "b" }, { id: "b", parent: "a" }],
      /loop/,
    ],
    [
      "unknown size",
      [{ id: "a", cable: { live: 3, cpc: 1.5, length: 5 } }],
      /unknown size 3/,
    ],
    ["empty", [], /at least one/],
  ] as [string, NodeConfig[], RegExp][])("rejects %s", (_, nodes, message) => {
    expect(() => buildTree(config(nodes))).toThrow(message);
  });
});

describe("an incomplete cable", () => {
  it.each([
    [undefined, "cable data"],
    ["ring", "cable data"],
    ["6 m", "cable size"],
    ["ring 60 m", "cable size"],
    ["ring 2.5/1.5", "cable length"],
    ["25 mm²", "cable length"],
    ["25 mm², 3 m", "earth size"],
  ])("with %s is missing its %s", (known, missing) => expect(missingCable(known)).toBe(missing));

  it("can be a ring", () => {
    expect(isRing({ id: "a", known: "ring 2.5/1.5", ring: true })).toBe(true);
    expect(isRing({ id: "a", cable: { ...cable, ring: true } })).toBe(true);
    expect(isRing({ id: "a", cable })).toBe(false);
    expect(isRing(undefined)).toBe(false);
  });

  it("does not point out a length that is not known", () => {
    expect(partialCable("radial 2.5/1.5")).toBe("radial 2.5/1.5");
    expect(partialCable("12 m")).toBe("12 m, no cable size");
  });
});
