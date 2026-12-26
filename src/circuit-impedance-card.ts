import { LitElement, css, html, nothing, svg } from "lit";
import { layoutTree, type Layout, type PlacedNode } from "./layout";
import { MEASURED_LIMIT_FACTOR, buildTree } from "./model";
import type { CardConfig, NodeConfig, TreeNode } from "./types";

const CARD_TYPE = "circuit-impedance-card";
const RADIUS = 28;

const ohms = (value: number) => `${value.toFixed(2)} Ω`;
const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

const STATUS_TEXT = {
  ok: "Within limit",
  warn: "Close to limit",
  over: "Over limit",
  none: "No limit set",
} as const;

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
    const selected = nodes.find((n) => n.node.id === this._selected)?.node;
    return html`
      <ha-card .header=${this._config.title}>
        <div class="scroll">
          <svg
            viewBox="0 0 ${width} ${height}"
            style="min-width:${width * 0.8}px;max-width:${width * 1.4}px"
            role="group"
            aria-label="Circuit impedance tree"
          >
            ${nodes.map((n) => this._renderLink(n))}
            ${nodes.map((n) => this._renderNode(n))}
          </svg>
        </div>
        ${selected ? this._renderDetails(selected) : nothing}
      </ha-card>
    `;
  }

  private _renderLink({ node, x, y, parent }: PlacedNode) {
    if (!parent) return nothing;
    const x1 = parent.x + RADIUS;
    const x2 = x - RADIUS;
    const mid = x1 + 24;
    const size = node.config?.cable?.live ?? 2.5;
    const stroke = Math.min(8, 1.5 + Math.sqrt(size));
    const cable = cableText(node.config);
    const labelX = (mid + x2) / 2;
    return svg`
      <path class="link none" stroke-width="2" d="M${x1},${parent.y} H${mid} V${y}"></path>
      <path
        class="link ${node.status}"
        stroke-width=${stroke}
        d="M${mid},${y} H${x2}"
      ></path>
      ${
        cable
          ? svg`
            <text class="label strong" x=${labelX} y=${y - 9}>${ohms(node.linkHot)}</text>
            <text class="label" x=${labelX} y=${y + 17}>${cable}</text>`
          : nothing
      }
    `;
  }

  private _renderNode({ node, x, y }: PlacedNode) {
    const value = node.measured ?? node.zsHot;
    const percent =
      node.ratio === undefined ? undefined : `${Math.round(node.ratio * 100)}%`;
    const label = `${node.name}, ${ohms(value)}, ${STATUS_TEXT[node.status]}`;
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
        <circle cx=${x} cy=${y} r=${RADIUS}></circle>
        <text class="value" x=${x} y=${percent ? y : y + 5}>${value.toFixed(2)}</text>
        ${percent ? svg`<text class="percent" x=${x} y=${y + 14}>${percent}</text>` : nothing}
        <text class="name" x=${x} y=${y + RADIUS + 17}>${truncate(node.name, 24)}</text>
      </g>
    `;
  }

  private _renderDetails(node: TreeNode) {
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
      rows.push(["Cable", cable], ["R1+R2, 20 °C", ohms(node.linkCold)]);
    }
    return html`
      <div class="details">
        <h3>${node.name}</h3>
        <dl>
          ${rows.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}
        </dl>
        ${isSupply ? nothing : html`<p>Estimate only. Not a substitute for inspection and testing.</p>`}
      </div>
    `;
  }

  static styles = css`
    .scroll {
      overflow-x: auto;
      padding: 8px;
    }
    svg {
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
      --status: var(--disabled-color, #9e9e9e);
    }
    .link {
      fill: none;
      stroke: var(--status);
      stroke-linejoin: round;
    }
    .node {
      cursor: pointer;
      outline: none;
    }
    circle {
      fill: var(--card-background-color, #fff);
      stroke: var(--status);
      stroke-width: 3;
    }
    .node:hover circle,
    .node:focus-visible circle,
    .node.selected circle {
      stroke-width: 6;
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
    .value,
    .name,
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
