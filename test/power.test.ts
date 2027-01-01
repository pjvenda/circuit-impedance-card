import { describe, expect, it } from "vitest";
import { noPowerEntities, noPowerText } from "../src/power";

const NOW = Date.parse("2027-01-01T12:00:00Z");
const node = { id: "a", no_power: "binary_sensor.a" };
const states = (state: string, attributes = {}) => ({ "binary_sensor.a": { state, attributes } });

describe("noPowerText", () => {
  it("says what was noticed, and for how long", () => {
    const on = states("on", { reason: "2 devices became unavailable at the same time", since: "2027-01-01T11:48:00Z" });
    expect(noPowerText(node, on, NOW)).toBe("No power for 12 min (2 devices became unavailable at the same time)");
    expect(noPowerText(node, states("on"), NOW)).toBe("No power");
  });
  it("is silent unless the entity is on", () => {
    for (const state of ["off", "unknown", "unavailable"]) expect(noPowerText(node, states(state), NOW)).toBeUndefined();
    expect(noPowerText(node, {}, NOW)).toBeUndefined();
    expect(noPowerText({ id: "a" }, states("on"), NOW)).toBeUndefined();
    expect(noPowerText(undefined, states("on"), NOW)).toBeUndefined();
  });
  it("lists the entities to follow", () => {
    expect(noPowerEntities({ type: "", supply: {}, nodes: [node, { id: "b" }] })).toEqual(["binary_sensor.a"]);
  });
});
