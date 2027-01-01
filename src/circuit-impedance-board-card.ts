import { css, html, nothing, svg } from "lit";
import {
  DRAW_ORDER,
  InstallationCard,
  STATUS_MARK,
  cableText,
  dotSeconds,
  flowStyles,
  signed,
  volts,
  type NodeView,
} from "./base-card";
import { boardLayout, type Bar, type BoardRow, type BoardSupply, type Schematic } from "./board";
import { linkWidth } from "./layout";
import { isRing } from "./model";
import type { TreeNode, View } from "./types";

export const BOARD_TYPE = "circuit-impedance-board-card";

type Status = NodeView["status"];

/** One quantity of one item. Selecting it shows the details of that view. */
interface Cell {
  view: View;
  label: string;
  value: string;
  status: Status;
  isMeasured?: boolean;
  guess?: string;
  description: string;
}

/** Sizes in pixels. Rows have one height, so that the wires meet them. */
const ROW = 62;
const NARROW_ROW = 92;
const HEAD = 56;
const SUPPLY_WIDTH = 132;
/** `start` is how far a breaker is from the bar, on either side */
const BREAKER = { start: 24, width: 48, height: 26 };
/** Room for supplies on the left of a bar, and for a switch they pass through */
const BESIDE = SUPPLY_WIDTH + BREAKER.width + BREAKER.start;
const SWITCH = 120;
/** From one bar to the next, with room for a breaker */
const STEP = 124;
const NARROW_STEP = 20;
const CORNER = 12;
const LEAST_WIRE = 110;
/** Least room for a name, and for each value */
const NAME = 130;
const COLUMN = 98;
const TIGHT_COLUMN = 88;
const PADDING = 34;

const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

/** The boards as a schematic: a bar for each, from the supplies on the left to the circuits on the right */
export class CircuitImpedanceBoardCard extends InstallationCard {
  static properties = { ...InstallationCard.properties, _width: { state: true } };
  protected _showsEveryView = true;
  declare _width: number;
  private _cells?: Record<View, Map<string, NodeView>>;
  private _resize?: ResizeObserver;
  private _maxAmps = 0;
  /** The quantity whose details are open. Drop and voltage share a view. */
  private _open?: string;

  constructor() {
    super();
    this._width = 1000;
  }

  connectedCallback(): void {
    super.connectedCallback();
    this._resize = new ResizeObserver(([entry]) => {
      const width = Math.round(entry!.contentRect.width);
      if (width > 0) this._width = width;
    });
    this._resize.observe(this);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this._resize?.disconnect();
  }

  getCardSize(): number {
    return Math.ceil(((this._layout?.nodes.length ?? 4) * ROW) / 50) + 2;
  }

  willUpdate(): void {
    super.willUpdate();
    if (!this._layout) return;
    this._cells = {
      impedance: this._viewsOf("impedance"),
      load: this._viewsOf("load"),
      voltage: this._viewsOf("voltage"),
    };
    this._maxAmps = Math.max(10, ...[...this._cells.load.values()].map(({ size }) => size));
  }

  /** Whether anything live can be shown. Zs needs no sensors. */
  private get _hasLive(): boolean {
    return this._entities.length > 0;
  }

  render() {
    if (this._message) return this._renderMessage();
    if (!this._config || !this._tree || !this._cells) return nothing;
    const boards = boardLayout(this._tree, !this._config.supply.off_grid);
    const placed = this._layout!.nodes.find(({ node }) => node.id === this._selected);
    const hasRing = boards.some(({ rows }) => rows.some(({ node }) => isRing(node.config)));
    return html`
      <ha-card .header=${this._config.title}>
        ${this._renderNotices()} ${boards.map((board) => this._renderBoard(board))}
        <p class="key">
          M: measured. ≈: estimate or guess. ≥: at least. ${hasRing ? "Double line: ring final. " : ""}Select
          a value or name for details. Estimates only, not a substitute for inspection and testing.
        </p>
        ${placed ? this._renderSelected(placed) : nothing}
      </ha-card>
    `;
  }

  private _renderBoard(board: Schematic) {
    const { rows, bars, lines } = board;
    const top = bars[0]!;
    const count = this._labels().length;
    const columns = Math.max(...bars.map(({ column }) => column)) + 1;
    const wideBars = this._placeBars(board, columns);
    // Without room for everything, the supplies move above the board, and then
    // the values under the names
    const wired = LEAST_WIRE + NAME + PADDING;
    const isWide = this._width >= wideBars[columns - 1]! + wired + count * COLUMN;
    const tight = 50 + (columns - 1) * STEP;
    const isNarrow = !isWide && this._width < tight + wired + count * TIGHT_COLUMN;
    const x = isWide
      ? wideBars
      : wideBars.map((_, i) => (isNarrow ? 8 + i * NARROW_STEP : 50 + i * STEP));
    const last = x[columns - 1]!;
    const column = isWide ? COLUMN : TIGHT_COLUMN;
    const row = isNarrow ? NARROW_ROW : ROW;
    const head = isNarrow ? 12 : HEAD;
    // Wires take the space that is left over, but no more than looks right
    const labels = NAME + 40 + count * column + PADDING;
    const most = columns > 1 ? 210 : 290;
    const wires = isNarrow ? 26 : Math.max(LEAST_WIRE, Math.min(most, this._width - labels - last));
    const end = last + wires;
    const height = head + lines * row + 8;
    const y = (line: number) => head + (line + 0.5) * row - (isNarrow ? 24 : 0);
    const byLine = new Map(rows.map((way) => [way.at, way]));
    return html`
      ${isWide ? nothing : this._renderSupplyList(board)}
      ${isNarrow ? html`<button type="button" class="heading" @click=${() => this._choose(top.node.id)}>
        ${top.node.name}<small>${this._summary(top.node)}</small></button>` : nothing}
      <div class="scroll">
        <div
          class="board ${isNarrow ? "narrow" : ""}"
          style="max-width:${isNarrow ? "none" : `${end + 220 + count * column}px`};min-height:${height}px;padding-left:${end}px;--row:${row}px;--head:${head}px;--column:${column}px"
        >
          <svg width=${end} height=${height} role="group" aria-label=${`Wiring from ${top.node.name}`}>
            ${isWide ? bars.map((bar) => this._renderSupplies(bar, x[bar.column]!, y)) : nothing}
            ${rows.map((way) => this._renderWay(way, x, end, y, isNarrow))}
            ${bars.map((bar) => this._renderBar(isWide ? bar : { ...bar, last: bar.lastWay }, x[bar.column]!, y, isNarrow))}
          </svg>
          ${isNarrow
            ? nothing
            : html`<div class="head" aria-hidden="true">
                <span class="name"></span>${this._labels().map((label) => html`<span class="column">${label}</span>`)}
              </div>`}
          ${rows.length === 0
            ? html`<p class="vacant">No circuits have been entered here yet.</p>`
            : Array.from({ length: lines }, (_, line) => {
                const way = byLine.get(line);
                // The name of a board is beside its bar
                const shift = way?.isBoard ? end - x[way.column + 1]! : 0;
                return way ? this._renderRow(way, isNarrow, shift) : html`<div class="row"></div>`;
              })}
        </div>
      </div>
    `;
  }

  /** Where the bars go when the supplies are drawn beside them */
  private _placeBars({ bars }: Schematic, columns: number): number[] {
    const x: number[] = [];
    for (let column = 0; column < columns; column++) {
      const rooms = bars
        .filter((bar) => bar.column === column && bar.supplies.length > 0)
        .map(({ supplies }) => BESIDE + (supplies.some(({ via }) => via) ? SWITCH : 0));
      const before = x[column - 1];
      x.push(
        before === undefined
          ? Math.max(80, ...rooms)
          : before + Math.max(STEP, ...rooms.map((room) => room + 16)),
      );
    }
    return x;
  }

  private _renderBar({ node, column, first, last }: Bar, x: number, y: (line: number) => number, isNarrow: boolean) {
    const name = `${node.name}, ${this._summary(node)}`;
    const at = Math.max(x, 80);
    return svg`<g class="busbar ${this._selected === node.id ? "selected" : ""}"
      role="button" tabindex="0" aria-label=${name}
      @click=${() => this._choose(node.id)}
      @keydown=${(e: KeyboardEvent) => this._onBoardKey(e, node.id)}>
      <title>${name}</title>
      <rect x=${x - 5} y=${y(first) - 24} width="10" height=${y(last) - y(first) + 48} rx="5"></rect>
      ${isNarrow || column > 0 ? nothing : svg`
        <text class="title" x=${at} y=${y(first) - 52}>${truncate(node.name, 24)}</text>
        <text x=${at} y=${y(first) - 35}>${this._summary(node)}</text>`}
    </g>`;
  }

  private _labels(): string[] {
    return this._hasLive ? ["Zs (L-E), Ω", "Current, A", "Drop", "Voltage, V"] : ["Zs (L-E), Ω"];
  }

  /** The bar's own values in one line, because it is not a row */
  private _summary(node: TreeNode): string {
    const zs = this._cells!.impedance.get(node.id)!;
    const at = this._cells!.voltage.get(node.id)!;
    return [
      zs.value !== "–" && `Zs (L-E) ${zs.value} Ω`,
      this._hasLive && at.value !== "–" && `${at.value} V`,
    ].filter(Boolean).join(" · ") || "Zs not known";
  }

  // Wires

  /** The most serious status of anything shown for an item */
  private _statusOf(node: TreeNode): Status {
    return this._cellsOf(node)
      .filter(({ status }) => status !== "flow")
      .map(({ status }) => status)
      .reduce((worst, status) => (DRAW_ORDER[status] > DRAW_ORDER[worst] ? status : worst), "none");
  }

  private _worst(nodes: TreeNode[]): Status {
    return nodes
      .map((node) => this._statusOf(node))
      .reduce((worst, status) => (DRAW_ORDER[status] > DRAW_ORDER[worst] ? status : worst), "none");
  }

  /** A wire, with its dots. `forward` is the way positive current is drawn. */
  private _renderWire(path: (offset: number) => string, node: TreeNode, status: Status, forward = 1) {
    const view = this._cells!.load.get(node.id);
    const width = this._hasLive ? linkWidth(view?.size ?? 0, this._maxAmps) * 0.7 + 1 : 2.5;
    const flow = (view?.flow ?? 0) * forward;
    const hasLegs = isRing(node.config);
    const leg = hasLegs ? Math.max(1.5, width / 2) : width;
    const offsets = hasLegs ? [-(leg / 2 + 1.5), leg / 2 + 1.5] : [0];
    return svg`<g class="${view?.faded ? "faded" : ""}">
      ${offsets.map((offset) => svg`
        <path class="link ${status}" stroke-width=${leg} d=${path(offset)}></path>
        ${Math.abs(flow) < 0.05 ? nothing : svg`<path
          class="dots ${status} ${flow < 0 ? "back" : ""}"
          stroke-width=${leg + 4}
          style="animation-duration:${dotSeconds(flow)}s"
          d=${path(offset)}
        ></path>`}`)}
    </g>`;
  }

  /** The wire of a circuit, or from one bar to the next */
  private _renderWay(
    { node, at, column, from, isBoard, beyond }: BoardRow,
    x: number[], end: number, y: (line: number) => number, isNarrow: boolean,
  ) {
    const start = x[column]!;
    const stop = isBoard ? x[column + 1]! : end;
    const bend = start + (isNarrow ? NARROW_STEP / 2 : BREAKER.start + BREAKER.width + 12);
    const corner = isNarrow ? 6 : CORNER;
    const path = (o: number) =>
      from === undefined
        ? `M${start},${y(at) + o} H${stop}`
        : `M${bend - o},${y(from)} V${y(at) + o - corner} Q${bend - o},${y(at) + o} ${bend - o + corner},${y(at) + o} H${stop}`;
    return svg`
      ${this._renderWire(path, node, this._worst([node, ...beyond]))}
      ${isNarrow || from !== undefined
        ? nothing
        : this._renderBreaker(this._breakerOf(node), start + BREAKER.start, y(at))}`;
  }

  private _renderBreaker(label: string | undefined, x: number, y: number) {
    return label === undefined ? nothing : svg`<g class="breaker">
      <rect x=${x} y=${y - BREAKER.height / 2} width=${BREAKER.width} height=${BREAKER.height} rx="4"></rect>
      <text x=${x + BREAKER.width / 2} y=${y + 4}>${label}</text>
    </g>`;
  }

  /** The breaker at its own end, not one it inherits */
  private _breakerOf(node: TreeNode): string | undefined {
    if (!node.config?.protection || !node.protectionLabel) return undefined;
    return node.protectionLabel.length > 6 ? "limit" : node.protectionLabel;
  }

  // Supplies

  private _supplyText(supply: TreeNode): string {
    const load = this._cells!.load.get(supply.id)!;
    if (this._hasLive && load.value !== "–") return [load.value, load.sub].filter(Boolean).join(" ");
    if (supply.config) return this._hasLive ? "no reading" : "";
    const ze = this._cells!.impedance.get(supply.id)!;
    return ze.value === "–" ? "Ze not known" : `Ze (L-E) ${ze.value} Ω`;
  }

  /** The cable and breaker from the grid belong to the first item */
  private _linkOf(supply: TreeNode, { node }: Bar): TreeNode {
    return supply.config ? supply : node;
  }

  private _renderSupplies(bar: Bar, x: number, y: (line: number) => number) {
    const hasSwitch = bar.supplies.some(({ via }) => via);
    const left = x - BESIDE - (hasSwitch ? SWITCH : 0);
    const switches = [...new Set(bar.supplies.flatMap(({ via }) => via ?? []))];
    // Current is counted away from the grid, so what joins here is reversed
    const wire = (link: TreeNode, from: number, to: number, at: number, forward: number) => {
      const own = this._statusOf(link);
      const status = own === "ok" || own === "none" ? (this._hasLive ? "flow" : "none") : own;
      return this._renderWire((o) => `M${from},${at + o} H${to}`, link, status, forward);
    };
    return svg`
      ${switches.map((node) => {
        const lines = bar.supplies.filter(({ via }) => via === node).map(({ at }) => at);
        const [first, last] = [Math.min(...lines), Math.max(...lines)];
        const middle = y((first + last) / 2);
        return svg`
          ${wire(node, x - SWITCH, x, middle, -1)}
          ${this._renderBar({ node, column: 1, first, last, lastWay: last, supplies: [] }, x - SWITCH, y, false)}
          <text class="title start" x=${x - SWITCH + 10} y=${middle - 12}>${truncate(node.name, 15)}</text>
          ${this._renderBreaker(this._breakerOf(node), x - BREAKER.start - BREAKER.width, middle)}`;
      })}
      ${bar.supplies.map(({ node, at, via }: BoardSupply) => {
        const link = this._linkOf(node, bar);
        const to = via ? x - SWITCH : x;
        const text = this._supplyText(node);
        const breaker = this._breakerOf(link);
        const rise = this._riseOf(node);
        const label = [node.name, breaker, text, rise].filter(Boolean).join(", ");
        return svg`
          ${wire(link, left + 8, to, y(at), node.config ? -1 : 1)}
          <g
            class="supply ${this._selected === node.id ? "selected" : ""}"
            role="button" tabindex="0" aria-label=${label}
            @click=${() => this._choose(node.id)}
            @keydown=${(e: KeyboardEvent) => this._onBoardKey(e, node.id)}
          >
            <title>${label}</title>
            <rect class="area" x=${left} y=${y(at) - 26} width=${to - left - 10} height="52"></rect>
            <text class="title start" x=${left + 8} y=${y(at) - 12}>${rise ? "! " : ""}${truncate(node.name, 17)}</text>
            <text class="start" x=${left + 8} y=${y(at) + 20}>${text}</text>
            ${this._renderBreaker(breaker, to - BREAKER.start - BREAKER.width, y(at))}
          </g>`;
      })}
    `;
  }

  /** Where there is no room for them beside the bars */
  private _renderSupplyList({ bars }: Schematic) {
    const chips = bars.flatMap((bar) =>
      bar.supplies.map(({ node, via }) => {
        const breaker = this._breakerOf(this._linkOf(node, bar));
        const place = via ? `through ${via.name}` : bar.column > 0 ? `at ${bar.node.name}` : "";
        return html`<button type="button" @click=${() => this._choose(node.id)}>
          ${this._riseOf(node) ? "! " : ""}${node.name}${breaker ? html` <b class="tag">${breaker}</b>` : nothing}
          <small>${[this._supplyText(node), place].filter(Boolean).join(" ")}</small>
        </button>`;
      }),
    );
    return html`<div class="supplies" role="group" aria-label="Supplies">${chips}</div>`;
  }

  // Rows

  private _renderRow({ node, isBoard, beyond }: BoardRow, isNarrow: boolean, shift: number) {
    const cable = cableText(node.config) ?? (node.config?.plug ? "" : "no cable data");
    // Not drawn, but a problem there must not go unnoticed
    const worst = this._worst(beyond);
    const alert =
      worst === "warn" || worst === "over"
        ? beyond.find((item) => this._statusOf(item) === worst)
        : undefined;
    const dead = [node, ...beyond].find((item) => this._noPowerOf(item));
    const rising = [node, ...beyond].find((item) => this._riseOf(item));
    const breaker = isNarrow ? this._breakerOf(node) : undefined;
    const isFaded = this._cells!.load.get(node.id)?.faded;
    return html`<div
      class="row ${isFaded ? "faded" : ""} ${this._selected === node.id ? "selected" : ""}"
      role="group" aria-label=${node.name}
    >
      <div class="name ${isBoard ? "fed" : ""}" style=${shift ? `margin-left:${-shift}px` : ""}>
        <button type="button" @click=${() => this._choose(node.id)}>
          <span>${node.name}${breaker ? html` <b class="tag">${breaker}</b>` : nothing}</span>
          <small>${cable}</small>
        </button>
        ${alert
          ? html`<button type="button" class="alert ${worst}" title=${`Further along: ${alert.name}`}
              @click=${() => this._choose(alert.id)}>${STATUS_MARK[worst]} ${alert.name}</button>`
          : nothing}
        ${dead
          ? html`<button type="button" class="alert warn" title=${this._noPowerOf(dead)!}
              @click=${() => this._choose(dead.id)}>! ${dead === node ? "" : `${dead.name}: `}no power</button>`
          : nothing}
        ${rising
          ? html`<button type="button" class="alert warn" title=${this._riseOf(rising)!}
              @click=${() => this._choose(rising.id)}>! ${rising === node ? "" : `${rising.name}: `}resistance higher</button>`
          : nothing}
      </div>
      <div class="cells">${this._cellsOf(node).map((cell) => this._renderCell(node, cell, isNarrow))}</div>
    </div>`;
  }

  private _renderCell(node: TreeNode, cell: Cell, isNarrow: boolean) {
    const isOpen = this._selected === node.id && this._open === cell.label;
    const mark = STATUS_MARK[cell.status];
    const text = `${node.name}, ${cell.label}: ${cell.description}${cell.guess ? `. ${cell.guess}` : ""}`;
    return html`<button
      type="button"
      class="cell ${cell.status} ${cell.value === "–" ? "empty" : ""}"
      title=${text}
      aria-label=${text}
      aria-expanded=${isOpen ? "true" : "false"}
      @click=${() => this._choose(node.id, cell)}
    >
      ${isNarrow ? html`<small>${cell.label.split(",")[0]}</small>` : nothing}
      <span>${cell.isMeasured ? html`<i>M</i> ` : nothing}${cell.value}${mark ? ` ${mark}` : nothing}${
        cell.guess ? html` <i>?</i>` : nothing
      }</span>
    </button>`;
  }

  /** Opens the details of one quantity, or of whichever view was open last */
  private _choose(id: string, cell?: Cell): void {
    const isOpen = this._selected === id && this._open === cell?.label;
    this._open = isOpen ? undefined : cell?.label;
    this._selected = isOpen ? undefined : id;
    if (cell) this._view = cell.view;
    this.requestUpdate();
    if (isOpen) return;
    // The details are below the board, which can be taller than the screen
    void this.updateComplete.then(() =>
      this.renderRoot.querySelector(".details")?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
    );
  }

  private _onBoardKey(event: KeyboardEvent, id: string): void {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    this._choose(id);
  }

  private _cellsOf(node: TreeNode): Cell[] {
    const [zs, load, at] = (["impedance", "load", "voltage"] as const).map(
      (view) => this._cells![view].get(node.id)!,
    ) as [NodeView, NodeView, NodeView];
    const labels = this._labels();
    const cells: Cell[] = [
      {
        view: "impedance",
        label: labels[0]!,
        value: zs.value,
        status: zs.status,
        isMeasured: zs.badge === "M",
        guess: zs.guess,
        description: zs.description,
      },
    ];
    if (!this._hasLive) return cells;
    cells.push({
      view: "load",
      label: labels[1]!,
      value: load.top?.replace(" A", "") ?? "–",
      status: load.status,
      description: [load.top, load.description].filter(Boolean).join(", "),
    });
    const drop = this._voltages?.nodes.get(node.id);
    const isKnown = drop?.dropShare !== undefined && drop.volts !== undefined && !this._isOrigin(node);
    // The column is called Drop, so only a rise has a sign
    const share = isKnown ? signed(-drop.dropShare! * 100).replace("−", "") : "";
    const percent = isKnown ? `${drop.isDropGuess ? "≈" : ""}${share}%` : "–";
    cells.push(
      {
        view: "voltage",
        label: labels[2]!,
        value: percent,
        status: isKnown ? drop.status : "none",
        description: isKnown
          ? `${volts(Math.abs(drop.drop!))} ${drop.drop! < 0 ? "above" : "below"} ${this._originName(node)}`
          : "Not known",
      },
      {
        view: "voltage",
        label: labels[3]!,
        value: at.value,
        status: "none",
        isMeasured: at.badge === "M",
        description: at.description,
      },
    );
    return cells;
  }

  static styles = [
    InstallationCard.styles,
    flowStyles,
    css`
      :host {
        display: block;
      }
      .scroll {
        overflow-x: auto;
        padding: 0 16px;
      }
      .board {
        position: relative;
        box-sizing: border-box;
        margin: 8px auto 12px;
      }
      .board > svg {
        position: absolute;
        top: 0;
        left: 0;
      }
      .head,
      .row,
      .cells {
        display: flex;
        align-items: center;
      }
      .head {
        height: var(--head);
        align-items: flex-end;
        padding-bottom: 6px;
        box-sizing: border-box;
      }
      .column {
        flex: none;
        width: var(--column);
        font-size: 12px;
        text-align: center;
        color: var(--secondary-text-color, #666);
      }
      .narrow::before {
        display: block;
        height: var(--head);
        content: "";
      }
      .row {
        height: var(--row);
        border-radius: 0 8px 8px 0;
      }
      .row.selected {
        background: color-mix(in srgb, var(--primary-color, #03a9f4) 12%, transparent);
      }
      .row.faded {
        opacity: 0.55;
      }
      button {
        font: inherit;
        color: var(--primary-text-color, #212121);
        background: none;
        border: 0;
        cursor: pointer;
      }
      :focus-visible {
        outline: 2px solid var(--primary-color, #03a9f4);
        outline-offset: 1px;
      }
      .name {
        flex: 1;
        min-width: 130px;
        box-sizing: border-box;
        padding: 0 8px 0 12px;
        font-size: 14px;
      }
      .name button {
        display: block;
        max-width: 100%;
        padding: 1px 0;
        text-align: left;
      }
      .name .alert {
        overflow: hidden;
        font-size: 11px;
        font-weight: 600;
        text-overflow: ellipsis;
        white-space: nowrap;
        text-decoration: underline;
        text-decoration-color: var(--status);
        text-decoration-thickness: 2px;
      }
      small {
        display: block;
        font-size: 11px;
        font-weight: 400;
        color: var(--secondary-text-color, #666);
      }
      .cells {
        flex: none;
      }
      .cell {
        box-sizing: border-box;
        width: calc(var(--column) - 12px);
        height: 42px;
        margin: 0 6px;
        padding: 0 2px;
        font-size: 15px;
        font-weight: 600;
        white-space: nowrap;
        border: 2px solid var(--divider-color, #ddd);
        border-radius: 8px;
      }
      .cell.ok,
      .cell.warn,
      .cell.over {
        border-color: var(--status);
      }
      .cell.empty {
        font-weight: 400;
        color: var(--secondary-text-color, #666);
      }
      .cell i {
        font-size: 11px;
        font-style: normal;
        color: var(--secondary-text-color, #666);
      }
      .cell:hover,
      .cell[aria-expanded="true"] {
        box-shadow: 0 0 0 2px var(--primary-color, #03a9f4);
      }
      text {
        font-family: inherit;
        font-size: 11px;
        text-anchor: middle;
        fill: var(--secondary-text-color, #666);
        paint-order: stroke;
        stroke: var(--card-background-color, #fff);
        stroke-width: 4px;
      }
      .start {
        text-anchor: start;
      }
      .title,
      .breaker text {
        fill: var(--primary-text-color, #212121);
      }
      .title {
        font-size: 13px;
      }
      .breaker text {
        font-size: 12px;
        font-weight: 600;
        stroke: none;
      }
      .breaker rect {
        fill: var(--card-background-color, #fff);
        stroke: var(--primary-text-color, #212121);
      }
      .busbar,
      .supply {
        cursor: pointer;
      }
      .busbar rect {
        fill: var(--secondary-text-color, #666);
      }
      .area {
        fill: transparent;
      }
      .fed {
        position: relative;
        font-weight: 500;
      }
      .busbar:hover rect,
      .busbar.selected rect,
      .supply:hover .breaker rect,
      .supply.selected .breaker rect {
        stroke: var(--primary-color, #03a9f4);
        stroke-width: 2;
      }
      .supply:hover .title,
      .supply.selected .title {
        fill: var(--primary-color, #03a9f4);
      }
      .supplies {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        padding: 8px 16px 0;
      }
      .supplies button {
        padding: 6px 12px;
        font-size: 13px;
        text-align: left;
        border: 1px solid var(--divider-color, #ddd);
        border-radius: 8px;
      }
      .heading {
        display: block;
        padding: 14px 16px 0;
        font-size: 15px;
        text-align: left;
      }
      .vacant,
      .key {
        margin: 0;
        padding: 10px 16px 14px;
        font-size: 12px;
        color: var(--secondary-text-color, #666);
      }
      .narrow .row {
        flex-direction: column;
        align-items: stretch;
        justify-content: center;
      }
      .narrow .name {
        display: flex;
        flex: none;
        gap: 8px;
        align-items: baseline;
        padding: 2px 4px 4px 8px;
      }
      .narrow .name small {
        display: inline;
      }
      .narrow .cells {
        gap: 4px;
        padding-left: 4px;
      }
      .narrow .cell {
        flex: 1;
        min-width: 0;
        margin: 0;
        font-size: 13px;
      }
      .narrow .cell small {
        font-size: 9px;
      }
      .tag {
        padding: 1px 5px;
        font-size: 11px;
        border: 1px solid var(--primary-text-color, #212121);
        border-radius: 4px;
      }
    `,
  ];
}
