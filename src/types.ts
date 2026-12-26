export interface CableConfig {
  /** Line conductor size, mm² */
  live: number;
  /** Circuit protective conductor size, mm² */
  cpc: number;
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

export interface NodeConfig {
  id: string;
  name?: string;
  parent?: string;
  cable?: CableConfig;
  /** R1+R2 of this link in ohms at 20 °C. Used instead of cable data. */
  r1_r2?: number;
  /** Device at the supply end of this link. Inherited by child nodes. */
  protection?: ProtectionConfig;
  measured?: { zs?: number };
}

export interface CardConfig {
  type: string;
  title?: string;
  supply: { ze: number; voltage?: number };
  /** Conductor resistance multiplier from 20 °C to operating temperature */
  temperature_factor?: number;
  nodes: NodeConfig[];
}

export type Status = "ok" | "warn" | "over" | "none";

export interface TreeNode {
  id: string;
  name: string;
  config?: NodeConfig;
  children: TreeNode[];
  /** Link R1+R2, ohms at 20 °C */
  linkCold: number;
  /** Link R1+R2, ohms at operating temperature */
  linkHot: number;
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
}
