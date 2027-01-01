export interface CableConfig {
  /** Line conductor size, mm² */
  live: number;
  /** Circuit protective conductor size, mm² */
  cpc: number;
  /** Neutral size, mm². Defaults to the line conductor's. */
  neutral?: number;
  /** Metres. For a ring final, the full length of the loop. */
  length: number;
  /** Ring final circuit: R1+R2 at the sockets is (r1+r2)/4 */
  ring?: boolean;
}

export interface ProtectionConfig {
  type?: "B" | "C" | "D";
  /** Amps */
  rating?: number;
  /** Overrides the calculated limit, e.g. for fuses or RCD-protected circuits */
  max_zs?: number;
}

/** One entity, or several that are combined into one reading */
export type EntityList = string | string[];

export interface SensorConfig {
  power?: EntityList;
  current?: EntityList;
  /** With several, the lowest reading is used */
  voltage?: EntityList;
  /** Volts added to the voltage reading, to correct a probe that reads low or high */
  voltage_offset?: number;
  /** Reverses the sign of power and current */
  invert?: boolean;
}

/** Where to find the estimated line-neutral resistance of the wiring to an item */
export interface ResistanceInfo {
  /** The names of the two ends. Left out for the supply. */
  from?: string;
  to?: string;
  /** Entity with the resistance */
  entity?: string;
  /** Entity that says whether to trust it */
  status?: string;
  /** The result is only the least that the resistance can be */
  at_least?: boolean;
  /** Entity with the change from the baseline. Older integrations have none. */
  change?: string;
  /** The entities are turned off in Home Assistant */
  disabled?: boolean;
  /** Why there is no estimate, instead of the above */
  reason?: string;
}

/** Sent by the integration with an installation, never written by hand */
export interface WorkedOut {
  resistance?: ResistanceInfo;
  /** Its cable is not fully known, so what it adds is unknown and not zero */
  missing?: boolean;
  /** What R1+R2 is based on, when that is a guess */
  guess?: string;
  /** Parts of `cable` that are guesses */
  inferred?: ("live" | "cpc" | "length" | "ring")[];
  /** Its length or size is a guess from the live resistance */
  from_live?: boolean;
  /** The known parts of an incomplete cable, as text */
  known?: string;
  /** The incomplete cable is a ring. A complete one says so in `cable`. */
  ring?: boolean;
  /** The line conductor of the incomplete cable, mm² */
  size?: number;
  /** What was guessed and why, and what is not known. May contain links. */
  notes?: string[];
  /** Entered values that do not usually go together. May contain links. */
  discrepancies?: string[];
  /** A smart plug or appliance: its position is not known, so it has no Zs */
  plug?: boolean;
  /** With `plug`: it is a hard-wired appliance */
  appliance?: boolean;
  /** Can use power itself, so the circuits below it are not all of its load */
  own_load?: boolean;
  /** Entity that is on while the circuit seems to have no power. Integrations before 0.0.6 have none. */
  no_power?: string;
  /** Feeds only one appliance, so any meters below it measure the same load */
  single_load?: boolean;
  /** Separates the house, or part of it, from the grid */
  islanding_switch?: boolean;
}

export interface NodeConfig extends SensorConfig, WorkedOut {
  id: string;
  name?: string;
  parent?: string;
  cable?: CableConfig;
  /** R1+R2 of this link in ohms at 20 °C. Used instead of cable data. */
  r1_r2?: number;
  /** Device at the supply end of this link. Inherited by child nodes. Null inherits none. */
  protection?: ProtectionConfig | null;
  measured?: { zs?: number; date?: string };
  /** Lighting has a lower voltage drop limit. Inherited by child nodes. */
  lighting?: boolean;
  /** It is a board. Without this, a node is one if a child has a breaker. */
  board?: boolean;
}

export const SOURCE_TYPES = ["solar", "battery", "generator", "other"] as const;

/** Anything besides the grid that can feed the installation */
export interface SourceConfig extends SensorConfig, WorkedOut {
  id: string;
  name?: string;
  type?: (typeof SOURCE_TYPES)[number];
  /** Node it joins at. Defaults to the first node on the supply. */
  connects_to?: string;
  cable?: CableConfig;
  r1_r2?: number;
  protection?: ProtectionConfig;
  measured?: { zs?: number; date?: string };
  /** Impedance of the source itself, ohms, when it runs without the grid */
  ze?: number;
  /** `ze` was not entered, so Zs from this source is too low */
  ze_unknown?: boolean;
  /** What it feeds when the grid is off. Each node includes those below it. */
  backup?: "all" | string[];
}

export const VIEWS = ["impedance", "load", "voltage"] as const;
export type View = (typeof VIEWS)[number];

export interface CardConfig {
  type: string;
  title?: string;
  supply: {
    /** Only the integration may leave it out */
    ze?: number;
    /** Nominal voltage to earth */
    voltage?: number;
    name?: string;
    /** Grid power. Positive is import. */
    power?: EntityList;
    current?: EntityList;
    invert?: boolean;
    /** What `ze` is based on, when that is a guess */
    guess?: string;
    notes?: string[];
    discrepancies?: string[];
    /** The resistance of the supply. Sent by the integration. */
    resistance?: ResistanceInfo;
    /** There is no grid connection at all */
    off_grid?: boolean;
  };
  /** Entity that is off when the grid is disconnected */
  grid_status?: string;
  sources?: SourceConfig[];
  default_view?: View;
  /** Seconds after which a reading is marked as old */
  stale_after?: number;
  /** Conductor resistance multiplier from 20 °C to operating temperature */
  temperature_factor?: number;
  nodes: NodeConfig[];
}

/** What a person writes: circuits in YAML, or a reference to the integration */
export type UserConfig = CardConfig | InstallationConfig;

export interface InstallationConfig {
  type: string;
  title?: string;
  /** Config entry of the integration. Not needed if there is only one. */
  entry?: string;
  default_view?: View;
  stale_after?: number;
}

/** A value that Zs rests on, and why it is a guess */
export interface Guess {
  name: string;
  basis: string;
}

export type Status = "ok" | "warn" | "over" | "none";

export interface TreeNode {
  id: string;
  name: string;
  config?: NodeConfig;
  /** Set for solar, batteries and other sources */
  source?: SourceConfig;
  children: TreeNode[];
  /** Sources that join at this node */
  sources: TreeNode[];
  /** Link R1+R2, ohms at 20 °C */
  linkCold: number;
  /** Link R1+R2, ohms at operating temperature */
  linkHot: number;
  /**
   * Line plus neutral resistance of the link, ohms at operating temperature.
   * Unknown when only R1+R2 was entered.
   */
  linkLoop?: number;
  /** Permitted voltage drop as a fraction of nominal. Not set for sources. */
  dropLimit?: number;
  /** Calculated Zs, ohms at 20 °C */
  zsCold: number;
  /** Calculated Zs, ohms at operating temperature */
  zsHot: number;
  measured?: number;
  /** Guesses that the calculated Zs rests on, from the supply to here */
  guesses: Guess[];
  /** Its own cable is not known, so what the link adds is unknown and not zero */
  isMissing: boolean;
  /** Items on the way whose cable is not known, which Zs leaves out */
  missing: string[];
  /** False without a Ze: Zs is then only what the cables add */
  zeKnown: boolean;
  /** Maximum permitted Zs at operating temperature */
  limit?: number;
  /** Fraction of the limit used. Measured values are held to 80% of it. */
  ratio?: number;
  status: Status;
  protectionLabel?: string;
  /** Rating of the device protecting this link, in amps */
  rating?: number;
}
