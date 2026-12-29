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
import { boardLayout, type Board, type BoardSupply } from "./board";
import { linkWidth, routePath } from "./layout";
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
const SUPPLY_ROW = 70;
const SUPPLY_WIDTH = 132;
const SWITCH_WIDTH = 112;
const BREAKER = { start: 24, width: 48, height: 26 };
/** Room for a breaker before the next branch leaves */
const BRANCH = BREAKER.start + BREAKER.width + 18;
const CORNER = 12;
/** Least room for a name, and for each value */
const NAME = 130;
const COLUMN = 98;
const TIGHT_COLUMN = 88;
const PADDING = 34;

const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

/** The consumer unit as a schematic: a bar, with one row for each circuit */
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
    const hasRing = this._layout!.nodes.some(({ node }) => node.config?.cable?.ring);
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

  private _renderBoard(board: Board) {
    const { node, rows, supplies } = board;
    const depth = Math.max(0, ...rows.map((r) => r.depth));
    const count = this._labels().length;
    const beside = SUPPLY_WIDTH + 30 + this._switches(board).columns * SWITCH_WIDTH;
    // Without room for everything, the supplies move above the board, and then
    // the values under the names
    const wired = BRANCH + 20 + depth * BRANCH + NAME + PADDING;
    const isWide = this._width >= beside + wired + count * COLUMN;
    const isNarrow = !isWide && this._width < 50 + wired + count * TIGHT_COLUMN;
    const column = isWide ? COLUMN : TIGHT_COLUMN;
    const row = isNarrow ? NARROW_ROW : ROW;
    const head = isNarrow ? 12 : HEAD;
    // The bar has room on its left for the supplies, or only for its own name
    const bar = isWide ? beside : isNarrow ? 8 : 50;
    const branch = isNarrow ? 16 : BRANCH;
    const least = isNarrow ? 26 + depth * branch : BRANCH + 20 + depth * branch;
    // Wires take the space that is left over, but no more than looks right
    const labels = NAME + 40 + count * column + PADDING;
    const wires = isNarrow ? least : Math.max(least, Math.min(290, this._width - labels - bar));
    const end = bar + wires;
    const circuits = Math.max(rows.length, 1) * row;
    const body = isWide ? Math.max(circuits, supplies.length * SUPPLY_ROW) : circuits;
    const height = head + body + 8;
    const name = `${node.name}, ${this._summary(node)}`;
    return html`
      ${isWide ? nothing : this._renderSupplyList(board)}
      ${isNarrow ? html`<button type="button" class="heading" @click=${() => this._choose(node.id)}>
        ${node.name}<small>${this._summary(node)}</small></button>` : nothing}
      <div class="scroll">
        <div
          class="board ${isNarrow ? "narrow" : ""}"
          style="max-width:${isNarrow ? "none" : `${end + 220 + count * column}px`};min-height:${height}px;padding-left:${end}px;--row:${row}px;--head:${head}px;--column:${column}px"
        >
          <svg width=${end} height=${height} role="group" aria-label="Wiring of ${node.name}">
            ${isWide ? this._renderSupplies(board, bar, head + body / 2) : nothing}
            ${this._renderWires(board, bar, end, head, row, branch, isNarrow)}
            <g class="busbar" role="button" tabindex="0" aria-label=${name}
              @click=${() => this._choose(node.id)}
              @keydown=${(e: KeyboardEvent) => this._onBoardKey(e, node.id)}>
              <title>${name}</title>
              <rect x=${bar - 5} y=${head - 4} width="10" height=${body + 4} rx="5"></rect>
              ${isNarrow ? nothing : svg`
                <text class="title" x=${Math.max(bar, 80)} y=${head - 32}>${truncate(node.name, 24)}</text>
                <text x=${Math.max(bar, 80)} y=${head - 15}>${this._summary(node)}</text>`}
            </g>
          </svg>
          ${isNarrow
            ? nothing
            : html`<div class="head" aria-hidden="true">
                <span class="name"></span>${this._labels().map((label) => html`<span class="column">${label}</span>`)}
              </div>`}
          ${rows.map(({ node: item }) => this._renderRow(item, isNarrow))}
          ${rows.length === 0 ? html`<p class="vacant">No circuits have been entered here yet.</p>` : nothing}
        </div>
      </div>
    `;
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

  /** A wire, with its dots. `forward` is the way positive current is drawn. */
  private _renderWire(path: (offset: number) => string, node: TreeNode, status: Status, forward = 1) {
    const view = this._cells!.load.get(node.id);
    const width = this._hasLive ? linkWidth(view?.size ?? 0, this._maxAmps) * 0.7 + 1 : 2.5;
    const flow = (view?.flow ?? 0) * forward;
    const isRing = !!node.config?.cable?.ring;
    const leg = isRing ? Math.max(1.5, width / 2) : width;
    const offsets = isRing ? [-(leg / 2 + 1.5), leg / 2 + 1.5] : [0];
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

  private _renderWires(
    { rows }: Board, bar: number, end: number, head: number, row: number, branch: number, isNarrow: boolean,
  ) {
    const y = (index: number) => head + (index + 0.5) * row - (isNarrow ? 24 : 0);
    const wires = rows.map(({ node, depth, from }, i) => {
      const start = bar + depth * branch;
      const path = (o: number) =>
        from === undefined
          ? `M${start},${y(i) + o} H${end}`
          : `M${start - o},${y(from)} V${y(i) + o - CORNER} Q${start - o},${y(i) + o} ${start - o + CORNER},${y(i) + o} H${end}`;
      const status = this._statusOf(node);
      return { node, i, start, status, wire: this._renderWire(path, node, status) };
    });
    return svg`
      ${[...wires].sort((a, b) => DRAW_ORDER[a.status] - DRAW_ORDER[b.status]).map(({ wire }) => wire)}
      ${isNarrow ? nothing : wires.map(({ node, i, start }) => {
        const label = this._breakerOf(node);
        return label === undefined ? nothing : svg`<g class="breaker">
          <rect x=${start + BREAKER.start} y=${y(i) - BREAKER.height / 2}
            width=${BREAKER.width} height=${BREAKER.height} rx="4"></rect>
          <text x=${start + BREAKER.start + BREAKER.width / 2} y=${y(i) + 4}>${label}</text>
        </g>`;
      })}
    `;
  }

  /** The breaker at its own end, not one it inherits */
  private _breakerOf(node: TreeNode): string | undefined {
    if (!node.config?.protection || !node.protectionLabel) return undefined;
    return node.protectionLabel.length > 6 ? "limit" : node.protectionLabel;
  }

  // Supplies

  /** Switches between the supplies and the bar, and the column each is in */
  private _switches({ supplies, upstream }: Board) {
    const beside = [...new Set(supplies.flatMap(({ via }) => via ?? []))].filter((v) => !upstream.includes(v));
    return { beside, columns: Math.max(upstream.length, beside.length > 0 ? 1 : 0) };
  }

  private _supplyText(node: TreeNode): string {
    const load = this._cells!.load.get(node.id)!;
    if (this._hasLive && load.value !== "–") return [load.value, load.sub].filter(Boolean).join(" ");
    if (node.config) return this._hasLive ? "no reading" : (this._breakerOf(node) ?? "");
    const ze = this._cells!.impedance.get(node.id)!;
    return ze.value === "–" ? "Ze not known" : `Ze (L-E) ${ze.value} Ω`;
  }

  private _renderSupplies(board: Board, bar: number, middle: number) {
    const { supplies, upstream } = board;
    const { beside } = this._switches(board);
    const at = supplies.map((supply, i) => ({
      ...supply,
      y: middle + (i - (supplies.length - 1) / 2) * SUPPLY_ROW,
    }));
    const column = (index: number) => SUPPLY_WIDTH + 36 + index * SWITCH_WIDTH;
    const boxes = [
      ...upstream.map((node, i) => ({ node, x: column(i), y: middle })),
      ...beside.map((node) => {
        const ys = at.filter(({ via }) => via === node).map(({ y }) => y);
        return { node, x: column(0), y: ys.reduce((a, b) => a + b, 0) / ys.length };
      }),
    ];
    const first = upstream[0] ?? board.node;
    const straight = (x1: number, x2: number, y: number) => (o: number) => `M${x1},${y + o} H${x2}`;
    const neutral = (node: TreeNode): Status => {
      const status = this._statusOf(node);
      return status === "ok" || status === "none" ? (this._hasLive ? "flow" : "none") : status;
    };
    return svg`
      ${at.map(({ node, via, y }: BoardSupply & { y: number }) => {
        const box = boxes.find((b) => b.node === via);
        const path = box
          ? (o: number) => routePath({ x: 8, y }, { x: box.x, y: box.y }, box.x - 18, o)
          : straight(8, bar, y);
        // The cable from the grid belongs to what it leads to
        return node.config
          ? this._renderWire(path, node, neutral(node), node.source ? -1 : 1)
          : this._renderWire(path, first, neutral(first));
      })}
      ${boxes.map(({ node, x, y }, i) => {
        const next = upstream[i + 1] ?? board.node;
        const path = straight(x, upstream.includes(node) && i + 1 < upstream.length ? column(i + 1) : bar, y);
        return upstream.includes(node)
          ? this._renderWire(path, next, neutral(next))
          : this._renderWire(path, node, neutral(node), -1);
      })}
      ${boxes.map(({ node, x, y }) => this._renderButton(node, svg`
        <rect class="switch" x=${x} y=${y - 17} width="84" height="34" rx="6"></rect>
        <text class="strong" x=${x + 42} y=${y + 4}>${truncate(node.name, 12)}</text>`))}
      ${at.map(({ node, y }) => this._renderButton(node, svg`
        <rect class="area" x="0" y=${y - 26} width=${SUPPLY_WIDTH} height="52"></rect>
        <text class="title start" x="8" y=${y - 12}>${truncate(node.name, 17)}</text>
        <text class="start" x="8" y=${y + 20}>${this._supplyText(node)}</text>`))}
    `;
  }

  private _renderButton(node: TreeNode, content: unknown) {
    const label = `${node.name}, ${this._supplyText(node)}`;
    return svg`<g
      class="supply ${this._selected === node.id ? "selected" : ""}"
      role="button" tabindex="0" aria-label=${label}
      @click=${() => this._choose(node.id)}
      @keydown=${(e: KeyboardEvent) => this._onBoardKey(e, node.id)}
    ><title>${label}</title>${content}</g>`;
  }

  /** Where there is no room for them beside the board */
  private _renderSupplyList(board: Board) {
    const nodes = [...board.supplies.map(({ node }) => node), ...board.upstream, ...this._switches(board).beside];
    return html`<div class="supplies" role="group" aria-label="Supplies">
      ${nodes.map((node) => html`<button type="button" @click=${() => this._choose(node.id)}>
        ${node.name}<small>${this._supplyText(node)}</small>
      </button>`)}
    </div>`;
  }

  // Rows

  private _renderRow(node: TreeNode, isNarrow: boolean) {
    const cable = cableText(node.config);
    const breaker = isNarrow ? this._breakerOf(node) : undefined;
    const isFaded = this._cells!.load.get(node.id)?.faded;
    return html`<div
      class="row ${isFaded ? "faded" : ""} ${this._selected === node.id ? "selected" : ""}"
      role="group" aria-label=${node.name}
    >
      <button type="button" class="name" @click=${() => this._choose(node.id)}>
        <span>${node.name}${breaker ? html` <b class="tag">${breaker}</b>` : nothing}</span>
        <small>${cable ?? (node.config?.plug ? "" : "no cable data")}</small>
      </button>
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
        margin: 8px auto 0;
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
        padding: 4px 8px 4px 12px;
        font-size: 14px;
        text-align: left;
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
      .strong,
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
      .breaker rect,
      .switch {
        fill: var(--card-background-color, #fff);
        stroke: var(--primary-text-color, #212121);
      }
      .strong {
        stroke: none;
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
      .busbar:hover rect,
      .supply:hover .switch,
      .supply.selected .switch {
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
        flex: none;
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
