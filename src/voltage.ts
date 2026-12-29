import { unprobedLinks, type Live } from "./live";
import { statusFor } from "./model";
import type { CardConfig, Status, TreeNode } from "./types";

/** Voltage at one node, and the change along the link feeding it */
export interface VoltageNode {
  /** Best value: the sensor if there is one, otherwise the estimate */
  volts?: number;
  isMeasured: boolean;
  /** From the point upstream and the current in the link */
  estimate?: number;
  /** The estimate starts from a real reading and not from the nominal voltage */
  anchored: boolean;
  /** Volts lost along the link, away from the supply. Negative is a rise. */
  linkDrop?: number;
  /** `linkDrop` rests on a guessed cable */
  isGuess: boolean;
  /** `drop` rests on a guessed cable, so it is not compared with the limit */
  isDropGuess: boolean;
  /** Names of the items whose guessed cable `drop` rests on */
  dropGuesses: string[];
  /** The same for `estimate` */
  estimateGuesses: string[];
  /** Volts lost since the origin. Negative is a rise. */
  drop?: number;
  /** Drop as a fraction of the nominal voltage */
  dropShare?: number;
  /** Share of the drop limit used. A rise uses none of it. */
  ratio?: number;
  status: Status;
}

export interface Voltages {
  nodes: Map<string, VoltageNode>;
  /** Voltage at the supply, worked back from the first reading beside it */
  supply?: number;
  /** Nodes on the supply without a voltage reading, where nominal is assumed */
  assumed: TreeNode[];
}

/**
 * Works out the voltage at every node. Drop is measured from the origin, which
 * is the consumer unit when it has no cable of its own. A failed voltage sensor
 * hides the voltage as far back as `unprobedLinks` goes, and is not estimated.
 */
export function readVoltages(root: TreeNode, config: CardConfig, live: Live): Voltages {
  const nominal = config.supply.voltage ?? 230;
  const nodes = new Map<string, VoltageNode>();
  const assumed: TreeNode[] = [];
  let supply: number | undefined;
  const unprobed = unprobedLinks(root, live);

  /** Volts lost in the cable, from the current in it */
  const calculatedDrop = (node: TreeNode): number | undefined => {
    if (node.linkLoop === undefined || node.linkLoop === 0) return node.linkLoop;
    const at = live.nodes.get(node.id);
    // Part of the current is unknown, so the drop would come out too low.
    if (at?.amps === undefined || at.flow === undefined || at.partial) return undefined;
    // A source supplying the installation is at a higher voltage than it.
    const away = Math.sign(at.flow) * (node.source ? -1 : 1);
    return away * at.amps * node.linkLoop;
  };

  const isCableGuess = ({ config }: TreeNode) => !!(config?.guess || config?.inferred?.length);

  interface Upstream {
    volts?: number;
    /** Items whose guessed cable `volts`, `calculated` and `origin` rest on */
    voltsGuesses: string[];
    calculatedGuesses: string[];
    originGuesses: string[];
    anchored: boolean;
    /** Calculated drop since the origin */
    calculated?: number;
    origin?: number;
    originMeasured: boolean;
  }

  const visit = (node: TreeNode, up: Upstream) => {
    const at = live.nodes.get(node.id);
    const own = at?.voltage === "ok" ? at.volts : undefined;
    // A working sensor shows there is voltage, whatever the backup settings say.
    const isHidden = own === undefined && (!at?.supplied || unprobed.has(node.id));
    const lost = calculatedDrop(node);
    const calculated =
      up.calculated === undefined || lost === undefined ? undefined : up.calculated + lost;
    const estimate =
      isHidden || up.volts === undefined || lost === undefined ? undefined : up.volts - lost;
    const volts = isHidden ? undefined : (own ?? estimate);
    const isMeasured = !isHidden && own !== undefined;
    const anchored = volts !== undefined && (isMeasured || up.anchored);

    const lostGuess = isCableGuess(node) && lost !== 0;
    const ownGuesses = lostGuess ? [node.name] : [];
    const estimateGuesses = [...up.voltsGuesses, ...ownGuesses];
    const voltsGuesses = isMeasured ? [] : estimateGuesses;
    const calculatedGuesses = [...up.calculatedGuesses, ...ownGuesses];
    const isDifference = anchored && up.anchored && up.volts !== undefined;
    const isGuess = isDifference && isMeasured ? up.voltsGuesses.length > 0 : lostGuess;

    // Readings are compared only with other readings, never with an assumed voltage.
    const linkDrop = isHidden
      ? undefined
      : isDifference
        ? up.volts! - volts!
        : lost;
    const isFromOrigin = up.originMeasured && up.origin !== undefined && anchored;
    const drop = isHidden ? undefined : isFromOrigin ? up.origin! - volts! : calculated;
    const dropGuesses = isFromOrigin
      ? [...new Set([...up.originGuesses, ...voltsGuesses])]
      : calculatedGuesses;
    const isDropGuess = dropGuesses.length > 0;
    const dropShare = drop === undefined ? undefined : drop / nominal;
    const ratio =
      dropShare === undefined || node.dropLimit === undefined || isDropGuess
        ? undefined
        : Math.max(0, dropShare) / node.dropLimit;
    nodes.set(node.id, {
      volts, isMeasured, estimate, anchored, linkDrop, drop, dropShare, ratio,
      isGuess, isDropGuess, dropGuesses, estimateGuesses, status: statusFor(ratio),
    });
    for (const next of [...node.children, ...node.sources]) {
      visit(next, { ...up, volts, anchored, calculated, voltsGuesses, calculatedGuesses });
    }
  };

  for (const top of root.children) {
    const at = live.nodes.get(top.id);
    const own = at?.voltage === "ok" ? at.volts : undefined;
    const lost = calculatedDrop(top);
    if (own === undefined && at?.supplied && !unprobed.has(top.id)) assumed.push(top);
    // With a reading, the origin is that reading plus what its own cable loses.
    const origin = own === undefined ? nominal : lost === undefined ? undefined : own + lost;
    if (own !== undefined) supply ??= origin;
    const originGuesses = own !== undefined && isCableGuess(top) && lost !== 0 ? [top.name] : [];
    visit(top, {
      volts: origin,
      anchored: own !== undefined,
      voltsGuesses: originGuesses,
      calculated: 0,
      calculatedGuesses: [],
      originGuesses,
      origin,
      originMeasured: own !== undefined,
    });
  }
  return { nodes, supply, assumed };
}
