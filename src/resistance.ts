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
  all(config).flatMap(({ entity, status }) => [entity, status].filter((id) => id !== undefined));

const STATUS_TEXT: Record<string, string> = {
  sensor_unavailable: "A sensor does not report. Check the sensors chosen in the integration",
  grid_disconnected: "Paused while the grid is off",
  wrong_direction:
    "Not known, because the voltage rises with the load. Check the direction of the power or current sensor",
  too_coarse: "Not known, because the voltage changes are too small for the sensor to show",
  inconsistent: "Small and large loads disagree, so do not rely on this",
  ok: "OK",
};
/** The integration's default. Its users can choose fewer for a trial. */
const USUAL_STEPS = 20;
const HAS_VALUE = ["ok", "inconsistent", "grid_disconnected"];

function ago(milliseconds: number): string {
  const minutes = Math.max(0, Math.round(milliseconds / 60_000));
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
}

export function resistanceText(info: ResistanceInfo, states: States, now: number): ResistanceText {
  if (info.reason) return { rows: [["Status", `Not estimated, because ${info.reason}`]] };
  const ends = info.from && info.to ? `${info.from} to ${info.to}` : "Supply, up to the voltage sensor";
  if (info.disabled) return { ends, rows: [["Status", "Turned off in Home Assistant"]] };

  const status = states[info.status ?? ""];
  const { collected_steps: collected, used_steps: used, steps_needed: needed, last_step: last,
    standard_error: error } = status?.attributes ?? {};
  const rows: [string, string][] = [];
  if (status?.state === "collecting") {
    rows.push(["Status", `Collecting: ${collected ?? 0} of ${needed ?? USUAL_STEPS} load steps`]);
  } else {
    rows.push(["Status", STATUS_TEXT[status?.state ?? ""] ?? "No result at the moment"]);
    if (typeof collected === "number" && collected > 0) {
      const few = collected < USUAL_STEPS ? `. Trial only: ${USUAL_STEPS} are normally needed` : "";
      rows.push(["Load steps", `${used} used, ${collected} collected${few}`]);
    }
  }
  const time = Date.parse(String(last ?? ""));
  if (Number.isFinite(time)) rows.push(["Last step", ago(now - time)]);

  const raw = states[info.entity ?? ""]?.state;
  const ohms = raw?.trim() ? Number(raw) : NaN;
  if (!Number.isFinite(ohms) || !HAS_VALUE.includes(status?.state ?? "")) return { ends, rows };
  const spread = typeof error === "number" ? ` ± ${Math.max(error, 0.001).toFixed(3)}` : "";
  return { ends, value: `${ohms.toFixed(3)} Ω${spread}`, entity: info.entity, rows };
}
