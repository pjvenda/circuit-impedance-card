import type { States } from "./live";
import { duration } from "./resistance";
import type { CardConfig, NodeConfig } from "./types";

/** The integration's entities for circuits without power. Not live sensors, as for resistances. */
export const noPowerEntities = (config: CardConfig): string[] =>
  config.nodes.flatMap(({ no_power }) => no_power ?? []);

/** What was noticed on a circuit that seems to have no power, and for how long */
export function noPowerText(config: NodeConfig | undefined, states: States, now: number): string | undefined {
  const state = states[config?.no_power ?? ""];
  if (state?.state !== "on") return undefined;
  const { reason, since } = state.attributes as { reason?: string | null; since?: string | null };
  const time = Date.parse(since ?? "");
  const lasted = Number.isFinite(time) ? ` for ${duration(now - time)}` : "";
  return `No power${lasted}${reason ? ` (${reason[0]!.toLowerCase()}${reason.slice(1)})` : ""}`;
}

/** Nothing in the readings tells these apart */
export const NO_POWER_REASONS = [
  "its breaker, RCD or fuse has operated, or one before it",
  "somebody switched the circuit off",
  "its devices were switched off or unplugged, or lost their network, while the circuit still has power",
  "a wire or connection has come loose or broken",
];
