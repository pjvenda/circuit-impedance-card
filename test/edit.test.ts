import { describe, expect, it } from "vitest";
import {
  KIND_NAMES, behind, formFrom, newValues, places, sensorsFor, tree, usualKind,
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
