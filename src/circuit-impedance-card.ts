import { css, html, nothing, svg } from "lit";
import {
  InstallationCard,
  STATUS_MARK,
  VIEW_NAMES,
  guessText,
  hasLinkData,
  ohms,
  type NodeView,
} from "./base-card";
import { BOARD_TYPE, CircuitImpedanceBoardCard } from "./circuit-impedance-board-card";
import { CircuitImpedanceDiagram } from "./circuit-impedance-diagram";
import { RADIUS, linkWidth, routePath, type PlacedNode } from "./layout";
import { CircuitImpedanceCardEditor, CircuitImpedancePanel } from "./settings";
import type { View } from "./types";

const CARD_TYPE = "circuit-impedance-card";
/** Seconds for a dot to move one step. Fixed values avoid jumps on small changes. */
const DOT_SECONDS = [0.4, 0.6, 0.8, 1.2, 1.6, 2.4, 3.2, 4.8, 6.4, 9];
const DOT_STEP = 24;
const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

/** Links share a route near their parent, so the most serious is drawn last */
const DRAW_ORDER = { none: 0, flow: 1, ok: 2, warn: 3, over: 4 } as const;

class CircuitImpedanceCard extends InstallationCard {
  getCardSize(): number {
    return Math.ceil((this._layout?.height ?? 200) / 50) + 1;
  }

  render() {
    if (this._message) return this._renderMessage();
    if (!this._config || !this._layout || !this._tree) return nothing;
    const { nodes, width, height } = this._layout;
    const placed = nodes.find((n) => n.node.id === this._selected);
    const route = this._route(placed);
    // Where routes overlap, a click selects the circuit that turns off first.
    const reach = ({ link }: PlacedNode) =>
      link ? Math.abs(link.from.y - link.to.y) : 0;
    const byReach = [...nodes].sort((a, b) => reach(b) - reach(a));
    const order = (n: PlacedNode) => DRAW_ORDER[this._viewOf(n).status];
    const links = [...nodes].sort((a, b) => order(a) - order(b));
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
        ${this._renderNotices()}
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
        ${placed ? this._renderSelected(placed) : nothing}
      </ha-card>
    `;
  }

  protected _renderSelector() {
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
  protected _linkSize(placed: PlacedNode): { width: number; offset: number } {
    const width = linkWidth(this._viewOf(placed).size, this._maxLink);
    if (!placed.node.config?.cable?.ring) return { width, offset: 0 };
    const leg = Math.max(1.5, width / 2);
    return { width: leg, offset: leg / 2 + 1.5 };
  }

  /** Thin outline along a link on the selected route */
  protected _renderHighlight(placed: PlacedNode) {
    const { link } = placed;
    if (!link) return nothing;
    const { width, offset } = this._linkSize(placed);
    return svg`<path
      class="highlight"
      stroke-width=${width + 2 * offset + 5}
      d=${routePath(link.from, link.to, link.bend)}
    ></path>`;
  }

  protected _renderLink(placed: PlacedNode, isOnRoute = false) {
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
  protected _renderLinkTarget(placed: PlacedNode) {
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

  protected _renderBadge(x: number, y: number, kind: string, text: string, tooltip?: string) {
    return svg`<g>
      ${tooltip ? svg`<title>${tooltip}</title>` : nothing}
      <circle class="badge ${kind}" cx=${x} cy=${y} r="9"></circle>
      <text class="badge-text" x=${x} y=${y + 4}>${text}</text>
    </g>`;
  }

  protected _renderNode(placed: PlacedNode) {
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

  static styles = [
    InstallationCard.styles,
    css`
    .scroll {
      overflow-x: auto;
      padding: 8px;
    }
    .scroll svg {
      display: block;
      width: 100%;
      margin: 0 auto;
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
    `,
  ];
}

const CARDS = [
  {
    type: CARD_TYPE,
    element: CircuitImpedanceCard,
    name: "Circuit Impedance Card",
    description: "Maps earth fault loop impedance, load and voltage across a tree of circuits",
  },
  {
    type: BOARD_TYPE,
    element: CircuitImpedanceBoardCard,
    name: "Circuit Impedance Board Card",
    description: "Lists every circuit of a consumer unit with its Zs, load, drop and voltage",
  },
];

/** The page of the integration loads this file too, so it can run twice */
const define = (name: string, element: CustomElementConstructor): boolean => {
  if (customElements.get(name)) return false;
  customElements.define(name, element);
  return true;
};

define("circuit-impedance-diagram", CircuitImpedanceDiagram);
define("circuit-impedance-card-editor", CircuitImpedanceCardEditor);
define("circuit-impedance-panel", CircuitImpedancePanel);

const registry = window as unknown as { customCards?: object[] };
registry.customCards = registry.customCards ?? [];
for (const { type, element, name, description } of CARDS) {
  if (define(type, element)) registry.customCards.push({ type, name, description, preview: true });
}
