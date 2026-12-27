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

export interface NodeConfig extends SensorConfig {
  id: string;
  name?: string;
  parent?: string;
  cable?: CableConfig;
  /** R1+R2 of this link in ohms at 20 °C. Used instead of cable data. */
  r1_r2?: number;
  /** Device at the supply end of this link. Inherited by child nodes. */
  protection?: ProtectionConfig;
  measured?: { zs?: number };
  /** Lighting has a lower voltage drop limit. Inherited by child nodes. */
  lighting?: boolean;
}

export const SOURCE_TYPES = ["solar", "battery", "generator", "other"] as const;

/** Anything besides the grid that can feed the installation */
export interface SourceConfig extends SensorConfig {
  id: string;
  name?: string;
  type?: (typeof SOURCE_TYPES)[number];
  /** Node it joins at. Defaults to the first node on the supply. */
  connects_to?: string;
  cable?: CableConfig;
  r1_r2?: number;
  protection?: ProtectionConfig;
  /** Impedance of the source itself, ohms, when it runs without the grid */
  ze?: number;
  /** What it feeds when the grid is off. Each node includes those below it. */
  backup?: "all" | string[];
}

export const VIEWS = ["impedance", "load", "voltage"] as const;
export type View = (typeof VIEWS)[number];

export interface CardConfig {
  type: string;
  title?: string;
  supply: {
    ze: number;
    /** Nominal voltage to earth */
    voltage?: number;
    name?: string;
    /** Grid power. Positive is import. */
    power?: EntityList;
    current?: EntityList;
    invert?: boolean;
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
  /** Maximum permitted Zs at operating temperature */
  limit?: number;
  /** Fraction of the limit used. Measured values are held to 80% of it. */
  ratio?: number;
  status: Status;
  protectionLabel?: string;
  /** Rating of the device protecting this link, in amps */
  rating?: number;
}
