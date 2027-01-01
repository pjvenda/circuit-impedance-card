import type { States } from "./live";
import type { CardConfig } from "./types";

/** Values of a form: plain ones, and one group for each section */
export type Values = Record<string, unknown>;

export interface EditItem {
  id: string;
  kind: string;
  name: string;
  parent: string | null;
  /** The fields that apply, by section. Those in no section are under "". */
  fields: Record<string, string[]>;
  values: Values;
  /** The Zs worked out for it, and what that rests on */
  calculated: string[];
  /** What is guessed or not known. May contain links. */
  notes: string[];
  discrepancies: string[];
  up: boolean;
  down: boolean;
}

export interface KindInfo {
  connects: boolean;
  /** Kinds it can be changed into */
  becomes: string[];
  fields: Record<string, string[]>;
}

/** A number that people can change on the page */
export interface Setting {
  value: number;
  default: number;
  limits: [number, number];
}

export type CalibrationSetting = "idle_amps" | "idle_periods" | "correction_min" | "correction_max";

/** What was found about a voltage sensor */
export interface VoltageResult {
  item: string;
  name: string;
  text: string;
  /** The whole correction to use, V. Only if it can be accepted. */
  correction: number | null;
}

export type VoltageSetting = "voltage_above" | "voltage_below";

/** An installation as the integration sends it for editing */
export interface Editable {
  entry: string;
  /** The version that Home Assistant runs. Older ones do not send it. */
  integration?: string;
  title: string;
  version: string;
  /** Load steps before a resistance is shown. Missing after an update, until Home Assistant restarts */
  steps_needed?: Setting;
  learning_days?: Setting;
  /** How far from nominal a voltage may be, %. Integrations before 0.0.6 do not watch it. */
  voltage_range?: Record<VoltageSetting, Setting>;
  /** When voltage sensors are compared. Integrations before 0.0.5 do not. */
  calibration?: Record<CalibrationSetting, Setting>;
  config: Omit<CardConfig, "type"> | null;
  kinds: Record<string, KindInfo>;
  items: EditItem[];
  overview: Overview | null;
  removed?: boolean;
}

/** An installation in words */
export interface Overview {
  items: { name: string; depth: number; text: string }[];
  /** Texts may contain links */
  discrepancies: { name: string; text: string }[];
  /** The supply has no id */
  estimates: { id: string | null; name: string; text: string }[];
  source: string;
}

/** A sensor named in an import */
export interface Reference {
  field: string;
  entity: string;
  /** Names of the items that use it */
  items: string[];
  exists: boolean;
}

/** What an import would do */
export interface Review {
  added: string[];
  changed: string[];
  removed: string[];
  clears: string[];
  resumes: string[];
  left_out: string[];
  check_sign: string[];
  /** Mistakes that were put right while reading */
  fixes: string[];
  overview: Overview;
}

/** What an import needs next. Exactly one of these. */
export interface ImportAnswer {
  sensors?: Reference[];
  review?: Review;
  problems?: string[];
  saved?: boolean;
  stale?: boolean;
}

/** What the integration says about a change. Exactly one of these. */
export interface Answer {
  saved?: boolean;
  /** With `saved`: what to show next */
  item?: string;
  problems?: string[];
  /** Names of the estimates whose load steps would be deleted */
  clears?: string[];
  /** Names of the estimates that have earlier load steps */
  resumes?: string[];
  /** Somebody else changed the installation first */
  stale?: boolean;
}

export const KIND_NAMES: Record<string, { name: string; short: string; help: string }> = {
  circuit: { name: "Circuit", short: "circuit", help: "A circuit, up to its furthest point." },
  spur: { name: "Spur", short: "spur", help: "A branch off a circuit." },
  plug: { name: "Smart plug", short: "plug", help: "A smart plug or meter on a circuit, with no cable of its own." },
  appliance: { name: "Hard-wired appliance", short: "appliance", help: "Something wired in that has its own sensors, such as a car charger." },
  board: { name: "Board", short: "board", help: "A consumer unit or distribution board." },
  junction: { name: "Junction", short: "junction", help: "A joint or split, such as meter tails feeding two boards." },
  islanding_switch: { name: "Islanding switch, such as a gateway", short: "switch", help: "A switching device for islanding (SDFI), often sold as a gateway. It separates the house from the grid so that it can run on its own sources in a power cut. Leave it out if you do not have one. Batteries and solar are then taken to stop when the grid does." },
  grid: { name: "Grid", short: "grid", help: "The grid connection." },
  battery: { name: "Battery", short: "battery", help: "A battery and its inverter." },
  solar: { name: "Solar", short: "solar", help: "Panels and their inverter." },
  generator: { name: "Generator", short: "generator", help: "A generator." },
};

type Option = [value: string, label: string];

export interface Field {
  label: string;
  type: "text" | "long" | "number" | "choice" | "suggest" | "yes" | "date" | "entity" | "entities";
  unit?: string;
  options?: Option[];
  help?: string;
  /** Can be below zero */
  signed?: boolean;
}

const same = (values: string[]): Option[] => values.map((value) => [value, value]);
const SIZE: Field = {
  label: "", type: "choice", unit: "mm²",
  options: same(["1", "1.5", "2.5", "4", "6", "10", "16", "25", "35"]),
};
const USUAL: Option[] = [["usual", "As usual for its kind"], ["yes", "Yes"], ["no", "No"]];

/** How each field is shown. Which ones apply comes from the integration. */
export const FIELDS: Record<string, Record<string, Field>> = {
  "": {
    name: { label: "Name", type: "text" },
    kind: { label: "Kind", type: "choice" },
    connected_to: { label: "Connected to", type: "choice" },
    lighting: { label: "Lighting circuit", type: "yes" },
    single_load: {
      label: "Feeds only one appliance", type: "yes",
      help: "Only for a circuit with nothing else on it. Its meter can then be used for an appliance that measures only voltage, and the meters of a plug and its appliance are not added up. Anything else on the circuit makes that result wrong.",
    },
    estimate: {
      label: "Estimate the resistance of the wiring to here", type: "yes",
      help: "Line and neutral only, from voltage changes when a load of about 460 W or more switches. It needs a voltage sensor here and on a board it is fed from. For a smart plug, turn this on only if it stays in its socket. A plug that measures only voltage uses the meter of its circuit, and then shows the least that the resistance can be. After moving it, start its estimate again.",
    },
    notes: { label: "Notes", type: "long" },
  },
  cable: {
    shape: { label: "Ring or radial", type: "choice", options: [["unknown", "Not known"], ["radial", "Radial"], ["ring", "Ring"]] },
    live: { ...SIZE, label: "Line size" },
    cpc: { ...SIZE, label: "Earth size" },
    length: { label: "Length", type: "number", unit: "m", help: "An estimate is fine. For a ring, the whole loop." },
    neutral: { ...SIZE, label: "Neutral size, if different" },
    r1_r2: { label: "R1+R2", type: "number", unit: "Ω", help: "From a test at 20 °C. Used instead of the cable's size and length." },
  },
  breaker: {
    type: { label: "Type", type: "choice", options: same(["B", "C", "D"]) },
    rating: { label: "Rating", type: "number", unit: "A" },
    device: { label: "Device", type: "suggest", options: [["mcb", "MCB"], ["rcbo", "RCBO"], ["fuse", "Fuse"]], help: "Choose one, or enter something else." },
    rcd_ma: { label: "RCD trip current", type: "number", unit: "mA" },
    max_zs: { label: "Maximum Zs (L-E)", type: "number", unit: "Ω", help: "Only for a fuse or anything else that is not type B, C or D." },
  },
  supply: {
    ze: { label: "Ze (L-E)", type: "number", unit: "Ω", help: "Impedance of the supply itself. For the grid, from a test or your network operator." },
    earthing: { label: "Earthing", type: "choice", options: same(["TN-S", "TN-C-S", "TT"]), help: "If Ze is empty, this improves the guess, which is marked ≈. For TT it is not guessed." },
    backup: { label: "Keeps running without the grid", type: "choice", options: USUAL },
    supply: { label: "Can supply the house", type: "choice", options: USUAL },
    load: { label: "Can use power", type: "choice", options: USUAL },
  },
  test: {
    date: { label: "Date", type: "date" },
    zs: { label: "Measured Zs (L-E)", type: "number", unit: "Ω", help: "Leave empty if it was not tested." },
  },
  sensors: {
    power: { label: "Power", type: "entities", help: "Positive when using power, or when supplying for something that supplies the house, such as the grid. For a resistance estimate, choose one sensor. On the grid, it must also show exports. Power is better than current if you have both." },
    current: { label: "Current", type: "entities", help: "Signed in the same way as power." },
    invert: { label: "Reverse the sign", type: "yes", help: "For a sensor with the opposite sign." },
    voltage: { label: "Voltage", type: "entities", help: "Measured at this item. On the grid, only needed for a sensor at the meter when the first item has a different one. A plug on a circuit is not suitable for the supply, because it adds that circuit's wiring. A meter at the breaker measures the board's voltage, not the circuit's." },
    voltage_offset: { label: "Voltage correction", type: "number", signed: true, unit: "V", help: "Added to the reading wherever it is shown. Positive for a sensor that reads low. The page of the integration can suggest it. Resistance estimates do not use it." },
    voltage_trusted: { label: "I trust this voltage sensor", type: "yes", help: "The others are compared with it. Tick this only for a sensor known to be right, for example after a competent person has checked it with a calibrated tester. Being at the consumer unit does not make it right." },
    grid_status: { label: "Grid connected", type: "entity", help: "On while the grid is connected." },
    update_interval: { label: "Slowest sensor", type: "number", unit: "s", help: "How long the slowest sensor used for the resistance estimate takes to show a change, including the voltage sensor of the board and any meter on the circuit. 30 seconds if left empty. Too short makes the resistance read low." },
    min_step: { label: "Smallest load change", type: "number", unit: "A", help: "Smaller changes are ignored by the resistance estimate. If empty, 4 A for the grid and 2 A for anything else." },
  },
};

export const SECTION_NAMES: Record<string, string> = {
  cable: "Cable",
  breaker: "Breaker",
  supply: "Supply",
  test: "Latest test",
  sensors: "Sensors",
};

/** Shown under the name of a section */
export const SECTION_HELP: Record<string, string> = {
  cable: "From what it is connected to, up to its furthest point.",
  test: "A new date adds a result. The same date replaces it.",
  sensors: "Shown on the cards. To estimate the resistance of the supply, it needs grid power or current, and a voltage sensor on the first item. For the wiring to an appliance, smart plug or board, choose its own sensors.",
};

/**
 * Earth size in flat twin and earth cable, by line size in mm². From
 * twin_and_earth in reference.json, and a test keeps them the same.
 */
export const TWIN_AND_EARTH: Record<string, string> = {
  "1": "1", "1.5": "1", "2.5": "1.5", "4": "1.5", "6": "2.5", "10": "4", "16": "6",
};
const OTHER = "other";
/** Shown one by one only for other sizes */
export const SIZE_FIELDS = ["live", "cpc", "neutral"];

/** The choices for the sizes of a cable: the usual pairs, or each one separately */
export const CABLE_SIZES: Option[] = [
  ["", ""],
  ...Object.entries(TWIN_AND_EARTH)
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([live, cpc]): Option => [`${live}/${cpc}`, `T&E ${live} mm²`]),
  [OTHER, "Other sizes"],
];

/** Which of the choices a cable is */
export function cableSize(cable: Values): string {
  const [live, cpc, neutral] = SIZE_FIELDS.map((name) => (isEmpty(cable[name]) ? undefined : String(cable[name])));
  if (cable["size"] === OTHER) return OTHER;
  if (!live && !cpc && !neutral) return "";
  return live && !neutral && TWIN_AND_EARTH[live] === cpc ? `${live}/${cpc}` : OTHER;
}

/** The cable after making a choice. Its shape and length stay. */
export function withCableSize(cable: Values, size: string): Values {
  // "size" is only for the form. It is not a field, so it is never sent
  if (size === OTHER) return { ...cable, size };
  const [live, cpc] = size ? size.split("/") : [];
  return { ...cable, size: undefined, live, cpc, neutral: undefined };
}

const isEmpty = (value: unknown): boolean =>
  value === undefined || value === null || value === "" ||
  (typeof value === "number" && !Number.isFinite(value)) ||
  (Array.isArray(value) && value.length === 0);

/**
 * Only the fields that apply, without the empty ones. Every section is kept,
 * because leaving one out would mean that it did not change.
 */
export function formFrom(values: Values, fields: Record<string, string[]>): Values {
  const pick = (from: Values, names: string[]) =>
    Object.fromEntries(
      names
        .map((name) => {
          const value = from[name];
          return [name, Array.isArray(value) ? value.filter((v) => !isEmpty(v)) : value];
        })
        .filter(([, value]) => !isEmpty(value)),
    );
  const form = pick(values, fields[""] ?? []);
  for (const [section, names] of Object.entries(fields)) {
    if (section) form[section] = pick((values[section] as Values | undefined) ?? {}, names);
  }
  return form;
}

/** What a new item starts with */
export function newValues(kind: string, parent: string, name = ""): Values {
  return {
    name,
    kind,
    connected_to: parent,
    cable: { shape: "unknown" },
    supply: { backup: "usual", supply: "usual", load: "usual" },
    ...(kind === "appliance" || kind === "board" ? { estimate: true } : {}),
  };
}

/** The likeliest thing to add to an item */
export const usualKind = (parent?: EditItem): string =>
  parent && ["circuit", "spur"].includes(parent.kind) ? "spur" : "circuit";

/** Every item, indented by how far it is along */
export function tree(data: Editable): Option[] {
  const depth = new Map<string | null, number>([[null, -1]]);
  return data.items.map(({ id, name, parent }) => {
    depth.set(id, depth.get(parent)! + 1);
    return [id, `${"\u2003".repeat(depth.get(id)!)}${name}`];
  });
}

/** The same, but only those that something can be connected to */
export function places(data: Editable, moving?: string): Option[] {
  const left = new Set<string>(moving === undefined ? [] : [moving]);
  for (const { id, parent } of data.items) {
    // Nothing can be connected to itself, or to what is behind it
    if (parent !== null && left.has(parent)) left.add(id);
  }
  const kinds = new Map(data.items.map(({ id, kind }) => [id, kind]));
  return tree(data).filter(([id]) => !left.has(id) && data.kinds[kinds.get(id)!]?.connects);
}

/** Everything connected through an item, by name */
export function behind(data: Editable, id: string): string[] {
  const found = new Set([id]);
  const names: string[] = [];
  for (const item of data.items) {
    if (item.parent !== null && found.has(item.parent)) {
      found.add(item.id);
      names.push(item.name);
    }
  }
  return names;
}

const STATUS_DOMAINS = ["binary_sensor", "sensor", "input_boolean", "switch"];

/** Sensors that suit a field, by entity id, with their names */
export function sensorsFor(field: string, states: States): Option[] {
  return Object.entries(states)
    .filter(([id, state]) =>
      field === "grid_status"
        ? STATUS_DOMAINS.includes(id.split(".")[0]!)
        : id.startsWith("sensor.") && state?.attributes["device_class"] === field,
    )
    .map(([id, state]): Option => [id, String(state?.attributes["friendly_name"] ?? id)])
    .sort(([, a], [, b]) => a.localeCompare(b));
}

/** A sensor's name and what it reads now, to confirm that it is the right one */
export function sensorNow(id: string, states: States): string {
  const state = states[id];
  if (!state) return "Not found in Home Assistant";
  const { friendly_name: name, unit_of_measurement: unit } = state.attributes;
  return `${name ?? id}: ${state.state}${unit ? ` ${unit}` : ""} now`;
}
