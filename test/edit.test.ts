import { describe, expect, it } from "vitest";
import {
  CABLE_SIZES, KIND_NAMES, behind, cableSize, formFrom, newValues, places, sensorsFor, tree, usualKind, withCableSize,
  type EditItem, type Editable,
} from "../src/edit";

const item = (id: string, kind: string, parent: string | null): EditItem => ({
  id, kind, name: id.toUpperCase(), parent, fields: {}, values: {}, calculated: [], notes: [], discrepancies: [], up: false, down: false,
});
const connects = ["board", "circuit", "spur"];
const data: Editable = {
  entry: "e", title: "Home", version: "1", steps_needed: { value: 20, default: 20, limits: [5, 50] }, config: null, overview: null,
  kinds: Object.fromEntries(
    Object.keys(KIND_NAMES).map((k) => [k, { connects: connects.includes(k), becomes: [k], fields: {} }]),
  ),
  items: [
    item("cu", "board", null), item("grid", "grid", "cu"), item("a", "circuit", "cu"),
    item("s", "spur", "a"), item("p", "plug", "s"), item("b", "circuit", "cu"),
  ],
};

describe("formFrom", () => {
  const fields = { "": ["name"], cable: ["live", "length"], sensors: ["power", "invert"] };

  it("sends only the fields that apply, without empty ones", () => {
    const values = {
      name: "A", lighting: true,
      cable: { live: "2.5", length: NaN, ring: true },
      sensors: { power: ["sensor.a", ""], invert: false },
    };
    expect(formFrom(values, fields)).toEqual({
      name: "A", cable: { live: "2.5" }, sensors: { power: ["sensor.a"], invert: false },
    });
  });

  it("keeps an emptied section, so that it is cleared and not left as it was", () => {
    expect(formFrom({ name: "A", sensors: { power: [] } }, fields)).toEqual({
      name: "A", cable: {}, sensors: {},
    });
  });
});

describe("cable sizes", () => {
  it("offers the usual pairs, smallest first, and anything else separately", () => {
    expect(CABLE_SIZES.map(([value]) => value)).toEqual(["", "1/1", "1.5/1", "2.5/1.5", "4/1.5", "6/2.5", "10/4", "16/6", "other"]);
  });

  it("recognises what is entered", () => {
    expect(cableSize({ shape: "ring", length: 60 })).toBe("");
    expect(cableSize({ live: "2.5", cpc: "1.5" })).toBe("2.5/1.5");
    // Never filled in, because the earth of older cable can differ
    for (const cable of [{ live: "2.5" }, { live: "2.5", cpc: "1" }, { live: "25", cpc: "16" }, { cpc: "4" }, { live: "10", cpc: "4", neutral: "6" }]) {
      expect(cableSize(cable)).toBe("other");
    }
  });

  it("sets both sizes, and keeps the rest", () => {
    const fields = { "": [], cable: ["shape", "live", "cpc", "length", "neutral"] };
    const sent = (cable: Record<string, unknown>) => formFrom({ cable }, fields)["cable"];
    const cable = { shape: "ring", live: "25", cpc: "16", neutral: "16", length: 60 };
    const chosen = withCableSize(cable, "1.5/1");
    expect(sent(chosen)).toEqual({ shape: "ring", live: "1.5", cpc: "1", length: 60 });
    const other = withCableSize(chosen, "other");
    expect(cableSize(other)).toBe("other");
    expect(sent(other)).toEqual(sent(chosen));
    expect(cableSize(withCableSize(other, "2.5/1.5"))).toBe("2.5/1.5");
    expect(sent(withCableSize(other, ""))).toEqual({ shape: "ring", length: 60 });
  });
});

describe("choices", () => {
  it("never offers a place behind the item itself", () => {
    const ids = (moving?: string) => places(data, moving).map(([id]) => id);
    expect(ids()).toEqual(["cu", "a", "s", "b"]);
    expect(ids("a")).toEqual(["cu", "b"]);
    expect(places(data)[2]![1]).toBe("\u2003\u2003S");
  });

  it("names everything behind an item", () => {
    expect(behind(data, "a")).toEqual(["S", "P"]);
    expect(behind(data, "b")).toEqual([]);
  });

  it("starts with the likeliest kind", () => {
    expect(usualKind(data.items[0])).toBe("circuit");
    expect(usualKind(data.items[2])).toBe("spur");
    expect(newValues("circuit", "cu")).toMatchObject({ kind: "circuit", connected_to: "cu" });
  });

  it("offers sensors of the right type, by name", () => {
    const state = (device_class: string, friendly_name: string) => ({ state: "1", attributes: { device_class, friendly_name } });
    const states = {
      "sensor.b": state("power", "Zebra"), "sensor.a": state("power", "Apple"),
      "sensor.v": state("voltage", "Volts"), "switch.grid": state("outlet", "Grid"),
    };
    expect(sensorsFor("power", states).map(([id]) => id)).toEqual(["sensor.a", "sensor.b"]);
    expect(sensorsFor("grid_status", states)).toHaveLength(4);
  });
});

describe("tree", () => {
  it("lists every item, indented by how far it is along", () => {
    expect(tree(data).map(([id, name]) => [id, name.lastIndexOf("\u2003") + 1])).toEqual([
      ["cu", 0], ["grid", 1], ["a", 1], ["s", 2], ["p", 3], ["b", 1],
    ]);
  });
});
