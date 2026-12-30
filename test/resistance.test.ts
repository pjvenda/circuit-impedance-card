import { describe, expect, it } from "vitest";
import { configuredEntities, type States } from "../src/live";
import { resistanceEntities, resistanceText } from "../src/resistance";
import type { CardConfig } from "../src/types";

const NOW = Date.parse("2026-05-10T12:00:00Z");
const INFO = { entity: "sensor.r", status: "sensor.s", from: "Consumer unit", to: "Garage" };
const states = (status: string, value = "0.3342", more = {}): States => ({
  "sensor.r": { state: value, attributes: {} },
  "sensor.s": {
    state: status,
    attributes: {
      collected_steps: 212, used_steps: 50, steps_needed: 20,
      last_step: "2026-05-10T10:00:00+00:00", standard_error: 0.0041, ...more,
    },
  },
});
const show = (...args: Parameters<typeof states>) => resistanceText(INFO, states(...args), NOW);

describe("estimated resistance", () => {
  it("shows the value, both ends and how it was found", () => {
    expect(show("ok")).toEqual({
      ends: "Consumer unit to Garage",
      value: "0.334 Ω ± 0.004",
      entity: "sensor.r",
      rows: [["Status", "OK"], ["Load steps", "50 used, 212 collected"], ["Last step", "2 h ago"]],
    });
    expect(resistanceText({ ...INFO, from: undefined, to: undefined }, states("ok"), NOW).ends).toContain("Supply");
  });

  it("never claims to be exact", () => {
    expect(show("ok", "0.3342", { standard_error: 0.0001 }).value).toBe("0.334 Ω ± 0.001");
  });

  it("points out a result from fewer steps than usual", () => {
    const rows = (count: number) => show("ok", "0.3342", { collected_steps: count, used_steps: count, steps_needed: 5 }).rows;
    expect(rows(6)[1]).toEqual(["Load steps", "6 used, 6 collected. Trial only: 20 are normally needed"]);
    expect(rows(20)[1]).toEqual(["Load steps", "20 used, 20 collected"]);
  });

  it("shows progress before there is a value", () => {
    const text = show("collecting", "unknown", { collected_steps: 12, last_step: null });
    expect(text.value).toBeUndefined();
    expect(text.rows).toEqual([["Status", "Collecting: 12 of 20 load steps"]]);
  });

  it.each(["wrong_direction", "too_coarse", "sensor_unavailable", "unavailable", "something_new"])(
    "never shows a value while the status is %s",
    (status) => expect(show(status).value).toBeUndefined(),
  );

  it("keeps the value, with a warning, where it still means something", () => {
    expect(show("inconsistent")).toMatchObject({ value: "0.334 Ω ± 0.004" });
    expect(show("inconsistent").rows[0]![1]).toContain("do not rely on this");
    expect(show("grid_disconnected").value).toBeDefined();
    expect(show("ok", "unknown").value).toBeUndefined();
    expect(show("ok", "").value).toBeUndefined();
  });

  it("says why there is none", () => {
    expect(resistanceText({ reason: "it has no voltage sensor" }, {}, NOW).rows[0]![1]).toBe(
      "Not estimated, because it has no voltage sensor",
    );
    expect(resistanceText({ ...INFO, disabled: true }, states("ok"), NOW)).toMatchObject({
      rows: [["Status", "Turned off in Home Assistant"]],
    });
    expect(resistanceText(INFO, {}, NOW).rows).toEqual([["Status", "No result at the moment"]]);
  });

  it("follows the entities without counting them as live sensors", () => {
    const config = {
      type: "x", supply: { resistance: { entity: "sensor.a", status: "sensor.b" } },
      nodes: [{ id: "n", resistance: INFO }], sources: [{ id: "s", resistance: { reason: "x" } }],
    } as CardConfig;
    expect(resistanceEntities(config)).toEqual(["sensor.a", "sensor.b", "sensor.r", "sensor.s"]);
    expect(configuredEntities(config)).toEqual([]);
  });
});
