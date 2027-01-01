import { describe, expect, it } from "vitest";
import {
  configuredEntities,
  feedingLinks,
  readLive,
  unprobedLinks,
  type States,
} from "../src/live";
import { buildTree } from "../src/model";
import type { CardConfig } from "../src/types";

const B = (rating: number) => ({ type: "B" as const, rating });
const config: CardConfig = {
  type: "custom:circuit-impedance-card",
  supply: { ze: 0.35, power: "sensor.grid" },
  grid_status: "binary_sensor.grid",
  sources: [
    { id: "solar", type: "solar", connects_to: "cu", power: "sensor.solar" },
    { id: "battery", type: "battery", connects_to: "cu", power: "sensor.battery", backup: "all" },
  ],
  nodes: [
    { id: "cu", voltage: "sensor.cu_v" },
    { id: "kitchen", parent: "cu", power: "sensor.kitchen", protection: B(20) },
    { id: "garage", parent: "cu", protection: B(32) },
    { id: "g1", parent: "garage", power: "sensor.g1" },
    { id: "g2", parent: "garage", power: "sensor.g2" },
  ],
};
const make = (values: Record<string, string | number>, units: Record<string, string> = {}): States =>
  Object.fromEntries(
    Object.entries(values).map(([id, v]) => [
      id,
      {
        state: String(v),
        attributes: { unit_of_measurement: units[id] ?? "W" },
        last_updated: "2026-01-01T00:00:00Z",
      },
    ]),
  );
const base = {
  "sensor.grid": 500,
  "sensor.solar": 1000,
  "sensor.battery": 500,
  "sensor.kitchen": 1000,
  "sensor.g1": 600,
  "sensor.g2": 400,
  "binary_sensor.grid": "on",
};
const T0 = Date.parse("2026-01-01T00:00:00Z");
const run = (values: Record<string, string | number> = {}, c = config, units = {}) => {
  const root = buildTree(c);
  const live = readLive(root, c, make({ ...base, ...values }, units), T0 + 10_000);
  return {
    live,
    at: (id: string) => live.nodes.get(id)!,
    links: (id: string) => [...feedingLinks(root, id, live)].sort(),
  };
};

describe("readLive", () => {
  it("counts every source in the house load, not only the grid", () => {
    const { at } = run();
    expect(at("cu").flow).toBe(500);
    expect(at("cu").load).toBe(2000);
    expect(at("cu").remainder).toBe(0);
  });
  it("handles export and charging", () => {
    const { at } = run({ "sensor.solar": 5000, "sensor.battery": -1000, "sensor.grid": -2000 });
    expect(at("cu").load).toBe(2000);
    expect(at("cu").flow).toBe(-2000);
    expect(at("battery").flow).toBe(-1000);
  });
  it("adds up circuits without their own sensor", () => {
    const { at } = run();
    expect(at("garage")).toMatchObject({ flow: 1000, measured: false, partial: false });
  });
  it("adds up plugs and appliances on a circuit, unless it feeds only one", () => {
    const circuit = (flags: object, values = {}) => {
      const nodes = config.nodes.map((n) => (n.id === "garage" ? { ...n, own_load: true, ...flags } : n));
      return run({ "sensor.g1": 2000, "sensor.g2": 1990, ...values }, { ...config, nodes }).at("garage");
    };
    // Something without a meter may use power too
    expect(circuit({})).toMatchObject({ flow: 3990, partial: true });
    // Two meters on the same appliance
    expect(circuit({ single_load: true })).toMatchObject({ flow: 2000, partial: false });
    expect(circuit({ single_load: true }, { "sensor.g2": "unavailable" })).toMatchObject({ flow: 2000, partial: false });
    const metered = circuit({ single_load: true, power: "sensor.kitchen" }, { "sensor.kitchen": 2005 });
    expect(metered).toMatchObject({ load: 2005, measured: true, settling: false });
    const none = circuit({ single_load: true }, { "sensor.g1": "unavailable", "sensor.g2": "unavailable" });
    expect(none.flow).toBeUndefined();
  });
  it("marks a total as a minimum when a reading is missing", () => {
    const { at } = run({ "sensor.g2": "unavailable" });
    expect(at("g2").flow).toBeUndefined();
    expect(at("garage")).toMatchObject({ flow: 600, partial: true });
  });
  it("never turns a missing or empty reading into zero", () => {
    for (const state of ["unknown", "unavailable", "", " "]) {
      expect(run({ "sensor.kitchen": state }).at("kitchen").flow).toBeUndefined();
    }
  });
  it("estimates the grid when it has no sensor", () => {
    const { at } = run({}, { ...config, supply: { ze: 0.35 } });
    expect(at("")).toMatchObject({ flow: 500, measured: false });
  });
  it("converts units and uses the measured voltage", () => {
    const { at } = run(
      { "sensor.kitchen": 2.4, "sensor.cu_v": 240 },
      config,
      { "sensor.kitchen": "kW", "sensor.cu_v": "V" },
    );
    expect(at("kitchen").flow).toBe(2400);
    expect(at("kitchen").amps).toBeCloseTo(10);
    expect(at("kitchen").ratio).toBeCloseTo(0.5);
  });
  it("compares current with the breaker rating", () => {
    expect(run({ "sensor.kitchen": 2300 }).at("kitchen").status).toBe("ok");
    expect(run({ "sensor.kitchen": 4000 }).at("kitchen").status).toBe("warn");
    expect(run({ "sensor.kitchen": 5000 }).at("kitchen").status).toBe("over");
  });
  it("estimates the heat lost in a cable from line and neutral resistance", () => {
    const cable = { live: 2.5, cpc: 1.5, length: 25 };
    const c = {
      ...config,
      nodes: config.nodes.map((n) => (n.id === "kitchen" ? { ...n, cable } : n)),
    };
    const { at } = run({ "sensor.kitchen": 2300 }, c);
    expect(at("kitchen").loss).toBeCloseTo(10 ** 2 * ((2 * 7.41 * 25 * 1.2) / 1000));
    expect(at("cu").loss).toBeUndefined();
    expect(run({ "sensor.kitchen": "unavailable" }, c).at("kitchen").loss).toBeUndefined();
  });
  it("sums several sensors and can invert them", () => {
    const c = {
      ...config,
      nodes: config.nodes.map((n) =>
        n.id === "kitchen" ? { ...n, power: ["sensor.g1", "sensor.g2"], invert: true } : n,
      ),
    };
    expect(run({}, c).at("kitchen").flow).toBe(-1000);
  });
  it("says readings are settling when they disagree, and never shows a negative load", () => {
    const { at } = run({ "sensor.grid": -3000 });
    expect(at("cu").settling).toBe(true);
    expect(at("cu").load).toBe(0);
    expect(run().at("cu").settling).toBe(false);
  });
  it("marks old readings only when a limit is set", () => {
    expect(run().at("kitchen").stale).toBe(false);
    expect(run({}, { ...config, stale_after: 5 }).at("kitchen").stale).toBe(true);
    expect(run({}, { ...config, stale_after: 60 }).at("kitchen").stale).toBe(false);
  });
});

describe("voltage sensors", () => {
  const c: CardConfig = {
    ...config,
    nodes: config.nodes.map((n) =>
      n.id === "garage" || n.id === "g2" ? { ...n, voltage: `sensor.${n.id}_v` } : n,
    ),
  };
  const volts = (garage: string | number, g2: string | number) =>
    run({ "sensor.cu_v": 240, "sensor.garage_v": garage, "sensor.g2_v": g2 }, c, {
      "sensor.cu_v": "V", "sensor.garage_v": "V", "sensor.g2_v": "V",
    }).at;
  it("reports a missing reading at its own node only", () => {
    const at = volts("unavailable", 239);
    expect(at("garage").voltage).toBe("missing");
    expect(at("g1").voltage).toBeUndefined();
    expect(at("g2").voltage).toBe("ok");
    expect(at("cu").voltage).toBe("ok");
  });
  it("treats no voltage as dead for everything below, unless a sensor there disagrees", () => {
    expect(volts(0, "unavailable")("g1").voltage).toBe("dead");
    expect(volts(0, "unavailable")("g2").voltage).toBe("dead");
    expect(volts(0, 239)("g2").voltage).toBe("ok");
    expect(volts(0, 239)("kitchen").voltage).toBeUndefined();
  });
  it("corrects a probe's offset before the voltage is used", () => {
    const fixed: CardConfig = {
      ...config,
      nodes: config.nodes.map((n) => (n.id === "cu" ? { ...n, voltage_offset: -10 } : n)),
    };
    const at = (v: number | string) =>
      run({ "sensor.cu_v": v, "sensor.kitchen": 2300 }, fixed, { "sensor.cu_v": "V" }).at;
    expect(at(240)("cu")).toMatchObject({ volts: 230, correction: -10, voltage: "ok" });
    expect(at(240)("kitchen").amps).toBeCloseTo(10);
    expect(at(240)("kitchen").correction).toBeUndefined();
    // A failed or dead sensor is not corrected into a reading, and vice versa.
    expect(at(0)("cu")).toMatchObject({ volts: 0, voltage: "dead" });
    expect(at(0)("cu").correction).toBeUndefined();
    expect(at("unavailable")("cu").volts).toBeUndefined();
  });
  it("does not divide by a dead voltage", () => {
    expect(volts(0, 0)("g1").amps).toBeCloseTo(600 / 240);
  });
});

describe("unprobedLinks", () => {
  // cu - a - b - c in a row, and d beside a
  const links = (volts: Record<string, string | number>, extra: CardConfig["nodes"] = []) => {
    const v = (id: string) => (id in volts ? { voltage: `sensor.${id}` } : {});
    const c: CardConfig = {
      type: "x",
      supply: { ze: 0.35 },
      nodes: [
        { id: "cu", ...v("cu") },
        { id: "a", parent: "cu", ...v("a") },
        { id: "b", parent: "a", ...v("b") },
        { id: "c", parent: "b", ...v("c") },
        { id: "d", parent: "cu" },
        ...extra,
      ],
    };
    const states = Object.fromEntries(Object.entries(volts).map(([k, x]) => [`sensor.${k}`, x]));
    const units = Object.fromEntries(Object.keys(states).map((k) => [k, "V"]));
    const root = buildTree(c);
    return [...unprobedLinks(root, readLive(root, c, make(states, units), T0))].sort();
  };
  it("goes back to where another circuit branches off", () => {
    expect(links({ c: "unavailable" })).toEqual(["a", "b", "c"]);
    expect(links({ c: "unavailable" }, [{ id: "e", parent: "b" }])).toEqual(["c"]);
  });
  it("ends at a working voltage sensor", () => {
    expect(links({ a: 240, c: "unavailable" })).toEqual(["b", "c"]);
  });
  it("keeps links below a failed sensor when a later one works", () => {
    expect(links({ b: "unavailable", c: 239 })).toEqual(["a", "b"]);
  });
  it("is empty when every sensor works or there are none", () => {
    expect(links({ cu: 240, c: 239 })).toEqual([]);
    expect(links({})).toEqual([]);
  });
});

describe("grid disconnected", () => {
  const off = { "binary_sensor.grid": "off", "sensor.grid": 0, "sensor.battery": 1000 };
  const backup = (b?: "all" | string[]) => ({
    ...config,
    sources: config.sources!.map((s) => (s.id === "battery" ? { ...s, backup: b } : s)),
  });
  it("is not assumed from zero grid power", () => {
    expect(run({ "sensor.grid": 0 }).live.gridOff).toBe(false);
  });
  it("feeds everything, chosen nodes with those below, or nothing", () => {
    expect(run(off).at("kitchen").supplied).toBe(true);
    const some = run(off, backup(["garage"]));
    expect(some.at("g1").supplied).toBe(true);
    expect(some.at("kitchen").supplied).toBe(false);
    expect(run(off, backup()).at("g1").supplied).toBe(false);
  });
  it("leaves the grid out of the route", () => {
    expect(run(off).links("kitchen")).toEqual(["battery", "kitchen", "solar"]);
  });
});

describe("feedingLinks", () => {
  it("leads back to every source now supplying", () => {
    expect(run().links("kitchen")).toEqual(["battery", "cu", "kitchen", "solar"]);
  });
  it("leaves out an exporting grid and a charging battery", () => {
    const { links } = run({ "sensor.solar": 5000, "sensor.battery": -1000, "sensor.grid": -2000 });
    expect(links("kitchen")).toEqual(["kitchen", "solar"]);
    expect(links("battery")).toEqual(["battery", "solar"]);
    expect(links("")).toEqual(["cu", "solar"]);
  });
  it("includes a circuit that feeds back from a source below it", () => {
    const c: CardConfig = {
      ...config,
      sources: [{ id: "shed", connects_to: "garage", power: "sensor.solar" }],
    };
    const { at, links } = run({ "sensor.solar": 3000, "sensor.grid": -1000 }, c);
    expect(at("garage")).toMatchObject({ flow: -2000, load: 1000 });
    expect(links("kitchen")).toEqual(["garage", "kitchen", "shed"]);
    expect(links("g1")).toEqual(["g1", "shed"]);
  });
});

describe("configuredEntities", () => {
  it("lists every entity, and none for a config without sensors", () => {
    expect(configuredEntities(config)).toContain("binary_sensor.grid");
    expect(configuredEntities(config)).toHaveLength(8);
    expect(
      configuredEntities({ type: "x", supply: { ze: 0.35, voltage: 230 }, nodes: [{ id: "cu" }] }),
    ).toEqual([]);
  });
});

describe("source config", () => {
  const withSource = (s: object) => () =>
    buildTree({ ...config, sources: [{ id: "solar", ...s }] } as CardConfig);
  it("rejects mistakes with a clear message", () => {
    expect(withSource({ id: "cu" })).toThrow("duplicate id: cu");
    expect(withSource({ connects_to: "attic" })).toThrow("unknown connects_to attic");
    expect(withSource({ type: "wind" })).toThrow("type must be one of");
    expect(withSource({ backup: ["attic"] })).toThrow("unknown node attic");
    expect(withSource({ power: 5 })).toThrow("must be an entity id");
  });
  it("gives a source its own cable, Zs and protection", () => {
    const cu = buildTree({
      ...config,
      sources: [{ id: "solar", cable: { live: 6, cpc: 2.5, length: 10 }, protection: B(32) }],
    }).children[0]!;
    expect(cu.sources[0]!.zsHot).toBeCloseTo(cu.zsHot + 0.1049 * 1.2, 3);
    expect(cu.sources[0]!.limit).toBeCloseTo(1.366, 2);
  });
});
