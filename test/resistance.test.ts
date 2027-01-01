import { describe, expect, it } from "vitest";
import { configuredEntities, type States } from "../src/live";
import { baselineText, changeText, learningText, resistanceEntities, resistanceText, riseText, type Drift } from "../src/resistance";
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

  it("shows the least it can be, without a range", () => {
    const more = { used_steps: 140, agreeing_steps: 34, steps_needed: 50 };
    const at = (status: string, collected = 212) =>
      resistanceText({ ...INFO, at_least: true }, states(status, "0.2214", { ...more, collected_steps: collected }), NOW);
    expect(at("ok").value).toBe("≥ 0.221 Ω");
    expect(at("ok").rows).toContainEqual(["Load steps", "34 agree, of 140 compared, 212 collected"]);
    expect(at("ok").rows.slice(-1)[0]![1]).toContain("can be far too low");
    expect(at("ok", 40).rows[1]![1]).toContain("Trial only: 50 are");
    expect(at("scattered").value).toBeUndefined();
    expect(at("scattered").rows[0]![1]).toContain("too few");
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

describe("baseline", () => {
  const learning = { state: "learning", day: 5, days: 28, steps: 34, steps_needed: 50 };
  const set: Drift = {
    baseline: 0.333, baseline_error: 0.002, baseline_set: "2026-04-10T12:00:00+00:00", baseline_steps: 212,
    baseline_days: 28, baseline_other_settings: false, margin: 3, learning: null,
  };
  const rows = (drift: Drift, change = "unknown") =>
    resistanceText({ ...INFO, change: "sensor.c" }, { ...states("ok"), "sensor.c": { state: change, attributes: { ...drift } } }, NOW).rows.slice(3);

  it("shows how far learning is", () => {
    const drift = { baseline: null, margin: null, learning };
    expect(rows(drift)).toEqual([["Baseline", "Learning: day 5 of 28, 34 of 50 load steps"]]);
    expect(learningText({ ...drift, learning: { ...learning, steps: 80 } })).toBe("Learning: day 5 of 28, 80 load steps");
    const ready = { ...learning, state: "ready", resistance: 0.333, error: 0.002, first: "2026-04-01T12:00:00Z", last: "2026-04-29T12:00:00Z" };
    expect(rows({ ...drift, learning: ready })[0]![1]).toBe(
      "Ready to set: 0.333 Ω ± 0.002, from 34 load steps between 1 Apr 2026 and 29 Apr 2026. Set it on the integration's page",
    );
    for (const state of ["unsteady", "not_ok"]) expect(learningText({ ...drift, learning: { ...learning, state } })).toMatch(/^Not ready/);
  });

  it("compares with the baseline, and says when nothing clear changed", () => {
    expect(rows(set, "2.1")).toEqual([
      ["Baseline", "0.333 Ω ± 0.002, set 10 Apr 2026 from 212 load steps"],
      ["Change", "+2.1%, no clear change"],
    ]);
    expect(changeText(set, 24)).toBe("+24.0%, higher than the baseline");
    expect(changeText(set, -24)).toBe("-24.0%, lower than the baseline");
    expect(rows({ ...set, learning }, "2.1")[2]).toEqual(["Next baseline", "Learning: day 5 of 28, 34 of 50 load steps"]);
  });

  it("never shows an unknown change as 0%", () => {
    for (const state of ["unknown", "unavailable", ""]) expect(rows({ ...set, margin: null }, state)[1]![1]).toMatch(/^Not known/);
  });

  it("points out a short learning period and other settings", () => {
    expect(baselineText({ ...set, baseline_days: 2 })).toContain("From 2 days, for testing. 28 are normal");
    expect(baselineText({ ...set, baseline_other_settings: true })).toContain("can shift the result");
  });

  it("does without it while an older integration runs", () => {
    expect(rows({} as Drift)).toEqual([]);
    expect(show("ok").rows).toHaveLength(3);
  });
});

describe("warning", () => {
  const info = { ...INFO, change: "sensor.c" };
  const drift = (more = {}) => ({
    baseline: 0.27, baseline_days: 28, margin: 3, learning: null, high: true, high_since: "2026-05-07T12:00:00Z", ...more,
  });
  const with_ = (attributes: object, change = "24") => ({ ...states("ok"), "sensor.c": { state: change, attributes: { ...attributes } } });

  it("says what rose, for how long, and what could explain it", () => {
    const text = riseText(info, with_(drift()), NOW)!;
    expect(text).toContain(
      "The line-neutral resistance from Consumer unit to Garage has been higher than its baseline for 3 days: 0.334 Ω, 24% above 0.270 Ω.",
    );
    expect(text).toContain("Possible reasons include");
    expect(text).toContain("says nothing about the earth");
    expect(riseText({ ...info, from: undefined, to: undefined }, with_(drift()), NOW)).toContain("of the supply, up to the voltage sensor,");
    expect(changeText(drift() as unknown as Drift, 24, NOW)).toBe("+24.0%, higher for 3 days");
  });

  it("is silent when there is none, or it is not known", () => {
    for (const high of [false, null, undefined]) expect(riseText(info, with_(drift({ high })), NOW)).toBeUndefined();
    expect(riseText(info, { ...with_(drift()), "sensor.r": { state: "unknown", attributes: {} } }, NOW)).toBeUndefined();
    expect(riseText(INFO, with_(drift()), NOW)).toBeUndefined();
    expect(riseText(undefined, {}, NOW)).toBeUndefined();
  });
});
