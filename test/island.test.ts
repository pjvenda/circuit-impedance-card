import { describe, expect, it } from "vitest";
import { buildTree, islandResults } from "../src/model";
import type { CardConfig, SourceConfig } from "../src/types";

const cable = { live: 2.5, cpc: 1.5, length: 25 };
const linkHot = 0.48775 * 1.2;
const run = (sources: SourceConfig[]) => {
  const config: CardConfig = {
    type: "custom:circuit-impedance-card",
    supply: { ze: 0.35 },
    sources,
    nodes: [
      { id: "cu" },
      { id: "kitchen", parent: "cu", cable, protection: { type: "B", rating: 20 }, measured: { zs: 0.86 } },
      { id: "lights", parent: "cu", protection: { type: "B", rating: 6 } },
      { id: "rcd", parent: "cu", cable, protection: { max_zs: 1667 } },
      { id: "garage", parent: "cu", r1_r2: 0.1 },
      { id: "bench", parent: "garage", r1_r2: 0.2 },
    ],
  };
  return islandResults(buildTree(config));
};
const battery = (extra: Partial<SourceConfig> = {}): SourceConfig => ({
  id: "battery",
  backup: "all",
  ze: 0.05,
  r1_r2: 0.1,
  ...extra,
});

describe("islandResults", () => {
  it("adds up source, its cable and the circuit, without the grid's Ze or test results", () => {
    const r = run([battery()]);
    expect(r.get("cu")!.zs).toBeCloseTo(0.05 + 0.12);
    expect(r.get("kitchen")!.zs).toBeCloseTo(0.05 + 0.12 + linkHot);
    expect(r.get("kitchen")!.route.map((s) => s.node.id)).toEqual(["battery", "cu", "kitchen"]);
  });
  it("covers only what the source backs up", () => {
    const r = run([battery({ backup: ["garage"] })]);
    expect(r.has("bench")).toBe(true);
    expect(r.has("kitchen")).toBe(false);
    expect(run([battery({ backup: undefined })]).size).toBe(0);
  });
  it("follows the wiring up and back down from a source on a sub-board", () => {
    const k = run([battery({ connects_to: "garage" })]).get("kitchen")!;
    expect(k.route.map((s) => s.node.id)).toEqual(["battery", "garage", "cu", "kitchen"]);
    expect(k.route.map((s) => s.link)).toEqual([undefined, "battery", "garage", "kitchen"]);
    expect(k.zs).toBeCloseTo(0.05 + 0.12 + 0.12 + linkHot);
  });
  it("keeps the highest Zs when several sources feed a node", () => {
    const near = battery({ id: "near" });
    const far = battery({ id: "far", r1_r2: 0.5 });
    for (const order of [[near, far], [far, near]]) {
      const r = run(order);
      expect(r.get("lights")!.source.id).toBe("far");
      expect(r.get("near")!.source.id).toBe("near");
    }
  });
});
