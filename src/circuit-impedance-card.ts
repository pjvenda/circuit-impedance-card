import { LitElement, css, html, nothing, svg } from "lit";
import {
  RADIUS,
  layoutTree,
  linkWidth,
  routePath,
  upstreamOf,
  type Layout,
  type PlacedNode,
} from "./layout";
import {
  configuredEntities,
  feedingLinks,
  readLive,
  unprobedLinks,
  type Live,
  type LiveNode,
  type States,
} from "./live";
import {
  MEASURED_LIMIT_FACTOR,
  buildTree,
  islandResults,
  type IslandResult,
} from "./model";
import { resistanceEntities, resistanceText } from "./resistance";
import { readVoltages, type Voltages } from "./voltage";
import { subscribe, type Hass, type Update } from "./installation";
import { VIEWS } from "./types";
import type {
  CardConfig,
  InstallationConfig,
  NodeConfig,
  Status,
  TreeNode,
  UserConfig,
  View,
} from "./types";

const CARD_TYPE = "circuit-impedance-card";
const SOURCES_URL =
  "https://github.com/pjvenda/circuit-impedance-card/blob/main/docs/reference.md";
const VIEW_NAMES: Record<View, string> = {
  impedance: "Impedance (Zs)",
  load: "Load",
  voltage: "Voltage",
};
/** Links are drawn against at least this many amps, so an idle house looks idle */
const MIN_SCALE_AMPS = 10;
/** The same for volts lost, so that sensor noise does not draw thick links */
const MIN_SCALE_VOLTS = 5;
/** Seconds for a dot to move one step. Fixed values avoid jumps on small changes. */
const DOT_SECONDS = [0.4, 0.6, 0.8, 1.2, 1.6, 2.4, 3.2, 4.8, 6.4, 9];
const DOT_STEP = 24;

const ohms = (value: number) => `${value.toFixed(2)} Ω`;
const watts = (value: number) =>
  Math.abs(value) < 1000
    ? `${Math.round(Math.abs(value))} W`
    : `${(Math.abs(value) / 1000).toFixed(1)} kW`;
/** Cable losses are often only a few watts */
const lossWatts = (value: number) => (value < 9.95 ? `${value.toFixed(1)} W` : watts(value));
const amps = (value: number) => `${value.toFixed(1)} A`;
const volts = (value: number) => `${value.toFixed(1)} V`;
/** Volts gained or lost. A drop is negative here, as it is on the card. */
const signed = (value: number, digits = 1): string => {
  const text = Math.abs(value).toFixed(digits);
  return Number(text) === 0 ? text : `${value < 0 ? "−" : "+"}${text}`;
};
const age = (seconds: number) =>
  seconds < 60
    ? `${Math.max(0, Math.round(seconds))} s ago`
    : seconds < 3600
      ? `${Math.round(seconds / 60)} min ago`
      : `${Math.round(seconds / 3600)} h ago`;
const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

const STATUS_TEXT = {
  ok: "Within limit",
  warn: "Close to limit",
  over: "Over limit",
  none: "No limit set",
} as const;

/** Links share a route near their parent, so the most serious is drawn last */
const DRAW_ORDER = { none: 0, flow: 1, ok: 2, warn: 3, over: 4 } as const;

/** What a view shows for one node and its link */
interface NodeView {
  value: string;
  sub?: string;
  /** Share of the limit, drawn as an arc */
  ratio?: number;
  status: Status | "flow";
  badge?: string;
  /** Set if Zs uses a guess made for this item: what it was based on. Impedance view only. */
  guess?: string;
  /** Accessible description, without the name */
  description: string;
  size: number;
  /** Above the link */
  top?: string;
  /** Below the link */
  under?: string;
  /** Shown only along the selected route */
  bottom?: string;
  /** Amps along the link, for moving dots. Positive runs away from the parent. */
  flow?: number;
  faded?: boolean;
  /** Nothing confirms the link, so no impedance is shown on it */
  unprobed?: boolean;
}

/** Shown as a badge, so that status does not depend on colour alone */
const STATUS_MARK = { ok: "", warn: "!", over: "✕", none: "", flow: "" } as const;

const DROP_STATUS_TEXT = {
  ok: "Voltage drop within limit",
  warn: "Voltage drop close to limit",
  over: "Voltage drop over limit",
  none: "No limit set",
} as const;

const LOAD_STATUS_TEXT = {
  ok: "Within breaker rating",
  warn: "Close to breaker rating",
  over: "Over breaker rating",
  none: "No breaker rating set",
} as const;

/** Short form, by the line conductor's size as cables are usually named */
function cableText(config?: NodeConfig): string | undefined {
  const cable = config?.cable;
  if (!cable || (config.r1_r2 !== undefined && !config.inferred)) {
    const resistance =
      config?.r1_r2 !== undefined && (config.guess ? "R1+R2 ≈" : "R1+R2 entered");
    return [config?.known && `${config.known}, part known`, resistance].filter(Boolean).join(" · ") || undefined;
  }
  const { live, length } = guessMarks(config!);
  return `${live}${cable.live} mm² · ${length}${metres(cable.length)}${cable.ring ? " ring" : ""}`;
}

const metres = (length: number) => `${Number(length.toFixed(1))} m`;

/** "≈" for the parts of a cable that are guesses */
function guessMarks({ inferred = [] }: NodeConfig) {
  const mark = (part: "live" | "cpc" | "length") => (inferred.includes(part) ? "≈" : "");
  return { live: mark("live"), cpc: mark("cpc"), length: mark("length") };
}

/** The cable in full, for the details panel */
function cableDetails(config?: NodeConfig): string | undefined {
  const cable = config?.cable;
  if (!cable || (config.r1_r2 !== undefined && !config.inferred)) return cableText(config);
  const mark = guessMarks(config);
  const { live, neutral = live, cpc, length, ring } = cable;
  const lineAndNeutral =
    neutral === live
      ? `${mark.live}${live} mm² line and neutral`
      : `${mark.live}${live} mm² line, ${neutral} mm² neutral`;
  return `${lineAndNeutral}, ${mark.cpc}${cpc} mm² earth, ${mark.length}${metres(length)}${ring ? " ring" : ""}`;
}

/** Shown wherever a corrected voltage is, so that a correction is never hidden */
const correctionRow = (live?: LiveNode): [string, string][] =>
  live?.correction ? [["Correction included", `${signed(live.correction)} V`]] : [];

/** Breaker and cable feeding a node, for the details panel */
function supplyRows(node: TreeNode): [string, string][] {
  const rows: [string, string][] = [];
  if (node.rating !== undefined && node.protectionLabel) {
    const inherited = node.config?.protection ? "" : ", further upstream";
    rows.push(["Breaker", `${node.protectionLabel}${inherited}`]);
  }
  const cable = cableDetails(node.config);
  if (cable) rows.push(["Cable", cable]);
  return rows;
}

/** Whether to leave out "no cable data". A plug or appliance never has any. */
const hasLinkData = (node: TreeNode): boolean =>
  node.config?.cable !== undefined || node.config?.r1_r2 !== undefined || !!node.config?.plug;

/** The cable is guessed, and so is any drop or loss worked out from it */
const isCableGuess = ({ config }: TreeNode): boolean =>
  !!(config?.guess || config?.inferred?.length);

/** Protection and cable of a link */
const linkText = (node: TreeNode): string | undefined =>
  [node.config?.protection && node.protectionLabel, cableText(node.config)]
    .filter(Boolean)
    .join(" · ") || undefined;

/** "≈" when a value rests on a guess, "≥" when parts of it are not known */
const prefixOf = (isGuess: boolean, missing: string[]) =>
  isGuess ? "≈" : missing.length > 0 ? "≥" : "";
const zsPrefix = (node: TreeNode) => prefixOf(node.guesses.length > 0, node.missing);

/** How the calculated Zs compares with its limit, or why it is not compared */
function zsStatus(node: TreeNode): string {
  if (node.ratio !== undefined || node.limit === undefined) return STATUS_TEXT[node.status];
  if (!node.zeKnown) return "Not compared with a limit, because Ze is not known";
  return node.guesses.length > 0
    ? "Not compared with a limit, because it rests on a guess"
    : "Not compared with a limit, because part of the cable data is not known";
}

/** Text from the integration, in which only web links are recognised */
function linked(text: string) {
  return text.split(/(\[[^\]]+\]\(https:\/\/[^\s)]+\))/).map((part) => {
    const link = /^\[([^\]]+)\]\((https:\/\/[^\s)]+)\)$/.exec(part);
    return link
      ? html`<a href=${link[2]!} target="_blank" rel="noreferrer">${link[1]}</a>`
      : part;
  });
}

/** What was guessed about an item itself, in a few words for a tooltip */
function guessText(basis?: string, inferred?: NodeConfig["inferred"]): string | undefined {
  if (basis) return `Guess based on: ${basis}`;
  return inferred?.length ? "Guess: part of the cable was not entered" : undefined;
}

/** What a source or the grid is doing, from the sign of its flow */
function flowWord(node: TreeNode, flow: number): string {
  if (Math.abs(flow) < 1) return "idle";
  if (!node.source) return flow > 0 ? "import" : "export";
  if (node.source.type === "battery") return flow > 0 ? "discharge" : "charge";
  return flow > 0 ? "supply" : "draw";
}

class CircuitImpedanceCard extends LitElement {
  static properties = {
    hass: { attribute: false },
    _config: { state: true },
    _selected: { state: true },
    _view: { state: true },
    _message: { state: true },
  };

  /** Set by Home Assistant on every state change */
  declare hass?: Hass;
  declare _config?: CardConfig;
  declare _selected?: string;
  declare _view: View;
  /** Shown instead of the tree */
  declare _message?: string;
  /** Set when the circuits come from the integration */
  private _reference?: InstallationConfig;
  private _unsubscribe?: () => void;
  private _tree?: TreeNode;
  private _layout?: Layout;
  private _entities: string[] = [];
  /** Entities that are shown, but are not live sensors */
  private _results: string[] = [];
  private _live?: Live;
  /** Results by node while the grid is off */
  private _island = new Map<string, IslandResult>();
  private _unprobed = new Set<string>();
  private _voltages?: Voltages;
  private _views = new Map<string, NodeView>();
  private _maxLink = 0;

  static getStubConfig(
    hass?: Hass,
  ): Omit<CardConfig, "type"> | Omit<InstallationConfig, "type"> {
    if (hass?.config?.components.includes("circuit_impedance")) return {};
    return {
      supply: { voltage: 230, ze: 0.35 },
      nodes: [
        { id: "cu", name: "Consumer unit" },
        {
          id: "sockets",
          name: "Sockets",
          parent: "cu",
          protection: { type: "B", rating: 32 },
          cable: { live: 2.5, cpc: 1.5, length: 60, ring: true },
        },
        {
          id: "lights",
          name: "Lights",
          parent: "cu",
          protection: { type: "B", rating: 6 },
          cable: { live: 1.5, cpc: 1, length: 30 },
        },
      ],
    };
  }

  setConfig(config: UserConfig): void {
    // Throws on invalid config; Home Assistant shows the message in an error card.
    const isManual = "nodes" in config || "supply" in config;
    if (isManual) {
      if ("entry" in config) throw new Error("use either entry or nodes, not both");
      this._disconnect();
      this._reference = undefined;
      this._message = undefined;
      this._show(config as CardConfig);
      return;
    }
    const { entry, default_view: view, stale_after: stale } = config;
    for (const key of ["sources", "grid_status", "temperature_factor"]) {
      if (key in config) throw new Error(`${key} needs nodes. Otherwise it comes from the integration`);
    }
    if (entry !== undefined && typeof entry !== "string") throw new Error("entry must be text");
    if (view !== undefined && !VIEWS.includes(view)) {
      throw new Error(`default_view must be one of: ${VIEWS.join(", ")}`);
    }
    if (stale !== undefined && !(typeof stale === "number" && stale > 0)) {
      throw new Error("stale_after must be a number greater than 0");
    }
    this._disconnect();
    this._reference = config;
    this._clear("Loading…");
    this._connect();
  }

  private _show(config: CardConfig, fromIntegration = false): void {
    const tree = buildTree(config, fromIntegration);
    const isUpdate = fromIntegration && this._tree !== undefined;
    this._tree = tree;
    this._layout = layoutTree(tree);
    this._entities = configuredEntities(config);
    this._results = resistanceEntities(config);
    if (!isUpdate) {
      this._view =
        config.default_view ?? (this._entities.length > 0 ? "load" : "impedance");
    }
    if (!isUpdate || !this._layout.nodes.some((n) => n.node.id === this._selected)) {
      this._selected = undefined;
    }
    this._config = config;
  }

  private _clear(message: string): void {
    this._tree = this._layout = this._config = undefined;
    this._entities = this._results = [];
    this._message = message;
  }

  connectedCallback(): void {
    super.connectedCallback();
    this._connect();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this._disconnect();
  }

  private _connect(): void {
    if (!this._reference || this._unsubscribe || !this.isConnected || !this.hass?.connection) return;
    this._unsubscribe = subscribe(this.hass.connection, this._reference.entry, (update) =>
      this._receive(update),
    );
  }

  private _disconnect(): void {
    this._unsubscribe?.();
    this._unsubscribe = undefined;
  }

  private _receive({ config, message }: Update): void {
    if (!config) {
      this._clear(message ?? "Nothing to show");
      return;
    }
    const { type, title, default_view, stale_after } = this._reference!;
    try {
      this._show({ ...config, type, title, default_view, stale_after }, true);
      this._message = undefined;
    } catch (error) {
      this._clear(`This installation cannot be drawn: ${(error as Error).message}`);
    }
  }

  updated(): void {
    this._connect();
  }

  /** Most state changes in Home Assistant do not concern this card */
  shouldUpdate(changed: Map<string, unknown>): boolean {
    if (!this._tree) return true;
    if (changed.size !== 1 || !changed.has("hass")) return true;
    const old = changed.get("hass") as { states: States } | undefined;
    return [...this._entities, ...this._results].some(
      (id) => old?.states[id] !== this.hass?.states[id],
    );
  }

  willUpdate(): void {
    if (!this._config || !this._tree || !this._layout) return;
    this._live =
      this._entities.length > 0 || this._config.supply.off_grid || this._view !== "impedance"
        ? readLive(this._tree, this._config, this.hass?.states ?? {}, Date.now())
        : undefined;
    this._island = this._live?.gridOff
      ? islandResults(this._tree)
      : new Map();
    this._unprobed = this._live
      ? unprobedLinks(this._tree, this._live)
      : new Set();
    this._voltages =
      this._view === "voltage" && this._live
        ? readVoltages(this._tree, this._config, this._live)
        : undefined;
    const viewOf = {
      impedance: (node: TreeNode) => this._impedanceView(node),
      load: (node: TreeNode) => this._loadView(node),
      voltage: (node: TreeNode) => this._voltageView(node),
    }[this._view];
    this._views = new Map(
      this._layout.nodes.map(({ node }) => [node.id, viewOf(node)]),
    );
    const largest = Math.max(...[...this._views.values()].map((v) => v.size));
    const smallestScale = { impedance: 0, load: MIN_SCALE_AMPS, voltage: MIN_SCALE_VOLTS };
    this._maxLink = Math.max(largest, smallestScale[this._view]);
  }

  private _impedanceView(node: TreeNode): NodeView {
    const fault = this._voltageFault(node);
    if (fault) {
      return {
        value: "–",
        sub: fault.short,
        status: "none",
        description: fault.text,
        size: 0,
        bottom: linkText(node),
        unprobed: true,
      };
    }
    const unknown = this._unknownZs(node);
    if (unknown) {
      return {
        value: "–",
        sub: unknown.short,
        status: "none",
        description: unknown.text,
        size: 0,
        bottom: linkText(node),
      };
    }
    if (this._live?.gridOff) return this._islandView(node);
    const isMeasured = node.measured !== undefined;
    const value = node.measured ?? node.zsHot;
    const { ratio, status } = node;
    const percent = ratio === undefined ? undefined : `${Math.round(ratio * 100)}%`;
    const isPart = !isMeasured && !node.zeKnown;
    const prefix = isMeasured ? "" : zsPrefix(node);
    const quantity = !node.config
      ? "Ze (L-E)"
      : isMeasured
        ? "measured Zs (L-E)"
        : isPart
          ? "Ze not known, the cables add"
          : "estimated Zs (L-E)";
    const incomplete = !isMeasured && node.missing.length > 0;
    return {
      value: `${prefix}${isPart ? "+" : ""}${value.toFixed(2)}`,
      sub: percent ?? (incomplete ? "part known" : isPart ? "no Ze" : undefined),
      ratio,
      status,
      badge: isMeasured ? "M" : undefined,
      guess: isMeasured ? undefined : guessText((node.config ?? this._config!.supply).guess),
      description: [
        `${quantity} ${prefix}${ohms(value)}`,
        incomplete && `without ${node.missing.join(" and ")}, whose cable is not known`,
        node.config && zsStatus(node),
        percent && `${percent} of limit`,
      ]
        .filter(Boolean)
        .join(", "),
      size: node.linkHot,
      top: this._added(node),
      bottom: linkText(node),
    };
  }

  /** What the link to a node adds to Zs */
  private _added(node: TreeNode): string | undefined {
    if (!(node.linkCold > 0)) return undefined;
    return `${node.config?.guess ? "≈" : ""}+${ohms(node.linkHot)}`;
  }

  /** Why there is no Zs to show, whatever supplies the node */
  private _unknownZs(node: TreeNode): { short: string; text: string } | undefined {
    if (node.config?.plug) {
      const [short, what] = node.config.appliance ? ["no Zs", "an appliance"] : ["plug", "a plug"];
      return { short, text: `No Zs, because where ${what} is on its circuit is not known` };
    }
    if (!node.config) {
      return node.zeKnown || this._live?.gridOff ? undefined : { short: "no Ze", text: "Ze is not known" };
    }
    // The first item is still worth showing: its Zs is at least Ze.
    const isFirst = this._tree!.children.includes(node);
    return node.isMissing && node.measured === undefined && !isFirst
      ? { short: "no cable", text: "Its cable is not known, so Zs is not shown" }
      : undefined;
  }

  /** The supply while it is off, or if there is none */
  private _gridOffView() {
    return this._config!.supply.off_grid
      ? { value: "–", sub: "no grid", description: "No grid connection", faded: true }
      : { value: "Off", sub: "grid", description: "Grid disconnected", faded: true };
  }

  /** Why Zs is not shown for a node whose voltage nothing confirms */
  private _voltageFault(node: TreeNode): { short: string; text: string } | undefined {
    switch (this._live?.nodes.get(node.id)?.voltage) {
      case "missing":
        return { short: "no reading", text: "No voltage reading, so Zs is not shown" };
      case "dead":
        return { short: "no voltage", text: "No voltage here, so Zs is not shown" };
      default:
        return this._unprobed.has(node.id)
          ? { short: "no reading", text: "Voltage not confirmed here or beyond, so Zs is not shown" }
          : undefined;
    }
  }

  /** Grid figures and test results do not apply while a source runs alone */
  private _islandView(node: TreeNode): NodeView {
    const common = {
      size: node.linkHot,
      top: this._added(node),
      bottom: linkText(node),
    };
    if (!node.config) return { ...common, ...this._gridOffView(), status: "none" };
    const result = this._island.get(node.id);
    if (!result) {
      return { ...common, value: "–", sub: "no backup", status: "none", description: "No backup supply", faded: true };
    }
    return {
      ...common,
      value: `${prefixOf(result.isGuess, result.missing)}${result.zs.toFixed(2)}`,
      sub: result.missing.length > 0 ? "part known" : undefined,
      guess: result.route.some((s) => s.link === node.id) ? guessText(node.config.guess) : undefined,
      status: "none",
      description: `estimated Zs (L-E) from ${result.source.name} ${prefixOf(result.isGuess, result.missing)}${ohms(result.zs)}`,
    };
  }

  private _loadView(node: TreeNode): NodeView {
    const live = this._live?.nodes.get(node.id);
    const { flow, load } = live ?? {};
    const bottom = linkText(node);
    const base = { status: "none", size: 0, bottom } as const;
    const isGrid = !node.config;
    if (isGrid && this._live?.gridOff) {
      return { ...base, ...this._gridOffView() };
    }
    if (live && !live.supplied) {
      return { ...base, value: "–", sub: "no supply", description: "No supply", faded: true };
    }
    const prefix = live?.partial ? "≥" : live?.measured ? "" : "≈";
    const current = live?.amps;
    const loss = live?.loss;
    const common = {
      size: current ?? 0,
      top: current === undefined ? undefined : `${prefix}${amps(current)}`,
      under: loss === undefined ? undefined : `${isCableGuess(node) ? "≈" : live!.partial ? "≥" : ""}${lossWatts(loss)}`,
      bottom,
      flow:
        flow === undefined || current === undefined
          ? undefined
          : Math.sign(flow) * current * (node.source ? -1 : 1),
      faded: live?.stale,
    };
    const old = live?.stale ? ", old reading" : "";

    if (isGrid || node.source) {
      if (flow === undefined) {
        return { ...base, value: "–", sub: "no reading", description: "No reading" };
      }
      const word = flowWord(node, flow);
      const value = `${prefix}${watts(flow)}`;
      return {
        ...common,
        value,
        sub: word,
        ratio: live!.ratio,
        status: live!.ratio === undefined ? "flow" : live!.status,
        description: `${word}, ${value}${old}`,
      };
    }
    if (load === undefined) {
      return { ...base, ...common, status: "none", value: "–", sub: "no reading", description: "No reading" };
    }
    const value = `${prefix}${watts(load)}`;
    const sub = live!.settling ? "updating" : "used";
    return {
      ...common,
      value,
      sub,
      ratio: live!.ratio,
      status: live!.ratio === undefined ? "flow" : live!.status,
      description: `${value} ${sub}, ${LOAD_STATUS_TEXT[live!.status]}${old}`,
    };
  }

  /** Why no voltage is shown, for a node without one */
  private _noVoltage(node: TreeNode): { short: string; text: string } {
    const live = this._live?.nodes.get(node.id);
    if (live?.voltage === "dead") return { short: "no voltage", text: "No voltage here" };
    if (live && !live.supplied) return { short: "no supply", text: "No supply while the grid is off" };
    if (live?.voltage === "missing") {
      return { short: "no reading", text: "The voltage sensor does not report" };
    }
    if (this._unprobed.has(node.id)) {
      return { short: "no reading", text: "Voltage not confirmed here or beyond" };
    }
    return { short: "unknown", text: "Not enough readings or cable data to estimate the voltage" };
  }

  private _voltageView(node: TreeNode): NodeView {
    const bottom = linkText(node);
    const base = { status: "none", size: 0, bottom } as const;
    if (!node.config) {
      const nominal = this._config!.supply.voltage ?? 230;
      if (this._live?.gridOff) {
        return { ...base, ...this._gridOffView() };
      }
      const supply = this._voltages?.supply;
      return supply !== undefined
        ? { ...base, value: `≈${supply.toFixed(1)}`, sub: "volts", status: "flow", description: `estimated ${volts(supply)}` }
        : { ...base, value: `${nominal} V`, sub: "nominal", description: `Nominal voltage ${nominal} V` };
    }
    const at = this._voltages?.nodes.get(node.id);
    const live = this._live?.nodes.get(node.id);
    const link = {
      size: Math.abs(at?.linkDrop ?? 0),
      top: node.linkLoop === 0 || at?.linkDrop === undefined ? undefined : `${at.isGuess ? "≈" : ""}${signed(-at.linkDrop)} V`,
      bottom,
      unprobed: at?.linkDrop === undefined && this._unprobed.has(node.id),
    };
    if (at?.volts === undefined) {
      const { short, text } = this._noVoltage(node);
      return { ...base, ...link, value: "–", sub: short, description: text, faded: live?.supplied === false };
    }
    const isOrigin = this._isOrigin(node);
    const percent =
      isOrigin || at.dropShare === undefined ? undefined : `${at.isDropGuess ? "≈" : ""}${signed(-at.dropShare * 100)}%`;
    const value = `${at.isMeasured ? "" : "≈"}${at.volts.toFixed(1)}`;
    return {
      ...link,
      value,
      sub: percent ?? "volts",
      ratio: isOrigin ? undefined : at.ratio,
      status: isOrigin || at.ratio === undefined ? "flow" : at.status,
      badge: at.isMeasured ? "M" : undefined,
      description: [
        `${at.isMeasured ? "measured" : "estimated"} ${volts(at.volts)}`,
        live?.correction && `corrected by ${signed(live.correction)} V`,
        percent && `${percent} from ${this._originName(node)}`,
        !isOrigin && at.ratio !== undefined && DROP_STATUS_TEXT[at.status],
        live?.stale && "old reading",
      ]
        .filter(Boolean)
        .join(", "),
      faded: live?.stale,
    };
  }

  /** With the grid off, nothing flows in the supply cable */
  private _isOrigin(node: TreeNode): boolean {
    return (
      this._tree!.children.some((top) => top.id === node.id) &&
      (node.linkLoop === 0 || !!this._live?.gridOff)
    );
  }

  /** Where drop is measured from: the consumer unit, or the supply if it has its own cable */
  private _originName(node: TreeNode): string {
    const placed = this._layout!.nodes.find((n) => n.node.id === node.id);
    const top = [...upstreamOf(placed)].find((n) => n.parent?.node === this._tree);
    return top && this._isOrigin(top.node) ? top.node.name : this._tree!.name;
  }

  getCardSize(): number {
    return Math.ceil((this._layout?.height ?? 200) / 50) + 1;
  }

  getGridOptions() {
    return { columns: "full", min_columns: 6 };
  }

  private _select(id: string): void {
    this._selected = this._selected === id ? undefined : id;
  }

  private _onKey(event: KeyboardEvent, id: string): void {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      this._select(id);
    }
  }

  render() {
    if (this._message) {
      return html`<ha-card .header=${this._reference?.title}>
        <p class="message" role="status">${this._message}</p>
      </ha-card>`;
    }
    if (!this._config || !this._layout || !this._tree) return nothing;
    const { nodes, width, height } = this._layout;
    const placed = nodes.find((n) => n.node.id === this._selected);
    const selected = placed?.node;
    const route = this._route(placed);
    // Where routes overlap, a click selects the circuit that turns off first.
    const reach = ({ link }: PlacedNode) =>
      link ? Math.abs(link.from.y - link.to.y) : 0;
    const byReach = [...nodes].sort((a, b) => reach(b) - reach(a));
    const order = (n: PlacedNode) => DRAW_ORDER[this._viewOf(n).status];
    const links = [...nodes].sort((a, b) => order(a) - order(b));
    const disagreeing = nodes.filter((n) => this._words(n.node).discrepancies?.length);
    return html`
      <ha-card .header=${this._config.title}>
        ${this._renderSelector()}
        ${
          this._view === "impedance"
            ? html`<p class="notice">
                Zs: line-earth (L-E) loop impedance at each point, in Ω. At the supply it is Ze.
              </p>`
            : nothing
        }
        ${
          this._entities.length === 0 && this._view !== "impedance"
            ? html`<p class="notice" role="status">${this._noSensors()}</p>`
            : nothing
        }
        ${
          this._live?.gridOff
            ? html`<p class="notice" role="status">
                ${this._config.supply.off_grid ? "No grid connection." : "Grid disconnected."}
                ${this._view === "impedance" ? this._islandNotice() : nothing}
              </p>`
            : nothing
        }
        ${
          this._voltages?.assumed.length
            ? html`<p class="notice" role="status">
                No voltage reading at ${this._voltages.assumed.map((n) => n.name).join(" or ")},
                so a supply of ${this._config.supply.voltage ?? 230} V is assumed.
              </p>`
            : nothing
        }
        ${
          disagreeing.length > 0
            ? html`<p class="notice" role="status">
                Some values entered for ${disagreeing.map((n) => n.node.name).join(" and ")} do not
                usually go together. Select ${disagreeing.length > 1 ? "one" : "it"} for details.
              </p>`
            : nothing
        }
        <div class="scroll">
          <svg
            viewBox="0 0 ${width} ${height}"
            style="min-width:${width * 0.8}px;max-width:${width * 1.4}px"
            role="group"
            aria-label="Circuit tree: ${VIEW_NAMES[this._view]}"
          >
            ${links.filter((n) => !route.has(n)).map((n) => this._renderLink(n))}
            ${[...route].map((n) => this._renderHighlight(n))}
            ${links.filter((n) => route.has(n)).map((n) => this._renderLink(n, true))}
            ${byReach.map((n) => this._renderLinkTarget(n))}
            ${nodes.map((n) => this._renderNode(n))}
          </svg>
        </div>
        ${
          nodes.some((n) => n.node.config?.cable?.ring)
            ? html`<div class="note">
                <svg viewBox="0 0 24 8" aria-hidden="true">
                  <path class="link none" stroke-width="2" d="M0,1.5 H24 M0,6.5 H24"></path>
                </svg>
                Double line: ring final, with the cable running out and back
              </div>`
            : nothing
        }
        ${
          !selected
            ? nothing
            : this._view === "load"
              ? this._renderLoadDetails(selected, route)
              : this._view === "voltage"
              ? this._renderVoltageDetails(selected, [...upstreamOf(placed)].reverse())
              : this._voltageFault(selected) || this._unknownZs(selected)
                ? this._renderFaultDetails(selected)
                : this._live?.gridOff
                ? this._renderIslandDetails(selected)
                : this._renderDetails(selected, [...upstreamOf(placed)].reverse())
        }
        ${selected ? this._renderResistance(selected) : nothing}
        ${selected ? this._renderWords(selected) : nothing}
      </ha-card>
    `;
  }

  /** What the integration says about a node */
  private _words(node: TreeNode) {
    return node.config ?? this._config!.supply;
  }

  /** The live estimate from load steps. It says nothing about the earth path. */
  private _renderResistance(node: TreeNode) {
    const info = this._words(node).resistance;
    if (!info) return nothing;
    const { ends, value, entity, rows } = resistanceText(info, this.hass?.states ?? {}, Date.now());
    return html`<div class="details">
      <h4>Line and neutral (L-N) resistance, live estimate</h4>
      ${
        value
          ? html`<dl><div>
              <dt>${ends}</dt>
              <dd><button
                type="button"
                class="history"
                title="Show its history. ± covers scatter only, not the accuracy of the sensors or temperature."
                aria-label="${value}. Show its history"
                @click=${() => this._showHistory(entity!)}
              >${value}</button></dd>
            </div></dl>`
          : ends
            ? this._renderRows([[ends, "–"]])
            : nothing
      }
      ${this._renderRows(rows)}
      <p>
        Measured from voltage drop under load. Zs (L-E) is different: it uses the earth wire, which
        this cannot check. Not a substitute for inspection and testing.
      </p>
    </div>`;
  }

  /** Home Assistant's own dialog for an entity */
  private _showHistory(entityId: string): void {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }),
    );
  }

  private _renderWords(node: TreeNode) {
    const { notes = [], discrepancies = [] } = this._words(node);
    const list = (title: string, items: string[]) =>
      items.length > 0
        ? html`<h4>${title}</h4><ul>${items.map((text) => html`<li>${linked(text)}</li>`)}</ul>`
        : nothing;
    if (notes.length + discrepancies.length === 0) return nothing;
    return html`<div class="details words">
      ${list("Entered values that do not usually go together", discrepancies)}
      ${list("Guesses and gaps", notes)}
      <p>
        Guesses are not recommendations. A qualified electrician should decide on any work. The
        <a href=${SOURCES_URL} target="_blank" rel="noreferrer">published figures</a> used do not
        replace BS 7671.
      </p>
    </div>`;
  }

  private _viewOf({ node }: PlacedNode): NodeView {
    return this._views.get(node.id)!;
  }

  /** Links to highlight: back to the grid, or to every source now supplying */
  private _route(placed?: PlacedNode): Set<PlacedNode> {
    if (!placed || !this._live) return upstreamOf(placed);
    if (this._view !== "load" && !this._live.gridOff) return upstreamOf(placed);
    if (this._view === "voltage") {
      return new Set([...upstreamOf(placed)].filter((n) => n.parent && n.parent.node !== this._tree));
    }
    const ids =
      this._view === "load"
        ? feedingLinks(this._tree!, placed.node.id, this._live)
        : new Set(this._island.get(placed.node.id)?.route.map((s) => s.link));
    return new Set(this._layout!.nodes.filter((n) => ids.has(n.node.id)));
  }

  private _islandNotice(): string {
    const sources = [...new Set([...this._island.values()].map((r) => r.source))];
    if (sources.length === 0) return "No source is set to provide backup.";
    const names = sources.map((s) => s.name).join(" and ");
    return `Zs is worked out from ${names} and is not compared with a limit.`;
  }

  /** Why the Load and Voltage views are empty */
  private _noSensors(): string {
    const needed = this._view === "load" ? "power or current" : "voltage";
    const where = this._reference
      ? `Change an item in the settings of the Circuit Impedance integration to add ${needed} sensors.`
      : `Add ${needed} sensors to this card's options.`;
    return `This view needs live readings, and no sensors are set. ${where}`;
  }

  private _renderSelector() {
    return html`
      <div class="views" role="group" aria-label="View">
        ${(Object.keys(VIEW_NAMES) as View[]).map(
          (view) => html`<button
            type="button"
            aria-pressed=${this._view === view ? "true" : "false"}
            @click=${() => (this._view = view)}
          >
            ${VIEW_NAMES[view]}
          </button>`,
        )}
      </div>
    `;
  }

  /** Stroke width of a link, and how far each leg of a ring sits from its centre */
  private _linkSize(placed: PlacedNode): { width: number; offset: number } {
    const width = linkWidth(this._viewOf(placed).size, this._maxLink);
    if (!placed.node.config?.cable?.ring) return { width, offset: 0 };
    const leg = Math.max(1.5, width / 2);
    return { width: leg, offset: leg / 2 + 1.5 };
  }

  /** Thin outline along a link on the selected route */
  private _renderHighlight(placed: PlacedNode) {
    const { link } = placed;
    if (!link) return nothing;
    const { width, offset } = this._linkSize(placed);
    return svg`<path
      class="highlight"
      stroke-width=${width + 2 * offset + 5}
      d=${routePath(link.from, link.to, link.bend)}
    ></path>`;
  }

  private _renderLink(placed: PlacedNode, isOnRoute = false) {
    const { link } = placed;
    if (!link) return nothing;
    // The link from the supply belongs to the circuit, which may still be fed.
    const isOff = this._live?.gridOff && placed.parent?.node === this._tree;
    const view: NodeView = isOff
      ? { ...this._viewOf(placed), status: "none", top: undefined, under: undefined, flow: 0, faded: true }
      : this._viewOf(placed);
    const linkStatus = view.unprobed ? "none unprobed" : view.status;
    const { width, offset } = this._linkSize(placed);
    const labelX = (link.label.start + link.label.end) / 2;
    const { y } = link.label;
    // A ring final has two legs. Nodes are drawn on top and hide the ends.
    const offsets = offset ? [-offset, offset] : [0];
    const flow = (view.flow ?? 0) * link.direction;
    const seconds = DOT_STEP / Math.abs(flow) / 3;
    const step = DOT_SECONDS.find((s) => s >= seconds) ?? DOT_SECONDS[DOT_SECONDS.length - 1];
    return svg`
      <g class=${view.faded ? "faded" : ""}>
        ${offsets.map((o) => {
          const d = routePath(link.from, link.to, link.bend, o);
          return svg`
            <path class="link ${linkStatus}" stroke-width=${width} d=${d}></path>
            ${
              Math.abs(flow) < 0.05
                ? nothing
                : svg`<path
                    class="dots ${view.status} ${flow < 0 ? "back" : ""}"
                    stroke-width=${width + 4}
                    style="animation-duration:${step}s"
                    d=${d}
                  ></path>`
            }
          `;
        })}
        ${view.top ? svg`<text class="label strong" x=${labelX} y=${y - 11}>${view.top}</text>` : nothing}
        ${view.under ? svg`<text class="label strong" x=${labelX} y=${y + 19}>${view.under}</text>` : nothing}
        ${
          !isOff && !view.unprobed && !hasLinkData(placed.node) && !(isOnRoute && view.bottom)
            ? svg`<text class="label" x=${labelX} y=${y + 19}>${placed.node.config?.known ? "cable part known" : "no cable data"}</text>`
            : nothing
        }
        ${isOnRoute && view.bottom ? svg`<text class="label" x=${labelX} y=${y + (view.under ? 33 : 19)}>${view.bottom}</text>` : nothing}
      </g>
    `;
  }

  /**
   * Invisible click area over a link and its labels. It selects the node the
   * link feeds. Keyboard users reach the same details through the node.
   */
  private _renderLinkTarget(placed: PlacedNode) {
    const { node, parent, link } = placed;
    if (!parent || !link) return nothing;
    const { width, offset } = this._linkSize(placed);
    const { start, end, y } = link.label;
    const ring = node.config?.cable?.ring ? ", ring final (two cable legs)" : "";
    const d = routePath(link.from, link.to, link.bend);
    const { top, under, bottom, unprobed } = this._viewOf(placed);
    const guess = guessText(node.config?.guess, node.config?.inferred);
    const what =
      this._view === "load"
        ? (top ?? "no reading")
        : this._view === "voltage"
          ? (top ?? (node.linkLoop === 0 ? "no cable data" : "voltage drop unknown"))
        : unprobed
          ? "no voltage reading at the far end, so Zs (L-E) is not shown"
          : hasLinkData(node)
            ? `adds ${node.config?.guess ? "≈" : ""}${ohms(node.linkHot)}`
            : "no complete cable data";
    return svg`
      <g class="target" aria-hidden="true" @click=${() => this._select(node.id)}>
        <title>${parent.node.name} to ${node.name}: ${what}${under ? `, ${under} lost in the cable` : ""}${bottom ? `, ${bottom}` : ""}${ring}${guess ? `. ${guess}` : ""}</title>
        <path class="hover" stroke-width=${width + 2 * offset + 5} d=${d}></path>
        <path class="hit" stroke-width="16" d=${d}></path>
        <rect class="hit" x=${start + 8} y=${y - 25} width=${Math.max(0, end - start - 8)} height="62"></rect>
      </g>
    `;
  }

  private _renderBadge(x: number, y: number, kind: string, text: string, tooltip?: string) {
    return svg`<g>
      ${tooltip ? svg`<title>${tooltip}</title>` : nothing}
      <circle class="badge ${kind}" cx=${x} cy=${y} r="9"></circle>
      <text class="badge-text" x=${x} y=${y + 4}>${text}</text>
    </g>`;
  }

  private _renderNode(placed: PlacedNode) {
    const { node, x, y } = placed;
    const view = this._viewOf(placed);
    const label = [`${node.name}, ${view.description}`, view.guess].filter(Boolean).join(". ");
    const mark = STATUS_MARK[view.status];
    const offset = RADIUS * 0.75;
    const isSelected = node.id === this._selected;
    return svg`
      <g
        class="node ${view.status} ${isSelected ? "selected" : ""} ${view.faded ? "faded" : ""}"
        role="button"
        tabindex="0"
        aria-label=${label}
        aria-pressed=${isSelected ? "true" : "false"}
        @click=${() => this._select(node.id)}
        @keydown=${(e: KeyboardEvent) => this._onKey(e, node.id)}
      >
        <title>${label}</title>
        <circle class="ring ${view.ratio === undefined ? "" : "track"}" cx=${x} cy=${y} r=${RADIUS}></circle>
        ${
          view.ratio === undefined
            ? nothing
            : svg`<circle
                class="ring arc"
                cx=${x}
                cy=${y}
                r=${RADIUS}
                pathLength="100"
                stroke-dasharray="${Math.min(100, view.ratio * 100)} 100"
                transform="rotate(-90 ${x} ${y})"
              ></circle>`
        }
        <text class="value ${view.value.length > 5 ? "long" : ""}" x=${x} y=${view.sub ? y + 1 : y + 5}>${view.value}</text>
        ${view.sub ? svg`<text class="percent ${view.sub.length > 8 ? "small" : ""}" x=${x} y=${y + (view.sub.length > 8 ? 12 : 14)}>${view.sub}</text>` : nothing}
        ${view.badge ? this._renderBadge(x - offset, y - offset, "measured", view.badge) : nothing}
        ${mark ? this._renderBadge(x + offset, y - offset, "status", mark) : nothing}
        ${view.guess ? this._renderBadge(x + offset + 4, y + offset + 3, "guess", "?", view.guess) : nothing}
        <text class="name" x=${x} y=${y + RADIUS + 19}>${truncate(node.name, 24)}</text>
      </g>
    `;
  }

  private _renderLoadDetails(node: TreeNode, route: Set<PlacedNode>) {
    const live: LiveNode | undefined = this._live?.nodes.get(node.id);
    const rows: [string, string][] = [];
    const isGridOff = !node.config && this._live?.gridOff;
    const isCircuit = node.config && !node.source;
    if (isGridOff) rows.push(["Status", "Disconnected"]);
    else if (live && !live.supplied) rows.push(["Status", "No supply while the grid is off"]);
    else if (live?.flow === undefined && live?.load === undefined) {
      rows.push(["Status", "No reading"]);
    } else {
      const prefix = live.partial ? "At least " : "";
      if (live.settling) rows.push(["Status", "Updating: readings do not agree yet"]);
      else if (live.ratio !== undefined) rows.push(["Status", LOAD_STATUS_TEXT[live.status]]);
      if (live.flow !== undefined) {
        const word = isCircuit
          ? live.flow < 0
            ? " (feeding back)"
            : ""
          : ` (${flowWord(node, live.flow)})`;
        rows.push(["Power in its cable", `${prefix}${watts(live.flow)}${word}`]);
      }
      if (node.sources.length > 0 && live.load !== undefined) {
        rows.push(["Total used here and below", `${prefix}${watts(live.load)}`]);
      }
      if (live.amps !== undefined) rows.push(["Current", `${prefix}${amps(live.amps)}`]);
      if (live.loss !== undefined) {
        const guess = isCableGuess(node) ? "≈" : prefix;
        rows.push(["Lost as heat in its cable, estimated", `${guess}${lossWatts(live.loss)}`]);
        if (isCableGuess(node)) rows.push(["Cable loss rests on a guess for", node.name]);
      }
      if (live.ratio !== undefined) {
        rows.push([
          `Share of breaker rating (${node.protectionLabel})`,
          `${Math.round(live.ratio * 100)}%`,
        ]);
      }
      if (live.remainder !== undefined) {
        rows.push(["Used here or not metered", watts(live.remainder)]);
      }
      rows.push([
        "From",
        live.measured
          ? "Sensor"
          : live.partial
            ? "Circuits below, some without a reading"
            : "Sum of the circuits below",
      ]);
    }
    if (live?.volts !== undefined) {
      rows.push(["Voltage, measured", volts(live.volts)], ...correctionRow(live));
    }
    if (live?.updated !== undefined && !isGridOff) {
      rows.push([
        live.stale ? "Last change (old reading)" : "Last change",
        age((Date.now() - live.updated) / 1000),
      ]);
    }
    rows.push(...supplyRows(node));

    // Circuits that feed back also appear on the route, but are not sources.
    const suppliers = [...route]
      .filter((n) => n.node.source || n.parent?.node === this._tree)
      .map((n) => (n.node.source ? n.node : this._tree!))
      .filter((n) => n.id !== node.id);
    return html`
      <div class="details">
        <h3>${node.name}</h3>
        ${this._renderRows(rows)}
        ${
          isCircuit && live?.supplied && suppliers.length > 0
            ? html`<h4>Supplying now</h4>
                ${this._renderRows(
                  suppliers.map((s) => [s.name, this._views.get(s.id)?.value ?? "–"]),
                )}`
            : nothing
        }
        ${
          isCircuit && suppliers.length > 1
            ? html`<p>Power from several sources mixes, so it cannot be traced to one of them.</p>`
            : nothing
        }
      </div>
    `;
  }

  private _renderVoltageDetails(node: TreeNode, route: PlacedNode[]) {
    if (!node.config) {
      const supply = this._voltages?.supply;
      const text = this._live?.gridOff ? "Disconnected" : "Not measured here";
      return html`<div class="details">
        <h3>${node.name}</h3>
        ${this._renderRows([
          ["Status", text],
          ...(supply !== undefined && !this._live?.gridOff
            ? [["Voltage, estimated", volts(supply)] as [string, string]]
            : []),
          ["Nominal voltage", `${this._config!.supply.voltage ?? 230} V`],
        ])}
      </div>`;
    }
    const at = this._voltages?.nodes.get(node.id);
    const live = this._live?.nodes.get(node.id);
    const origin = this._originName(node);
    const rows: [string, string][] = [];
    const guesses = new Set<string>();
    if (at?.volts === undefined) rows.push(["Status", this._noVoltage(node).text]);
    else {
      const isOrigin = this._isOrigin(node);
      if (!isOrigin && at.ratio !== undefined) rows.push(["Status", DROP_STATUS_TEXT[at.status]]);
      else if (!isOrigin && at.drop !== undefined && at.isDropGuess && node.dropLimit !== undefined) {
        rows.push(["Status", "Not compared with a limit, because it rests on a guess"]);
      }
      if (at.isMeasured) {
        rows.push(["Voltage, measured", volts(at.volts)], ...correctionRow(live));
      }
      // An estimate from an assumed voltage says nothing about a reading.
      const parent = this._voltages!.nodes.get(route[route.length - 2]?.node.id ?? "");
      const isCompared = at.isMeasured && at.estimate !== undefined && parent?.anchored;
      if (!at.isMeasured || isCompared) for (const name of at.estimateGuesses) guesses.add(name);
      const mark = at.estimateGuesses.length > 0 ? "≈ " : "";
      if (!at.isMeasured) rows.push(["Voltage, estimated", `${mark}${volts(at.volts)}`]);
      else if (isCompared) {
        rows.push(
          ["Voltage, estimated", `${mark}${volts(at.estimate!)}`],
          ["Measured vs estimated", `${mark}${signed(at.volts - at.estimate!)} V`],
        );
      }
      if (!isOrigin && at.drop !== undefined) {
        for (const name of at.dropGuesses) guesses.add(name);
        rows.push([
          `Change from ${origin}`,
          `${at.isDropGuess ? "≈ " : ""}${signed(-at.drop)} V (${signed(-at.dropShare! * 100)}%)`,
        ]);
      }
      if (!isOrigin && node.dropLimit !== undefined) {
        rows.push([
          `Maximum drop (${node.dropLimit < 0.05 ? "lighting" : "not lighting"})`,
          `${Math.round(node.dropLimit * 100)}%`,
        ]);
      }
    }
    if (guesses.size > 0) {
      rows.push(["Estimates here rest on guesses for", [...guesses].join(", ")]);
    }
    if (live?.amps !== undefined && live.supplied) {
      rows.push(["Current in its cable", `${live.partial ? "At least " : ""}${amps(live.amps)}`]);
    }
    rows.push(...supplyRows(node));
    if (node.linkLoop) {
      rows.push([
        "Line and neutral resistance of its cable, from cable data",
        `${isCableGuess(node) ? "≈" : ""}${ohms(node.linkLoop)}`,
      ]);
    }
    if (live?.updated !== undefined) {
      rows.push([
        live.stale ? "Last change (old reading)" : "Last change",
        age((Date.now() - live.updated) / 1000),
      ]);
    }
    const steps = route.slice(1).map(({ node: step }) => {
      const v = this._voltages?.nodes.get(step.id);
      return {
        name: step.name,
        cable: cableText(step.config),
        adds:
          step.linkLoop === 0
            ? "–"
            : v?.linkDrop === undefined
              ? "Unknown"
              : `${v.isGuess ? "≈" : ""}${signed(-v.linkDrop)} V`,
        total: v?.volts === undefined ? "–" : `${v.isMeasured ? "" : "≈"}${volts(v.volts)}`,
      };
    });
    return html`
      <div class="details">
        <h3>${node.name}</h3>
        ${this._renderRows(rows)}
        ${this._renderSteps("Route from the supply", steps, ["Change", "Voltage"])}
        <p>≈ marks an estimate from current and cable data. Not a substitute for inspection and testing.</p>
      </div>
    `;
  }

  private _renderRows(rows: [string, string][]) {
    return html`<dl>
      ${rows.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}
    </dl>`;
  }

  private _renderFaultDetails(node: TreeNode) {
    const reason = this._voltageFault(node) ?? this._unknownZs(node)!;
    const rows: [string, string][] = [["Status", reason.text]];
    rows.push(...supplyRows(node));
    return html`<div class="details">
      <h3>${node.name}</h3>
      ${this._renderRows(rows)}
    </div>`;
  }

  private _renderIslandDetails(node: TreeNode) {
    const result = this._island.get(node.id);
    if (!result) {
      const text = node.config ? "No backup supply" : "Disconnected";
      return html`<div class="details">
        <h3>${node.name}</h3>
        ${this._renderRows([["Status", text]])}
      </div>`;
    }
    const { source, zs, missing } = result;
    const prefix = prefixOf(result.isGuess, missing);
    const rows: [string, string][] = [
      [`Calculated Zs (L-E) from ${source.name}`, `${prefix}${ohms(zs)}`],
      ["Status", "Not compared with a limit"],
      ...(missing.length > 0
        ? [["Left out, because it is not known", missing.join(", ")] as [string, string]]
        : []),
      ...supplyRows(node),
    ];
    let running = 0;
    let isGuess = false;
    const left: string[] = [];
    return html`
      <div class="details">
        <h3>${node.name}</h3>
        ${this._renderRows(rows)}
        ${this._renderSteps(
          `Route from ${source.name}, estimated at operating temperature`,
          result.route.map((step, i) => {
            running += step.adds;
            isGuess ||= step.isGuess;
            if (step.missing) left.push(step.missing);
            return {
              name: step.node.name,
              adds: step.missing
                ? "Unknown"
                : i === 0
                  ? "Source"
                  : step.adds > 0
                    ? `${step.isGuess ? "≈" : ""}+${ohms(step.adds)}`
                    : "–",
              total: `${prefixOf(isGuess, left)}${ohms(running)}`,
            };
          }),
        )}
        <p>Estimate only, for running without the grid. Test results taken on the grid are not used. Not a substitute for inspection and testing.</p>
      </div>
    `;
  }

  /** What each step from the supply adds to the selected node's Zs */
  private _renderRoute(route: PlacedNode[]) {
    return this._renderSteps(
      "Route from the supply, estimated at operating temperature",
      route.map(({ node }) => ({
        name: node.name,
        cable: cableText(node.config),
        adds: !node.config
          ? node.zeKnown ? "Ze" : "Ze unknown"
          : node.isMissing ? "Unknown" : (this._added(node) ?? "–"),
        total: !node.config && !node.zeKnown ? "–" : `${zsPrefix(node)}${ohms(node.zsHot)}`,
      })),
    );
  }

  private _renderSteps(
    caption: string,
    steps: { name: string; cable?: string; adds: string; total: string }[],
    [adds, total] = ["Adds", "Zs (L-E)"],
  ) {
    return html`
      <table>
        <caption>${caption}</caption>
        <thead>
          <tr><th>Point</th><th>${adds}</th><th>${total}</th></tr>
        </thead>
        <tbody>
          ${steps.map(
            ({ name, cable, adds, total }) => html`<tr>
              <td>${name}${cable ? html`<small>${cable}</small>` : nothing}</td>
              <td>${adds}</td>
              <td>${total}</td>
            </tr>`,
          )}
        </tbody>
      </table>
    `;
  }

  private _renderDetails(node: TreeNode, route: PlacedNode[]) {
    const isSupply = !node.config;
    const prefix = zsPrefix(node);
    const what = node.zeKnown ? "Calculated Zs (L-E)" : "Added by the cables";
    const rows: [string, string][] = isSupply
      ? [["Ze (L-E)", `${prefix}${ohms(node.zsHot)}`]]
      : [
          ["Status", zsStatus(node)],
          [`${what}, operating temperature`, `${prefix}${ohms(node.zsHot)}`],
          [`${what}, 20 °C`, `${prefix}${ohms(node.zsCold)}`],
        ];
    const guessed = node.guesses.map((g) => g.name).join(", ");
    if (!isSupply && guessed) rows.push(["Calculated Zs rests on guesses for", guessed]);
    if (node.missing.length > 0) {
      rows.push(["Left out, because the cable is not known", node.missing.join(", ")]);
    }
    if (node.measured !== undefined) {
      const difference = node.measured - node.zsCold;
      const sign = difference < 0 ? "−" : "+";
      const date = node.config?.measured?.date;
      rows.push([date ? `Measured Zs (L-E), ${date}` : "Measured Zs (L-E)", ohms(node.measured)]);
      // A guess may come from this very test, so comparing them means nothing.
      if (!prefix && node.zeKnown) {
        rows.push(["Measured vs calculated at 20 °C", `${sign}${ohms(Math.abs(difference))}`]);
      }
    }
    if (node.limit !== undefined) {
      rows.push([`Maximum Zs (L-E), ${node.protectionLabel}`, ohms(node.limit)]);
      if (node.measured !== undefined) {
        rows.push([
          "Maximum measured Zs (L-E), 80%",
          ohms(node.limit * MEASURED_LIMIT_FACTOR),
        ]);
      }
    }
    rows.push(...supplyRows(node));
    if (cableText(node.config)) {
      if (node.config?.cable?.ring) {
        rows.push(["Circuit type", "Ring final (two cable legs)"]);
      }
      if (!node.isMissing) {
        rows.push(["R1+R2, 20 °C", `${node.config?.guess ? "≈" : ""}${ohms(node.linkCold)}`]);
      }
    }
    return html`
      <div class="details">
        <h3>${node.name}</h3>
        ${this._renderRows(rows)}
        ${isSupply ? nothing : this._renderRoute(route)}
        ${isSupply ? nothing : html`<p>Estimate only. Not a substitute for inspection and testing.</p>`}
      </div>
    `;
  }

  static styles = css`
    .scroll {
      overflow-x: auto;
      padding: 8px;
    }
    .scroll svg {
      display: block;
      width: 100%;
      margin: 0 auto;
    }
    .ok {
      --status: var(--success-color, #43a047);
    }
    .warn {
      --status: var(--warning-color, #ffa600);
    }
    .over {
      --status: var(--error-color, #db4437);
    }
    .none {
      --status: var(--secondary-text-color, #666);
    }
    .flow {
      --status: var(--primary-color, #03a9f4);
    }
    .faded .link,
    .faded .dots,
    .faded text,
    .faded .ring,
    .faded .badge {
      opacity: 0.45;
    }
    .faded .ring {
      opacity: 1;
      stroke-opacity: 0.45;
    }
    .views {
      display: flex;
      justify-content: flex-end;
      gap: 6px;
      padding: 8px 16px 0;
    }
    .views button {
      padding: 5px 14px;
      font: inherit;
      font-size: 13px;
      color: var(--secondary-text-color, #666);
      background: none;
      border: 1px solid var(--divider-color, #ddd);
      border-radius: 16px;
      cursor: pointer;
    }
    .views button[aria-pressed="true"] {
      font-weight: 600;
      color: var(--primary-text-color, #212121);
      border: 2px solid var(--primary-color, #03a9f4);
      padding: 4px 13px;
    }
    .message {
      margin: 0;
      padding: 16px;
    }
    .words ul {
      margin: 0;
      padding-left: 20px;
      font-size: 14px;
    }
    a {
      color: var(--primary-color, #03a9f4);
    }
    .notice {
      margin: 8px 16px 0;
      padding: 8px 12px;
      font-size: 14px;
      border-left: 4px solid var(--warning-color, #ffa600);
    }
    .dots {
      fill: none;
      stroke: var(--status);
      stroke-linecap: round;
      stroke-dasharray: 0.1 23.9;
      animation: flow linear infinite;
    }
    .dots.back {
      animation-direction: reverse;
    }
    @keyframes flow {
      from {
        stroke-dashoffset: 24;
      }
      to {
        stroke-dashoffset: 0;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .dots {
        animation: none;
      }
    }
    .link {
      fill: none;
      stroke: var(--status);
      stroke-linejoin: round;
    }
    .target {
      cursor: pointer;
    }
    .hit {
      fill: transparent;
      stroke: transparent;
    }
    path.hit {
      fill: none;
      pointer-events: stroke;
    }
    rect.hit {
      stroke: none;
    }
    .hover {
      fill: none;
      stroke: transparent;
    }
    .target:hover .hover {
      stroke: var(--primary-color, #03a9f4);
      stroke-opacity: 0.35;
    }
    .highlight {
      fill: none;
      stroke: color-mix(
        in srgb,
        var(--primary-color, #03a9f4) 50%,
        var(--card-background-color, #fff)
      );
    }
    .unprobed {
      stroke-dasharray: 5 5;
    }
    .node {
      cursor: pointer;
      outline: none;
    }
    .ring {
      fill: var(--card-background-color, #fff);
      stroke: var(--status);
      stroke-width: 4;
    }
    .track {
      stroke: var(--divider-color, #ddd);
    }
    .arc {
      fill: none;
    }
    .node:hover .ring,
    .node:focus-visible .ring,
    .node.selected .ring {
      stroke-width: 6;
    }
    .badge {
      fill: var(--card-background-color, #fff);
      stroke: var(--status);
      stroke-width: 2;
    }
    .badge.guess {
      stroke: var(--secondary-text-color, #666);
    }
    .badge.measured {
      stroke: var(--primary-color, #03a9f4);
    }
    text {
      font-family: inherit;
      font-size: 11px;
      text-anchor: middle;
      fill: var(--secondary-text-color, #666);
    }
    .value {
      font-size: 15px;
      font-weight: 600;
    }
    .percent.small {
      font-size: 9px;
    }
    .value.long {
      font-size: 13px;
    }
    .badge-text {
      font-weight: 700;
    }
    .value,
    .name,
    .badge-text,
    .strong {
      fill: var(--primary-text-color, #212121);
    }
    .name {
      font-size: 13px;
    }
    .label,
    .name {
      paint-order: stroke;
      stroke: var(--card-background-color, #fff);
      stroke-width: 4px;
    }
    .note {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 0 16px 12px;
      font-size: 12px;
      color: var(--secondary-text-color, #666);
    }
    .note svg {
      flex: none;
      width: 24px;
      height: 8px;
    }
    .details {
      padding: 12px 16px 16px;
      border-top: 1px solid var(--divider-color, #ddd);
    }
    h3 {
      margin: 0 0 8px;
      font-size: 16px;
      font-weight: 500;
    }
    h4 {
      margin: 12px 0 4px;
      font-size: 14px;
      font-weight: 500;
    }
    dl {
      margin: 0;
    }
    dl > div {
      display: flex;
      justify-content: space-between;
      gap: 16px;
      padding: 3px 0;
    }
    table {
      width: 100%;
      margin-top: 12px;
      border-collapse: collapse;
    }
    caption {
      padding-bottom: 4px;
      font-weight: 500;
      text-align: left;
    }
    th,
    td {
      padding: 4px 0 4px 16px;
      border-top: 1px solid var(--divider-color, #ddd);
      text-align: right;
      vertical-align: top;
      white-space: nowrap;
    }
    th:first-child,
    td:first-child {
      padding-left: 0;
      text-align: left;
      white-space: normal;
    }
    th {
      font-weight: 400;
    }
    tbody tr:last-child {
      font-weight: 600;
    }
    small {
      display: block;
      font-weight: 400;
    }
    th,
    small,
    dt,
    .details p {
      color: var(--secondary-text-color, #666);
    }
    dd {
      margin: 0;
      text-align: right;
    }
    h4 {
      margin: 12px 0 4px;
      font-size: 1em;
      font-weight: 500;
    }
    .history {
      padding: 0;
      border: 0;
      background: none;
      color: var(--primary-color, #03a9f4);
      font: inherit;
      text-decoration: underline;
      cursor: pointer;
    }
    .details p {
      margin: 8px 0 0;
      font-size: 12px;
    }
  `;
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, CircuitImpedanceCard);
}

const registry = window as unknown as { customCards?: object[] };
registry.customCards = registry.customCards ?? [];
registry.customCards.push({
  type: CARD_TYPE,
  name: "Circuit Impedance Card",
  description: "Maps earth fault loop impedance across a tree of circuits",
  preview: true,
});
