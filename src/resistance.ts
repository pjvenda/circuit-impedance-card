import type { States } from "./live";
import type { CardConfig, ResistanceInfo } from "./types";

/** What to show about an estimated line-neutral resistance. Never a Zs. */
export interface ResistanceText {
  /** The two ends of the wiring */
  ends?: string;
  /** Left out when there is no result to rely on */
  value?: string;
  /** Opens the history of the value */
  entity?: string;
  rows: [string, string][];
}

const all = (config: CardConfig): ResistanceInfo[] =>
  [config.supply, ...config.nodes, ...(config.sources ?? [])].flatMap(
    ({ resistance }) => resistance ?? [],
  );

/** Their entities. Not live sensors: they do not decide which view opens. */
export const resistanceEntities = (config: CardConfig): string[] =>
  all(config).flatMap(({ entity, status, change }) => [entity, status, change].filter((id) => id !== undefined));

const STATUS_TEXT: Record<string, string> = {
  sensor_unavailable: "A sensor does not report. Check the sensors chosen in the integration",
  grid_disconnected: "Paused while the grid is off",
  wrong_direction:
    "Not known, because the voltage rises with the load. Check the direction of the power or current sensor",
  too_coarse: "Not known, because the voltage changes are too small for the sensor to show",
  scattered: "Not known, because too few of the larger load steps agree. More steps may help",
  inconsistent: "Small and large loads disagree, so do not rely on this",
  ok: "OK",
};
/** The integration's defaults. Its users can choose fewer for a trial. */
const USUAL_STEPS = 20;
const USUAL_STEPS_AT_LEAST = 50;
const AT_LEAST_TEXT =
  "The least that the resistance can be. The circuit's meter cannot tell where a load is, and a load nearer the board " +
  "gives too little. It can be far too low, so a small value does not show that the wiring is good";
const HAS_VALUE = ["ok", "inconsistent", "grid_disconnected"];

/** In words, such as "3 h" */
export function duration(milliseconds: number): string {
  const minutes = Math.max(0, Math.round(milliseconds / 60_000));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} h` : `${Math.round(hours / 24)} days`;
}
const ago = (milliseconds: number) => `${duration(milliseconds)} ago`;

/** The integration's default. Its users can choose fewer while testing. */
const USUAL_DAYS = 28;

/** The baseline of an estimate, and what is being learned for the next one */
export interface Drift {
  baseline: number | null;
  baseline_error?: number;
  baseline_set?: string;
  baseline_steps?: number;
  /** The learning period it was set with */
  baseline_days?: number;
  /** The estimate had other timing settings then */
  baseline_other_settings?: boolean;
  /** Changes up to this are no more than noise, % */
  margin: number | null;
  /** It has risen and stays higher. Null if that is not known, and left out by 0.0.2. */
  high?: boolean | null;
  high_since?: string | null;
  learning: {
    state: string;
    day: number;
    days: number;
    steps: number;
    steps_needed: number;
    resistance?: number;
    error?: number;
    first?: string;
    last?: string;
  } | null;
}

const ohmsText = (value: number, error = 0) => `${value.toFixed(3)} Ω ± ${Math.max(error, 0.001).toFixed(3)}`;
const dateText = (time?: string) =>
  new Date(time ?? "").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** How far learning a baseline is */
export function learningText({ learning }: Drift): string | undefined {
  if (!learning) return undefined;
  const { state, day, days, steps, steps_needed: needed } = learning;
  switch (state) {
    case "ready":
      return `Ready to set: ${ohmsText(learning.resistance!, learning.error)}, from ${steps} load steps between ${dateText(learning.first)} and ${dateText(learning.last)}`;
    case "unsteady":
      return "Not ready, because the earlier and later load steps disagree. Something may have changed meanwhile";
    case "not_ok":
      return "Not ready, because the estimate has a problem. See its status";
    default:
      return `Learning: day ${day} of ${days}, ${steps}${steps < needed ? ` of ${needed}` : ""} load steps`;
  }
}

/** The baseline that is set, with anything that makes it less reliable */
export function baselineText(drift: Drift): string | undefined {
  if (drift.baseline === null) return undefined;
  const days = drift.baseline_days ?? USUAL_DAYS;
  return [
    `${ohmsText(drift.baseline, drift.baseline_error)}, set ${dateText(drift.baseline_set)} from ${drift.baseline_steps} load steps`,
    days < USUAL_DAYS && `From ${days} ${days === 1 ? "day" : "days"}, for testing. ${USUAL_DAYS} are normal`,
    drift.baseline_other_settings && "Set with another sensor delay or smallest load change, which can shift the result",
  ].filter(Boolean).join(". ");
}

/** How far the resistance is from its baseline. Never 0% when that is not known. */
export function changeText(drift: Drift, change: number | null, now = Date.now()): string | undefined {
  if (drift.baseline === null) return undefined;
  if (change === null || !Number.isFinite(change) || drift.margin === null) {
    return "Not known. It needs a result, and at least 20 load steps in the last 28 days";
  }
  const size = `${change > 0 ? "+" : ""}${change.toFixed(1)}%`;
  if (drift.high) return `${size}, higher for ${duration(now - Date.parse(drift.high_since ?? ""))}`;
  if (Math.abs(change) <= drift.margin) return `${size}, no clear change`;
  return `${size}, ${change > 0 ? "higher" : "lower"} than the baseline`;
}

/** The same from the attributes of the integration's entity */
function driftRows(entity: string | undefined, states: States, now: number): [string, string][] {
  const state = states[entity ?? ""];
  if (state?.attributes?.["baseline"] === undefined) return [];
  const drift = state.attributes as unknown as Drift;
  const isReady = drift.learning?.state === "ready";
  const learning = `${learningText(drift) ?? ""}${isReady ? ". Set it on the integration's page" : ""}` || undefined;
  const change = changeText(drift, state.state.trim() ? Number(state.state) : null, now);
  const rows: [string, string | undefined][] = [
    ["Baseline", baselineText(drift) ?? learning],
    ["Change", change],
    ["Next baseline", change ? learning : undefined],
  ];
  return rows.filter((row): row is [string, string] => row[1] !== undefined);
}

export function resistanceText(info: ResistanceInfo, states: States, now: number): ResistanceText {
  if (info.reason) return { rows: [["Status", `Not estimated, because ${info.reason}`]] };
  const ends = info.from && info.to ? `${info.from} to ${info.to}` : "Supply, up to the voltage sensor";
  if (info.disabled) return { ends, rows: [["Status", "Turned off in Home Assistant"]] };

  const status = states[info.status ?? ""];
  const { collected_steps: collected, used_steps: used, agreeing_steps: agreeing, steps_needed: needed, last_step: last,
    standard_error: error } = status?.attributes ?? {};
  const usual = info.at_least ? USUAL_STEPS_AT_LEAST : USUAL_STEPS;
  const rows: [string, string][] = [];
  if (status?.state === "collecting") {
    rows.push(["Status", `Collecting: ${collected ?? 0} of ${needed ?? usual} load steps`]);
  } else {
    rows.push(["Status", STATUS_TEXT[status?.state ?? ""] ?? "No result at the moment"]);
    if (typeof collected === "number" && collected > 0) {
      const few = collected < usual ? `. Trial only: ${usual} are normally needed` : "";
      const counts = typeof agreeing === "number" ? `${agreeing} agree, of ${used} compared` : `${used} used`;
      rows.push(["Load steps", `${counts}, ${collected} collected${few}`]);
    }
  }
  const time = Date.parse(String(last ?? ""));
  if (Number.isFinite(time)) rows.push(["Last step", ago(now - time)]);
  rows.push(...driftRows(info.change, states, now));

  const raw = states[info.entity ?? ""]?.state;
  const ohms = raw?.trim() ? Number(raw) : NaN;
  if (!Number.isFinite(ohms) || !HAS_VALUE.includes(status?.state ?? "")) return { ends, rows };
  if (info.at_least) {
    rows.push(["Meaning", AT_LEAST_TEXT]);
    return { ends, value: `≥ ${ohms.toFixed(3)} Ω`, entity: info.entity, rows };
  }
  const spread = typeof error === "number" ? ` ± ${Math.max(error, 0.001).toFixed(3)}` : "";
  return { ends, value: `${ohms.toFixed(3)} Ω${spread}`, entity: info.entity, rows };
}

/**
 * The warning while a resistance stays higher than its baseline. It lists what
 * could explain that, because nothing here can tell which it is.
 */
export function riseText(info: ResistanceInfo | undefined, states: States, now: number): string | undefined {
  const change = states[info?.change ?? ""];
  const drift = change?.attributes as unknown as Drift | undefined;
  const ohms = Number(states[info?.entity ?? ""]?.state);
  if (!info || info.disabled || !drift?.high || !drift.baseline || !Number.isFinite(ohms)) return undefined;
  const where = info.from && info.to ? `from ${info.from} to ${info.to}` : "of the supply, up to the voltage sensor,";
  const since = duration(now - Date.parse(drift.high_since ?? ""));
  return (
    `The line-neutral resistance ${where} has been higher than its baseline for ${since}: ` +
    `${ohms.toFixed(3)} Ω, ${Math.round(Number(change!.state))}% above ${drift.baseline.toFixed(3)} Ω. ` +
    "Possible reasons include a connection that has changed, a warmer cable, or a change in the sensors or in how " +
    "loads are used. This is an estimate and says nothing about the earth."
  );
}
