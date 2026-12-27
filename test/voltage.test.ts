import { describe, expect, it } from "vitest";
import { readLive, type States } from "../src/live";
import { buildTree, cableLoop } from "../src/model";
import type { CardConfig } from "../src/types";
import { readVoltages } from "../src/voltage";

// 25 m of 2.5 mm², line and neutral, at operating temperature
const R = (2 * 7.41 * 25 * 1.2) / 1000;
const cable = { live: 2.5, cpc: 1.5, length: 25 };
const config: CardConfig = {
  type: "x",
  supply: { ze: 0.35, power: "sensor.grid" },
  grid_status: "binary_sensor.grid",
  sources: [
    { id: "solar", power: "sensor.solar", cable },
    { id: "battery", power: "sensor.battery", cable, backup: ["a"] },
  ],
  nodes: [
    { id: "cu", voltage: "sensor.cu_v" },
    { id: "a", parent: "cu", power: "sensor.a", cable },
    { id: "b", parent: "a", power: "sensor.b", voltage: "sensor.b_v", cable },
    { id: "lights", parent: "cu", power: "sensor.lights", cable, lighting: true },
    { id: "entered", parent: "cu", power: "sensor.a", r1_r2: 0.2 },
    { id: "board", parent: "cu", cable },
    { id: "c", parent: "board", power: "sensor.c", cable },
    { id: "d", parent: "board", power: "sensor.d", cable },
  ],
};
const base = {
  "binary_sensor.grid": "on",
  "sensor.cu_v": 240, "sensor.b_v": 230,
  "sensor.grid": 2000, "sensor.solar": 2400, "sensor.battery": -1200,
  "sensor.a": 2400, "sensor.b": 1200, "sensor.lights": 480,
  "sensor.c": 480, "sensor.d": 720,
};
const run = (values: Record<string, string | number> = {}, c = config) => {
  const states: States = Object.fromEntries(
    Object.entries({ ...base, ...values }).map(([id, v]) => [
      id,
      { state: String(v), attributes: { unit_of_measurement: id.endsWith("_v") ? "V" : "W" } },
    ]),
  );
  const root = buildTree(c);
  const { nodes, assumed } = readVoltages(root, c, readLive(root, c, states, 0));
  return { at: (id: string) => nodes.get(id)!, assumed: assumed.map((n) => n.id) };
};

describe("cableLoop", () => {
  it("uses line and neutral, not the protective conductor", () => {
    expect(cableLoop(cable)).toBeCloseTo(0.3705);
    expect(cableLoop({ ...cable, neutral: 1.5 })).toBeCloseTo((7.41 + 12.1) * 0.025);
    expect(cableLoop({ ...cable, ring: true })).toBeCloseTo(0.3705 / 4);
    expect(() => cableLoop({ ...cable, neutral: 3 }, "x.cable")).toThrow("x.cable.neutral");
  });
});

describe("readVoltages", () => {
  it("estimates from the point upstream and the current in the cable", () => {
    const a = run().at("a");
    expect(a.linkDrop).toBeCloseTo(10 * R);
    expect(a.volts).toBeCloseTo(240 - 10 * R);
    expect(a.dropShare).toBeCloseTo((10 * R) / 230);
    expect(a.isMeasured).toBe(false);
  });
  it("prefers a reading and keeps the estimate for comparison", () => {
    const { at } = run();
    expect(at("b")).toMatchObject({ volts: 230, isMeasured: true, drop: 10 });
    expect(at("b").estimate).toBeCloseTo(at("a").volts! - (1200 / 230) * R);
    expect(at("a").volts! - at("b").linkDrop!).toBeCloseTo(230);
  });
  it("uses a corrected reading for the drop, and rejects a bad correction", () => {
    const fix = (id: string, voltage_offset: unknown) => ({
      ...config,
      nodes: config.nodes.map((n) => (n.id === id ? { ...n, voltage_offset } : n)) as CardConfig["nodes"],
    });
    expect(run({ "sensor.b_v": 227 }, fix("b", 3)).at("b")).toMatchObject({ volts: 230, drop: 10 });
    expect(() => buildTree(fix("b", "3"))).toThrow("b.voltage_offset must be a number");
    expect(() => buildTree(fix("a", 3))).toThrow("a.voltage_offset needs a voltage sensor");
  });
  it("holds lighting to 3% and other circuits to 5%", () => {
    const { at } = run({ "sensor.lights": 2400 });
    expect(at("lights").ratio! / at("a").ratio!).toBeCloseTo(5 / 3);
    expect(run({ "sensor.b_v": 227 }).at("b").status).toBe("over");
    expect(run({ "sensor.b_v": 230 }).at("b").status).toBe("warn");
  });
  it("shows a rise towards a source that supplies, and a drop when it charges", () => {
    const { at } = run();
    expect(at("solar").volts).toBeCloseTo(240 + 10 * R);
    expect(at("solar").drop).toBeLessThan(0);
    expect(at("solar").ratio).toBeUndefined();
    expect(at("battery").volts).toBeCloseTo(240 - 5 * R);
  });
  it("does not count a rise against the limit", () => {
    expect(run({ "sensor.b_v": 245 }).at("b")).toMatchObject({ ratio: 0, status: "ok", drop: -5 });
  });
  it("adds up circuits for a board, but not when one of them is unknown", () => {
    expect(run().at("board").linkDrop).toBeCloseTo(5 * R);
    const { at } = run({ "sensor.d": "unavailable" });
    expect(at("board").volts).toBeUndefined();
    expect(at("c").volts).toBeUndefined();
    expect(at("a").volts).toBeDefined();
  });
  it("is unknown where only R1+R2 was entered", () => {
    expect(run().at("entered").volts).toBeUndefined();
  });
  it("does not estimate over a failed or dead sensor", () => {
    for (const state of ["unavailable", 0]) {
      const { at } = run({ "sensor.b_v": state });
      expect(at("b").volts).toBeUndefined();
      expect(at("a").volts).toBeUndefined();
      expect(at("a").linkDrop).toBeUndefined();
      expect(at("lights").volts).toBeDefined();
    }
  });
  it("assumes nominal without a reading at the origin, and says so", () => {
    const c = { ...config, nodes: config.nodes.map((n) => (n.id === "cu" ? { id: "cu" } : n)) };
    const { at, assumed } = run({ "sensor.b_v": 241 }, c);
    expect(assumed).toEqual(["cu"]);
    expect(at("a").volts).toBeCloseTo(230 - (2400 / 230) * R);
    expect(at("a").anchored).toBe(false);
    // A real reading is not compared with the assumed voltage.
    expect(at("b").volts).toBe(241);
    expect(at("b").drop).toBeGreaterThan(0);
    expect(run().assumed).toEqual([]);
  });
  it("counts the cable of a circuit connected straight to the supply", () => {
    const c: CardConfig = {
      type: "x", supply: { ze: 0.35 },
      nodes: [{ id: "a", power: "sensor.a", voltage: "sensor.cu_v", cable }],
    };
    expect(run({}, c).at("a").drop).toBeCloseTo(10 * R);
    expect(run({}, c).at("a").volts).toBe(240);
  });
  it("works the supply voltage back through the supply cable", () => {
    const c = { ...config, nodes: config.nodes.map((n) => (n.id === "cu" ? { ...n, cable } : n)) };
    const root = buildTree(c);
    const states: States = Object.fromEntries(
      Object.entries(base).map(([id, v]) => [
        id,
        { state: String(v), attributes: { unit_of_measurement: id.endsWith("_v") ? "V" : "W" } },
      ]),
    );
    const { supply, nodes } = readVoltages(root, c, readLive(root, c, states, 0));
    expect(supply).toBeCloseTo(240 + (2000 / 240) * R);
    expect(nodes.get("cu")!.drop).toBeCloseTo((2000 / 240) * R);
    expect(nodes.get("a")!.drop).toBeCloseTo((2000 / 240 + 10) * R);
  });
  it("shows only what the backup feeds when the grid is off", () => {
    const { at } = run({ "binary_sensor.grid": "off" });
    expect(at("a").volts).toBeDefined();
    expect(at("lights").volts).toBeUndefined();
  });
});
