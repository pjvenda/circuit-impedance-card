import { LitElement, css, html, nothing, svg } from "lit";
import {
  layoutTree,
  linkWidth,
  routePath,
  upstreamOf,
  type Layout,
  type PlacedNode,
} from "./layout";
import { MEASURED_LIMIT_FACTOR, buildTree } from "./model";
import type { CardConfig, NodeConfig, TreeNode } from "./types";

const CARD_TYPE = "circuit-impedance-card";
const RADIUS = 30;
/** Distance from a node's centre to where its outgoing links turn */
const BEND = RADIUS + 24;

const ohms = (value: number) => `${value.toFixed(2)} Ω`;
const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

const STATUS_TEXT = {
  ok: "Within limit",
  warn: "Close to limit",
  over: "Over limit",
  none: "No limit set",
} as const;

/** Links share a route near their parent, so the most serious is drawn last */
const DRAW_ORDER = { none: 0, ok: 1, warn: 2, over: 3 } as const;

/** Shown as a badge, so that status does not depend on colour alone */
const STATUS_MARK = { ok: "", warn: "!", over: "✕", none: "" } as const;

function cableText(config?: NodeConfig): string | undefined {
  if (config?.r1_r2 !== undefined) return "R1+R2 entered";
  const cable = config?.cable;
  if (!cable) return undefined;
  return `${cable.live}/${cable.cpc} mm² · ${cable.length} m${cable.ring ? " ring" : ""}`;
}

class CircuitImpedanceCard extends LitElement {
  static properties = {
    _config: { state: true },
    _selected: { state: true },
  };

  declare _config?: CardConfig;
  declare _selected?: string;
  private _layout?: Layout;
  private _maxLink = 0;

  /** Set by Home Assistant on every state change. Not reactive until live sensors are added. */
  hass?: unknown;

  static getStubConfig(): Omit<CardConfig, "type"> {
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

  setConfig(config: CardConfig): void {
    // Throws on invalid config; Home Assistant shows the message in an error card.
    this._layout = layoutTree(buildTree(config));
    this._maxLink = Math.max(...this._layout.nodes.map((n) => n.node.linkHot));
    this._config = config;
    this._selected = undefined;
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
    if (!this._config || !this._layout) return nothing;
    const { nodes, width, height } = this._layout;
    const placed = nodes.find((n) => n.node.id === this._selected);
    const selected = placed?.node;
    const route = upstreamOf(placed);
    // Where routes overlap, a click selects the circuit that turns off first.
    const reach = (n: PlacedNode) => Math.abs(n.y - (n.parent?.y ?? n.y));
    const byReach = [...nodes].sort((a, b) => reach(b) - reach(a));
    const links = [...nodes].sort(
      (a, b) => DRAW_ORDER[a.node.status] - DRAW_ORDER[b.node.status],
    );
    return html`
      <ha-card .header=${this._config.title}>
        <div class="scroll">
          <svg
            viewBox="0 0 ${width} ${height}"
            style="min-width:${width * 0.8}px;max-width:${width * 1.4}px"
            role="group"
            aria-label="Circuit impedance tree"
          >
            ${links.filter((n) => !route.has(n)).map((n) => this._renderLink(n))}
            ${[...route].map((n) => this._renderHighlight(n))}
            ${links.filter((n) => route.has(n)).map((n) => this._renderLink(n))}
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
        ${selected ? this._renderDetails(selected, [...route].reverse()) : nothing}
      </ha-card>
    `;
  }

  /** Stroke width of a link, and how far each leg of a ring sits from its centre */
  private _linkSize({ node }: PlacedNode): { width: number; offset: number } {
    const width = linkWidth(node.linkHot, this._maxLink);
    if (!node.config?.cable?.ring) return { width, offset: 0 };
    const leg = Math.max(1.5, width / 2);
    return { width: leg, offset: leg / 2 + 1.5 };
  }

  /** Thin outline along a link on the selected route */
  private _renderHighlight(placed: PlacedNode) {
    const { parent } = placed;
    if (!parent) return nothing;
    const { width, offset } = this._linkSize(placed);
    return svg`<path
      class="highlight"
      stroke-width=${width + 2 * offset + 5}
      d=${routePath(parent, placed, parent.x + BEND)}
    ></path>`;
  }

  private _renderLink(placed: PlacedNode) {
    const { node, x, y, parent } = placed;
    if (!parent) return nothing;
    const { width, offset } = this._linkSize(placed);
    const bend = parent.x + BEND;
    const labelX = (bend + x - RADIUS) / 2;
    const text = [
      node.config?.protection && node.protectionLabel,
      cableText(node.config),
    ]
      .filter(Boolean)
      .join(" · ");
    // A ring final has two legs. Nodes are drawn on top and hide the ends.
    const offsets = offset ? [-offset, offset] : [0];
    return svg`
      ${offsets.map(
        (o) => svg`<path
          class="link ${node.status}"
          stroke-width=${width}
          d=${routePath(parent, { x, y }, bend, o)}
        ></path>`,
      )}
      ${
        node.linkCold > 0
          ? svg`<text class="label strong" x=${labelX} y=${y - 11}>+${ohms(node.linkHot)}</text>`
          : nothing
      }
      ${text ? svg`<text class="label" x=${labelX} y=${y + 19}>${text}</text>` : nothing}
    `;
  }

  /**
   * Invisible click area over a link and its labels. It selects the node the
   * link feeds. Keyboard users reach the same details through the node.
   */
  private _renderLinkTarget(placed: PlacedNode) {
    const { node, x, y, parent } = placed;
    if (!parent) return nothing;
    const { width, offset } = this._linkSize(placed);
    const bend = parent.x + BEND;
    const d = routePath(parent, placed, bend);
    const ring = node.config?.cable?.ring ? ", ring final (two cable legs)" : "";
    return svg`
      <g class="target" aria-hidden="true" @click=${() => this._select(node.id)}>
        <title>${parent.node.name} to ${node.name}: adds ${ohms(node.linkHot)}${ring}</title>
        <path class="hover" stroke-width=${width + 2 * offset + 5} d=${d}></path>
        <path class="hit" stroke-width="16" d=${d}></path>
        <rect class="hit" x=${bend + 8} y=${y - 25} width=${x - RADIUS - bend - 8} height="50"></rect>
      </g>
    `;
  }

  private _renderBadge(x: number, y: number, kind: string, text: string) {
    return svg`
      <circle class="badge ${kind}" cx=${x} cy=${y} r="9"></circle>
      <text class="badge-text" x=${x} y=${y + 4}>${text}</text>
    `;
  }

  private _renderNode({ node, x, y }: PlacedNode) {
    const isMeasured = node.measured !== undefined;
    const value = node.measured ?? node.zsHot;
    const percent =
      node.ratio === undefined ? undefined : `${Math.round(node.ratio * 100)}%`;
    const quantity = !node.config
      ? "Ze"
      : isMeasured
        ? "measured Zs"
        : "estimated Zs";
    const label = [
      node.name,
      `${quantity} ${ohms(value)}`,
      node.config && STATUS_TEXT[node.status],
      percent && `${percent} of limit`,
    ]
      .filter(Boolean)
      .join(", ");
    const mark = STATUS_MARK[node.status];
    const offset = RADIUS * 0.75;
    return svg`
      <g
        class="node ${node.status} ${node.id === this._selected ? "selected" : ""}"
        role="button"
        tabindex="0"
        aria-label=${label}
        aria-pressed=${node.id === this._selected ? "true" : "false"}
        @click=${() => this._select(node.id)}
        @keydown=${(e: KeyboardEvent) => this._onKey(e, node.id)}
      >
        <title>${label}</title>
        <circle class="ring ${node.ratio === undefined ? "" : "track"}" cx=${x} cy=${y} r=${RADIUS}></circle>
        ${
          node.ratio === undefined
            ? nothing
            : svg`<circle
                class="ring arc"
                cx=${x}
                cy=${y}
                r=${RADIUS}
                pathLength="100"
                stroke-dasharray="${Math.min(100, node.ratio * 100)} 100"
                transform="rotate(-90 ${x} ${y})"
              ></circle>`
        }
        <text class="value" x=${x} y=${percent ? y + 1 : y + 5}>${value.toFixed(2)}</text>
        ${percent ? svg`<text class="percent" x=${x} y=${y + 15}>${percent}</text>` : nothing}
        ${isMeasured ? this._renderBadge(x - offset, y - offset, "measured", "M") : nothing}
        ${mark ? this._renderBadge(x + offset, y - offset, "status", mark) : nothing}
        <text class="name" x=${x} y=${y + RADIUS + 19}>${truncate(node.name, 24)}</text>
      </g>
    `;
  }

  /** What each step from the supply adds to the selected node's Zs */
  private _renderRoute(route: PlacedNode[]) {
    return html`
      <table>
        <caption>Route from the supply, estimated at operating temperature</caption>
        <thead>
          <tr><th>Point</th><th>Adds</th><th>Zs</th></tr>
        </thead>
        <tbody>
          ${route.map(({ node }) => {
            const cable = cableText(node.config);
            return html`<tr>
              <td>${node.name}${cable ? html`<small>${cable}</small>` : nothing}</td>
              <td>${!node.config ? "Ze" : node.linkHot > 0 ? `+${ohms(node.linkHot)}` : "–"}</td>
              <td>${ohms(node.zsHot)}</td>
            </tr>`;
          })}
        </tbody>
      </table>
    `;
  }

  private _renderDetails(node: TreeNode, route: PlacedNode[]) {
    const isSupply = !node.config;
    const rows: [string, string][] = isSupply
      ? [["Ze", ohms(node.zsHot)]]
      : [
          ["Status", STATUS_TEXT[node.status]],
          ["Calculated Zs, operating temperature", ohms(node.zsHot)],
          ["Calculated Zs, 20 °C", ohms(node.zsCold)],
        ];
    if (node.measured !== undefined) {
      const difference = node.measured - node.zsCold;
      const sign = difference < 0 ? "−" : "+";
      rows.push(
        ["Measured Zs", ohms(node.measured)],
        [
          "Measured vs calculated at 20 °C",
          `${sign}${ohms(Math.abs(difference))}`,
        ],
      );
    }
    if (node.limit !== undefined) {
      rows.push([`Maximum Zs (${node.protectionLabel})`, ohms(node.limit)]);
      if (node.measured !== undefined) {
        rows.push([
          "Maximum measured Zs (80%)",
          ohms(node.limit * MEASURED_LIMIT_FACTOR),
        ]);
      }
    }
    const cable = cableText(node.config);
    if (cable) {
      if (node.config?.cable?.ring) {
        rows.push(["Circuit type", "Ring final (two cable legs)"]);
      }
      rows.push(["Cable", cable], ["R1+R2, 20 °C", ohms(node.linkCold)]);
    }
    return html`
      <div class="details">
        <h3>${node.name}</h3>
        <dl>
          ${rows.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}
        </dl>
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
      white-space: nowrap;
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
