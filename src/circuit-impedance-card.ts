import { css, html, nothing, svg } from "lit";
import {
  InstallationCard,
  DRAW_ORDER,
  STATUS_MARK,
  VIEW_NAMES,
  dotSeconds,
  flowStyles,
  guessText,
  hasLinkData,
  ohms,
  type NodeView,
} from "./base-card";
import { BOARD_TYPE, CircuitImpedanceBoardCard } from "./circuit-impedance-board-card";
import { CircuitImpedanceDiagram } from "./circuit-impedance-diagram";
import { CircuitImpedanceTools } from "./circuit-impedance-tools";
import { isRing, missingCable } from "./model";
import { RADIUS, cableWidth, linkWidth, routePath, type PlacedNode } from "./layout";
import { CircuitImpedanceCardEditor, CircuitImpedancePanel } from "./settings";
import type { View } from "./types";

const CARD_TYPE = "circuit-impedance-card";
const MAX_ZOOM = 4;
/** Around the tree, px */
const PADDING = 8;

/** Two fingers on the tree */
interface Pinch {
  /** Between the fingers when they touched, px */
  distance: number;
  zoom: number;
  /** The point of the tree between them, as shares of its size */
  at: [number, number];
}
const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

class CircuitImpedanceCard extends InstallationCard {
  static properties = {
    ...InstallationCard.properties,
    _zoom: { state: true },
  };

  /** Size of the tree. 1 is the size it has by itself. */
  declare _zoom: number;
  private _pinch?: Pinch;

  constructor() {
    super();
    this._zoom = 1;
  }

  /** Changes the size, and keeps a point of the tree at the same place in its frame */
  private async _zoomTo(zoom: number, at: [number, number], x: number, y: number): Promise<void> {
    const pane = this.renderRoot.querySelector<HTMLElement>(".scroll")!;
    const tree = pane.querySelector("svg")!;
    // At the smallest, the whole tree fits. If it already does, it gets no smaller.
    const own = tree.getBoundingClientRect().width / this._zoom;
    const smallest = Math.min(1, (pane.clientWidth - 2 * PADDING) / own);
    this._zoom = Math.min(MAX_ZOOM, Math.max(smallest, zoom));
    await this.updateComplete;
    const { width, height } = tree.getBoundingClientRect();
    pane.scrollLeft = PADDING + at[0] * width - x;
    pane.scrollTop = PADDING + at[1] * height - y;
  }

  /** For the buttons: keeps the middle of what is in view */
  private _zoomBy(factor: number): void {
    const pane = this.renderRoot.querySelector<HTMLElement>(".scroll")!;
    const { width, height } = pane.querySelector("svg")!.getBoundingClientRect();
    const [x, y] = [pane.clientWidth / 2, pane.clientHeight / 2];
    const at: [number, number] = [
      (pane.scrollLeft + x - PADDING) / width,
      (pane.scrollTop + y - PADDING) / height,
    ];
    void this._zoomTo(this._zoom * factor, at, x, y);
  }

  private _touched(event: TouchEvent): void {
    const [a, b] = event.touches;
    if (event.touches.length !== 2) {
      this._pinch = undefined;
      return;
    }
    event.preventDefault();
    const tree = this.renderRoot.querySelector(".scroll svg")!.getBoundingClientRect();
    this._pinch = {
      distance: Math.max(1, Math.hypot(a!.clientX - b!.clientX, a!.clientY - b!.clientY)),
      zoom: this._zoom,
      at: [
        ((a!.clientX + b!.clientX) / 2 - tree.x) / tree.width,
        ((a!.clientY + b!.clientY) / 2 - tree.y) / tree.height,
      ],
    };
  }

  private _pinched(event: TouchEvent): void {
    if (!this._pinch || event.touches.length !== 2) return;
    // Otherwise the browser scrolls too
    if (event.cancelable) event.preventDefault();
    const [a, b] = event.touches;
    const { distance, zoom, at } = this._pinch;
    const pane = this.renderRoot.querySelector(".scroll")!.getBoundingClientRect();
    const now = Math.hypot(a!.clientX - b!.clientX, a!.clientY - b!.clientY);
    void this._zoomTo(
      (zoom * now) / distance,
      at,
      (a!.clientX + b!.clientX) / 2 - pane.x,
      (a!.clientY + b!.clientY) / 2 - pane.y,
    );
  }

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
    // The size the tree has by itself, for a given width of the card
    const own = (room: string) => `clamp(${width * 0.8}px, ${room}, ${width * 1.4}px)`;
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
        <div class="frame"><div
          class="scroll"
          style="max-height:calc(${own(`100cqw - ${2 * PADDING}px`)} * ${height / width} + ${2 * PADDING}px)"
          @touchstart=${this._touched}
          @touchmove=${this._pinched}
          @touchend=${this._touched}
          @touchcancel=${this._touched}
        >
          <svg
            viewBox="0 0 ${width} ${height}"
            style="width:calc(${own("100%")} * ${this._zoom})"
            role="group"
            aria-label="Circuit tree: ${VIEW_NAMES[this._view]}"
          >
            ${links.filter((n) => !route.has(n)).map((n) => this._renderLink(n))}
            ${[...route].map((n) => this._renderHighlight(n))}
            ${links.filter((n) => route.has(n)).map((n) => this._renderLink(n, true))}
            ${byReach.map((n) => this._renderLinkTarget(n))}
            ${nodes.map((n) => this._renderNode(n))}
          </svg>
        </div></div>
        <div class="zoom" role="group" aria-label="Size of the tree">
          <button type="button" aria-label="Zoom out" @click=${() => this._zoomBy(1 / 1.4)}>−</button>
          <button type="button" aria-label="Zoom ${Math.round(this._zoom * 100)}%. Reset" @click=${() => this._zoomBy(1 / this._zoom)}>
            ${Math.round(this._zoom * 100)}%
          </button>
          <button type="button" aria-label="Zoom in" @click=${() => this._zoomBy(1.4)}>+</button>
        </div>
        ${
          nodes.some((n) => isRing(n.node.config))
            ? html`<div class="note">
                <svg viewBox="0 0 24 8" aria-hidden="true">
                  <path class="link none" stroke-width="2" d="M0,1.5 H24 M0,6.5 H24"></path>
                </svg>
                Double line: ring final, with the cable running out and back
              </div>`
            : nothing
        }
        ${
          this._view === "impedance" && nodes.some(({ node: { config } }) => config?.cable ?? config?.size)
            ? html`<div class="note">
                <svg viewBox="0 0 24 8" aria-hidden="true">
                  <path class="link none" stroke-width="1.5" d="M0,4 H11"></path>
                  <path class="link none" stroke-width="6" d="M13,4 H24"></path>
                </svg>
                Line thickness: size of the line conductor. Thinnest if not known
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
    const { config } = placed.node;
    const isImpedance = this._view === "impedance";
    const width = isImpedance ? cableWidth(config) : linkWidth(this._viewOf(placed).size, this._maxLink);
    if (!isRing(config)) return { width, offset: 0 };
    // Each leg of a ring is a whole cable, but carries half of the current
    const leg = isImpedance ? width : Math.max(1.5, width / 2);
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
    const missing = missingCable(placed.node.config?.known);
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
                    style="animation-duration:${dotSeconds(flow)}s"
                    d=${d}
                  ></path>`
            }
          `;
        })}
        ${view.top ? svg`<text class="label strong" x=${labelX} y=${y - 11}>${view.top}</text>` : nothing}
        ${view.under ? svg`<text class="label strong" x=${labelX} y=${y + 19}>${view.under}</text>` : nothing}
        ${
          !isOff && !view.unprobed && !hasLinkData(placed.node) && missing !== "cable length" && !(isOnRoute && view.bottom)
            ? svg`<text class="label" x=${labelX} y=${y + 19}>no ${missing}</text>`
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
    const ring = isRing(node.config) ? ", ring final (two cable legs)" : "";
    const d = routePath(link.from, link.to, link.bend);
    const { top, under, bottom, unprobed } = this._viewOf(placed);
    const guess = guessText(node.config?.guess, node.config?.inferred);
    const what =
      this._view === "load"
        ? (top ?? "no reading")
        : this._view === "voltage"
          ? (top ?? (node.linkLoop === 0 ? `no ${missingCable(node.config?.known)}` : "voltage drop unknown"))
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
    const warning = [this._noPowerOf(node), this._riseOf(node)].filter(Boolean).join(". ");
    const label = [`${node.name}, ${view.description}`, view.guess, warning].filter(Boolean).join(". ");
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
        ${warning ? this._renderBadge(x - offset - 4, y + offset + 3, "rising", "!", warning) : nothing}
        <text class="name" x=${x} y=${y + RADIUS + 19}>${truncate(node.name, 24)}</text>
      </g>
    `;
  }

  static styles = [
    InstallationCard.styles,
    flowStyles,
    css`
    /* Gives the tree's frame the width of the card to work with */
    .frame {
      container-type: inline-size;
    }
    /* One finger scrolls. Two zoom the tree, and not the whole page */
    .scroll {
      box-sizing: border-box;
      overflow: auto;
      padding: 8px; /* PADDING */
      touch-action: pan-x pan-y;
    }
    .zoom {
      display: flex;
      justify-content: flex-end;
      gap: 6px;
      padding: 0 16px 12px;
    }
    .zoom button {
      min-width: 36px;
      height: 32px;
      padding: 0 8px;
      font: inherit;
      font-size: 13px;
      color: var(--secondary-text-color, #666);
      background: none;
      border: 1px solid var(--divider-color, #ddd);
      border-radius: 16px;
      cursor: pointer;
    }
    .scroll svg {
      display: block;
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
    .badge.rising {
      stroke: var(--warning-color, #ffa600);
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
define("circuit-impedance-tools", CircuitImpedanceTools);
define("circuit-impedance-card-editor", CircuitImpedanceCardEditor);
define("circuit-impedance-panel", CircuitImpedancePanel);

const registry = window as unknown as { customCards?: object[] };
registry.customCards = registry.customCards ?? [];
for (const { type, element, name, description } of CARDS) {
  if (define(type, element)) registry.customCards.push({ type, name, description, preview: true });
}
