import { css, html, nothing } from "lit";
import {
  InstallationCard,
  STATUS_MARK,
  cableText,
  signed,
  type NodeView,
} from "./base-card";
import { boardLayout, type BoardRow } from "./board";
import type { TreeNode, View } from "./types";

export const BOARD_TYPE = "circuit-impedance-board-card";

/** One quantity of one item. Selecting it shows the details of that view. */
interface Cell {
  view: View;
  label: string;
  value: string;
  /** Each part stays on one line */
  sub?: string[];
  ratio?: number;
  status: NodeView["status"];
  isMeasured?: boolean;
  guess?: string;
  description: string;
}

const COLUMNS = [
  { label: "Zs (L-E), Ω", isLive: false },
  { label: "Load", isLive: true },
  { label: "Drop", isLive: true },
  { label: "Voltage, V", isLive: true },
];

/** The consumer unit as a list: one row for each circuit, all quantities side by side */
export class CircuitImpedanceBoardCard extends InstallationCard {
  protected _showsEveryView = true;
  private _cells?: Record<View, Map<string, NodeView>>;

  getCardSize(): number {
    return (this._layout?.nodes.length ?? 4) + 2;
  }

  willUpdate(): void {
    super.willUpdate();
    if (!this._layout) return;
    this._cells = {
      impedance: this._viewsOf("impedance"),
      load: this._viewsOf("load"),
      voltage: this._viewsOf("voltage"),
    };
  }

  /** Whether anything live can be shown. Zs needs no sensors. */
  private get _hasLive(): boolean {
    return this._entities.length > 0;
  }

  render() {
    if (this._message) return this._renderMessage();
    if (!this._config || !this._tree || !this._cells) return nothing;
    const { supplies, boards } = boardLayout(this._tree);
    const columns = COLUMNS.filter(({ isLive }) => !isLive || this._hasLive);
    const span = columns.length + 2;
    return html`
      <ha-card .header=${this._config.title}>
        ${this._renderNotices()}
        <div class="fit">
          <table class="board">
            <thead>
              <tr>
                <th scope="col">Breaker</th>
                <th scope="col">Circuit</th>
                ${columns.map(({ label }) => html`<th scope="col" class="quantity">${label}</th>`)}
              </tr>
            </thead>
            <tbody class="section">
              <tr class="heading"><th scope="rowgroup" colspan=${span}>Supplies</th></tr>
              ${supplies.map((row) => this._renderRow(row, span))}
            </tbody>
            ${boards.map(
              ({ node, rows }) => html`<tbody class="section">
                <tr class="heading"><th scope="rowgroup" colspan=${span}>${node.name}</th></tr>
                ${this._renderRow({ node, depth: 0 }, span, "Incoming")}
                ${rows.map((row) => this._renderRow(row, span))}
              </tbody>`,
            )}
          </table>
        </div>
        <p class="key">
          M: measured. ≈: estimate or guess. ≥: at least. Select a value for its details. Estimates only, not a
          substitute for inspection and testing.
        </p>
      </ha-card>
    `;
  }

  private _renderRow({ node, depth }: BoardRow, span: number, name = node.name) {
    const cable = cableText(node.config);
    const isSelected = this._selected === node.id;
    const placed = isSelected && this._layout!.nodes.find((n) => n.node === node);
    const own = node.config?.protection ? node.protectionLabel : undefined;
    const cells = this._cellsOf(node);
    const isFaded = this._cells!.load.get(node.id)?.faded;
    return html`
      <tr class="row ${isFaded ? "faded" : ""}">
        <td class="breaker">${own ? html`<span>${own}</span>` : nothing}</td>
        <th scope="row" class="name" style="--depth:${depth}">
          ${depth > 0 ? html`<span class="branch" aria-hidden="true"></span>` : nothing}
          <span>${name}${cable ? html`<small>${cable}</small>` : nothing}</span>
        </th>
        ${cells.map((cell) => this._renderCell(node, cell))}
      </tr>
      ${
        placed
          ? html`<tr class="open"><td colspan=${span}>${this._renderSelected(placed)}</td></tr>`
          : nothing
      }
    `;
  }

  private _renderCell(node: TreeNode, cell: Cell) {
    const isSelected = this._selected === node.id && this._open === cell.label;
    const mark = STATUS_MARK[cell.status];
    const text = `${node.name}, ${cell.label}: ${cell.description}${cell.guess ? `. ${cell.guess}` : ""}`;
    return html`<td class="quantity" data-label=${cell.label}>
      <button
        type="button"
        class="cell ${cell.status}"
        title=${text}
        aria-label=${text}
        aria-expanded=${isSelected ? "true" : "false"}
        @click=${() => this._toggle(node.id, cell)}
      >
        <span class="value">
          ${cell.isMeasured ? html`<b class="measured">M</b>` : nothing}${cell.value}${
            mark ? html` <b class="mark">${mark}</b>` : nothing
          }${cell.guess ? html` <b class="guess">?</b>` : nothing}
        </span>
        ${cell.sub?.length ? html`<small>${cell.sub.map((part) => html`<span>${part}</span> `)}</small>` : nothing}
        ${
          cell.ratio === undefined
            ? nothing
            : html`<i class="bar" style="--share:${Math.min(1, cell.ratio)}"></i>`
        }
      </button>
    </td>`;
  }

  /** The quantity whose details are open. Drop and voltage share a view. */
  private _open?: string;

  private _toggle(id: string, cell: Cell): void {
    const isOpen = this._selected === id && this._open === cell.label;
    this._open = isOpen ? undefined : cell.label;
    this._selected = isOpen ? undefined : id;
    this._view = cell.view;
    this.requestUpdate();
  }

  private _cellsOf(node: TreeNode): Cell[] {
    const [zs, load, volts] = (["impedance", "load", "voltage"] as const).map(
      (view) => this._cells![view].get(node.id)!,
    ) as [NodeView, NodeView, NodeView];
    const cells: Cell[] = [
      {
        view: "impedance",
        label: COLUMNS[0]!.label,
        value: zs.value,
        sub: zs.sub ? [zs.sub] : [],
        ratio: zs.ratio,
        status: zs.status,
        isMeasured: zs.badge === "M",
        guess: zs.guess,
        description: zs.description,
      },
    ];
    if (!this._hasLive) return cells;
    // Power, as in the Load view, with the current its status is based on
    const doing = load.sub && !["used", "no reading"].includes(load.sub) ? load.sub : undefined;
    cells.push({
      view: "load",
      label: COLUMNS[1]!.label,
      value: load.value,
      sub: load.top ? [...(doing ? [doing] : []), load.top] : load.sub ? [load.sub] : [],
      ratio: load.ratio,
      status: load.status,
      description: load.description,
    });
    const at = this._voltages?.nodes.get(node.id);
    const isKnown = at?.drop !== undefined && at.volts !== undefined && !this._isOrigin(node);
    const percent = isKnown ? `${at.isDropGuess ? "≈" : ""}${signed(-at.dropShare! * 100)}%` : "–";
    cells.push(
      {
        view: "voltage",
        label: COLUMNS[2]!.label,
        value: percent,
        sub: isKnown ? [`${signed(-at.drop!)} V`] : [],
        ratio: isKnown ? at.ratio : undefined,
        status: isKnown ? at.status : "none",
        description: isKnown ? `${percent} from ${this._originName(node)}` : "Not known",
      },
      {
        view: "voltage",
        label: COLUMNS[3]!.label,
        value: volts.value,
        sub: volts.sub && !/volts|%$/.test(volts.sub) ? [volts.sub] : [],
        status: volts.value === "–" ? "none" : "flow",
        isMeasured: volts.badge === "M",
        description: volts.description,
      },
    );
    return cells;
  }

  static styles = [
    InstallationCard.styles,
    css`
      .fit {
        container-type: inline-size;
        padding: 8px 16px 0;
      }
      .board {
        width: 100%;
        border-collapse: collapse;
      }
      .board thead th {
        padding: 4px;
        font-size: 12px;
        font-weight: 400;
        text-align: left;
        color: var(--secondary-text-color, #666);
      }
      .board thead th.quantity {
        text-align: center;
      }
      .heading th {
        padding: 14px 4px 6px;
        font-size: 15px;
        font-weight: 500;
        text-align: left;
        border-bottom: 3px solid var(--secondary-text-color, #666);
      }
      .row > * {
        padding: 6px 4px;
        border-bottom: 1px solid var(--divider-color, #ddd);
      }
      .breaker {
        width: 60px;
      }
      .breaker span {
        display: inline-block;
        min-width: 34px;
        padding: 3px 6px;
        font-size: 12px;
        font-weight: 600;
        text-align: center;
        border: 1px solid var(--primary-text-color, #212121);
        border-radius: 4px;
      }
      .name {
        position: relative;
        padding-left: calc(4px + var(--depth) * 22px);
        font-size: 14px;
        font-weight: 400;
        text-align: left;
      }
      .branch {
        position: absolute;
        top: 0;
        left: calc(var(--depth) * 22px - 12px);
        width: 10px;
        height: 50%;
        border: solid var(--secondary-text-color, #666);
        border-width: 0 0 1px 1px;
      }
      small {
        display: block;
        font-size: 11px;
        font-weight: 400;
        color: var(--secondary-text-color, #666);
      }
      small span {
        white-space: nowrap;
      }
      td.quantity {
        width: 104px;
      }
      .cell {
        position: relative;
        box-sizing: border-box;
        width: 100%;
        min-height: 44px;
        padding: 4px 6px 7px;
        overflow: hidden;
        font: inherit;
        color: var(--primary-text-color, #212121);
        text-align: center;
        background: none;
        border: 1px solid var(--divider-color, #ddd);
        border-radius: 8px;
        cursor: pointer;
      }
      .cell.ok,
      .cell.warn,
      .cell.over {
        border-color: var(--status);
      }
      .cell.over {
        border-width: 2px;
      }
      .cell:hover,
      .cell:focus-visible,
      .cell[aria-expanded="true"] {
        outline: 2px solid var(--primary-color, #03a9f4);
        outline-offset: 0;
      }
      .value {
        font-size: 14px;
        font-weight: 600;
        white-space: nowrap;
      }
      .measured {
        margin-right: 4px;
        padding: 0 3px;
        font-size: 10px;
        border: 1px solid var(--primary-color, #03a9f4);
        border-radius: 6px;
      }
      .guess {
        padding: 0 4px;
        font-size: 10px;
        border: 1px solid var(--secondary-text-color, #666);
        border-radius: 6px;
      }
      .bar {
        position: absolute;
        bottom: 0;
        left: 0;
        width: calc(var(--share) * 100%);
        height: 4px;
        background: var(--status);
      }
      .faded .cell,
      .faded .name > span:last-child {
        opacity: 0.55;
      }
      .open > td {
        padding: 0 0 8px;
        border-bottom: 1px solid var(--divider-color, #ddd);
      }
      .key {
        margin: 0;
        padding: 10px 16px 14px;
        font-size: 12px;
        color: var(--secondary-text-color, #666);
      }
      /* On a phone, the values go under the name instead of beside it */
      @container (max-width: 620px) {
        .board,
        .board tbody.section,
        .heading,
        .heading th,
        .open,
        .open > td {
          display: block;
        }
        .board thead {
          display: none;
        }
        .row {
          display: grid;
          grid-template-columns: repeat(4, 1fr);
          gap: 4px;
          padding: 8px 0;
          border-bottom: 1px solid var(--divider-color, #ddd);
        }
        .row > * {
          padding: 0;
          border: 0;
        }
        .row .name {
          grid-column: 1 / 4;
          grid-row: 1;
          padding-left: calc(var(--depth) * 18px);
        }
        .row .branch {
          left: calc(var(--depth) * 18px - 12px);
        }
        .row .breaker {
          grid-column: 4;
          grid-row: 1;
          width: auto;
          text-align: right;
        }
        td.quantity {
          width: auto;
          min-width: 0;
        }
        td.quantity::before {
          display: block;
          font-size: 10px;
          text-align: center;
          color: var(--secondary-text-color, #666);
          margin-bottom: 2px;
          content: attr(data-label);
        }
        .cell {
          padding-inline: 2px;
        }
        .value {
          font-size: 13px;
        }
      }
    `,
  ];
}
