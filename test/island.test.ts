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
  return islandResults(buildTree(config), config);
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
  it("gives no status without a fault current, however low Zs is", () => {
    const r = run([battery()]);
    expect([...r.values()].every((x) => x.status === "none" && x.ratio === undefined)).toBe(true);
  });
  it("compares the current a breaker needs with what the source can give", () => {
    const r = run([battery({ fault_current: 45 })]);
    expect(r.get("kitchen")).toMatchObject({ available: 45, status: "over" });
    expect(r.get("kitchen")!.needed).toBeCloseTo(100);
    expect(r.get("lights")!.ratio).toBeCloseTo(30 / 45);
    expect(r.get("lights")!.status).toBe("ok");
    expect(r.get("rcd")!.status).toBe("ok");
  });
  it("is limited by the loop when the source is strong", () => {
    const k = run([battery({ fault_current: 10_000 })]).get("kitchen")!;
    expect(k.available).toBeCloseTo((230 * 0.95) / k.zs);
    expect(k.status).toBe("ok");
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
  it("keeps the worst result, and an unknown one over a pass", () => {
    const weak = battery({ id: "weak", fault_current: 20 });
    const strong = battery({ id: "strong", fault_current: 500 });
    const unknown = battery({ id: "unknown" });
    for (const order of [[weak, strong], [strong, weak]]) {
      expect(run(order).get("lights")!.source.id).toBe("weak");
    }
    for (const order of [[unknown, strong], [strong, unknown]]) {
      expect(run(order).get("lights")!.status).toBe("none");
    }
  });
});
