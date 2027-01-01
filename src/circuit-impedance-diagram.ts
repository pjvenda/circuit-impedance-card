import { LitElement, css, html, nothing, svg, type TemplateResult } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { cableText, linked } from "./base-card";
import {
  CABLE_SIZES,
  FIELDS,
  KIND_NAMES,
  SECTION_HELP,
  SECTION_NAMES,
  SIZE_FIELDS,
  behind,
  cableSize,
  formFrom,
  newValues,
  places,
  sensorNow,
  sensorsFor,
  usualKind,
  withCableSize,
  type Answer,
  type EditItem,
  type Editable,
  type Field,
  type Values,
} from "./edit";
import { formStyles } from "./form-styles";
import { REMOVED, follow, type Hass } from "./installation";
import { RADIUS, cableWidth, layoutTree, routePath, type PlacedNode } from "./layout";
import { buildTree, isRing } from "./model";

/** An item being changed, or added if it has no id */
interface Draft {
  id?: string;
  values: Values;
  /** To tell whether anything was entered */
  original: string;
  /** The installation it was opened from */
  version: string;
  /** A form is never reused for something else, because browsers keep what was chosen in it */
  form: number;
}

type Change = { action: string; [key: string]: unknown };

const truncate = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max - 1)}…` : text;

/**
 * An installation as a diagram on which each part can be selected and changed.
 * The integration checks and saves every change. Fires `installation` with each
 * version of it, or with nothing if there is none to show.
 */
export class CircuitImpedanceDiagram extends LitElement {
  static properties = {
    hass: { attribute: false },
    entry: {},
    _data: { state: true },
    _message: { state: true },
    _draft: { state: true },
    _answer: { state: true },
    _removing: { state: true },
    _wanted: { state: true },
    _isBusy: { state: true },
  };

  declare hass?: Hass;
  /** Not needed if there is only one installation */
  declare entry?: string;
  declare _data?: Editable;
  declare _message?: string;
  declare _draft?: Draft;
  /** A question or problem about `_pending` */
  declare _answer?: Answer;
  declare _removing: boolean;
  /** What to open once the unsaved changes are discarded */
  declare _wanted?: () => void;
  declare _isBusy: boolean;
  private _pending?: Change;
  private _stop?: () => void;
  /** The value of `entry` that is being followed */
  private _following?: string;
  /** Added or changed just now, and selected when it arrives */
  private _next?: string;
  private _forms = 0;

  constructor() {
    super();
    this._removing = false;
    this._isBusy = false;
    this._message = "Loading…";
  }

  connectedCallback(): void {
    super.connectedCallback();
    this._connect();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this._stop?.();
    this._stop = undefined;
  }

  updated(): void {
    if (this._stop && this._following !== this.entry) {
      this._stop();
      this._stop = undefined;
      this._close();
      this._data = undefined;
      this._announce();
    }
    this._connect();
  }

  private _connect(): void {
    if (this._stop || !this.isConnected || !this.hass?.connection) return;
    this._following = this.entry;
    this._stop = follow<Editable>(
      this.hass.connection,
      { type: "circuit_impedance/edit", ...(this.entry ? { entry: this.entry } : {}) },
      (data) => this._receive(data),
      (reason) => {
        this._data = undefined;
        this._message = reason;
        this._announce();
      },
    );
  }

  private _announce(data?: Editable): void {
    this.dispatchEvent(new CustomEvent("installation", { detail: data }));
  }

  private _receive(data: Editable): void {
    this._announce(data.removed ? undefined : data);
    if (data.removed) {
      this._data = undefined;
      this._message = REMOVED;
      return;
    }
    this._message = undefined;
    this._data = data;
    if (this._next !== undefined) this._showNext();
    // Something being changed stays as it is. Saving then says that it is out of date.
    else if (this._draft && !this._isChanged) {
      const { id, original } = this._draft;
      const values = this._item(id)?.values;
      // Left alone unless it changed, so that nobody loses their place in the form
      if (id === undefined || JSON.stringify(values) === original) {
        this._draft = { ...this._draft, version: data.version };
      } else this._open(id);
    }
  }

  private _showNext(): void {
    const id = this._next;
    if (id === undefined || !this._data?.items.some((item) => item.id === id)) return;
    this._next = undefined;
    this._open(id);
  }

  private _item(id?: string | null): EditItem | undefined {
    return this._data?.items.find((item) => item.id === id);
  }

  private get _isChanged(): boolean {
    return !!this._draft && JSON.stringify(this._draft.values) !== this._draft.original;
  }

  // Selecting

  private _close(): void {
    this._draft = this._answer = this._pending = this._wanted = undefined;
    this._removing = false;
  }

  private _open(id: string): void {
    const item = this._item(id);
    this._close();
    if (!item) return;
    const { values } = item;
    this._draft = { id, values, original: JSON.stringify(values), version: this._data!.version, form: ++this._forms };
  }

  private _add(parent: string, kind = usualKind(this._item(parent))): void {
    this._close();
    const values = newValues(kind, parent);
    this._draft = { values, original: JSON.stringify(values), version: this._data!.version, form: ++this._forms };
    void this.updateComplete.then(() =>
      this.renderRoot.querySelector<HTMLElement>("[data-field=name]")?.focus(),
    );
  }

  /** Never drops what somebody entered without asking */
  private _leave(next: () => void): void {
    if (this._isBusy) return;
    if (this._isChanged) this._wanted = next;
    else next();
  }

  private _onKey(event: KeyboardEvent, act: () => void): void {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    act();
  }

  // Saving

  private async _send(change: Change, after?: () => void): Promise<void> {
    if (!this.hass?.callWS || !this._data || this._isBusy) return;
    this._isBusy = true;
    this._answer = undefined;
    this._pending = change;
    const version = this._draft?.version ?? this._data.version;
    let answer: Answer;
    try {
      answer = await this.hass.callWS<Answer>({
        type: "circuit_impedance/change",
        entry: this._data.entry,
        version,
        ...change,
      });
    } catch (error) {
      answer = { problems: [(error as Error)?.message ?? "It could not be saved"] };
    }
    this._isBusy = false;
    if (!answer.saved) {
      this._answer = answer;
      return;
    }
    this._close();
    if (after) after();
    else {
      this._next = answer.item;
      this._showNext();
    }
  }

  private _save(another = false): void {
    const { id, values } = this._draft!;
    const kind = values["kind"] as string;
    const item = this._item(id);
    const fields = item?.parent === null ? item.fields : this._data!.kinds[kind]!.fields;
    const form = formFrom(values, fields);
    const change = id === undefined ? { action: "add", form: { ...form, kind } } : { action: "put", item: id, form };
    const parent = values["connected_to"] as string;
    void this._send(change, another ? () => this._add(parent, kind) : undefined);
  }

  private _set(section: string, name: string, value: unknown): void {
    const { values } = this._draft!;
    const change = section
      ? { [section]: { ...(values[section] as Values | undefined), [name]: value } }
      : { [name]: value };
    this._draft = { ...this._draft!, values: { ...values, ...change } };
  }

  // Drawing

  render() {
    if (!this._data) return html`<p class="message" role="status">${this._message}</p>`;
    if (this._data.items.length === 0) {
      return html`<div class="message">
        <p>Nothing has been entered yet. Enter only what you know: a list of circuit names is enough to begin with.</p>
        <button type="button" class="main" ?disabled=${this._isBusy} @click=${() => this._send({ action: "start" })}>
          Start with a consumer unit and grid
        </button>
        ${this._renderAnswer()}
      </div>`;
    }
    return html`
      <p class="hint">
        Select a circle or cable to change it. <b>+</b> connects something new to it. <b>?</b> marks
        something missing or guessed. Thicker lines are larger cables, and a double line is a ring. Changes are saved for every card that shows this installation.
      </p>
      ${this._renderDiagram()} ${this._draft ? keyed(this._draft.form, this._renderDraft(this._draft)) : nothing}
      ${this._draft ? nothing : this._renderAnswer()}
    `;
  }

  private _renderDiagram() {
    let tree;
    try {
      tree = buildTree({ type: "", ...this._data!.config! }, true);
    } catch (error) {
      // The forms can still put it right
      return html`<p class="problem">This cannot be drawn: ${(error as Error).message}</p>`;
    }
    const { nodes, width, height } = layoutTree(tree);
    const grid = this._data!.items.find(({ kind }) => kind === "grid");
    const itemOf = ({ node }: PlacedNode) => (node.id ? this._item(node.id) : grid);
    // The cable from the grid belongs to the grid, not to what it leads to
    const linkItem = (placed: PlacedNode) =>
      placed.parent?.node === tree ? grid : itemOf(placed);
    const selected = this._draft?.id;
    // The selected link is drawn last, because links share their first part
    const links = nodes
      .filter((placed) => placed.link)
      .sort((a, b) => Number(linkItem(a)?.id === selected) - Number(linkItem(b)?.id === selected));
    return html`<div class="scroll">
      <svg
        viewBox="0 0 ${width + 30} ${height}"
        style="min-width:${width * 0.7}px;max-width:${width * 1.2}px"
        role="group"
        aria-label="Diagram of ${this._data!.title}"
      >
        ${links.map((placed) => this._renderLink(placed, linkItem(placed)))}
        ${nodes.map((placed) => this._renderNode(placed, itemOf(placed)))}
      </svg>
    </div>`;
  }

  private _renderLink({ link, node }: PlacedNode, item?: EditItem) {
    if (!link) return nothing;
    const path = (offset = 0) => routePath(link.from, link.to, link.bend, offset);
    const hasLegs = isRing(node.config);
    const width = cableWidth(node.config);
    const side = width / 2 + 1.5;
    const { start, end, y } = link.label;
    const text = cableText(node.config);
    const hasCable = !!item?.fields["cable"];
    return svg`<g
      class="link ${hasLegs ? "legs" : ""} ${item && item.id === this._draft?.id ? "selected" : ""}"
      aria-hidden="true"
      style="--width:${width}px"
      @click=${() => item && this._leave(() => this._open(item.id))}
    >
      ${(hasLegs ? [-side, side] : [0]).map((offset) => svg`<path class="line" d=${path(offset)}></path>`)}
      <path class="hit" d=${path()}></path>
      ${hasCable ? svg`<text x=${(start + end) / 2 + 8} y=${y - 9}>${text ?? "no cable data"}</text>` : nothing}
    </g>`;
  }

  /** Nothing is known about its cable, so there is no Zs from here on */
  private _lacksCable(item: EditItem): boolean {
    const { config } = this._data!;
    // The card has the cable of the grid on what it leads to
    const link =
      item.kind === "grid"
        ? config?.nodes.find((node) => node.parent === undefined)
        : [...(config?.nodes ?? []), ...(config?.sources ?? [])].find(({ id }) => id === item.id);
    return !!item.fields["cable"] && !!link?.missing;
  }

  private _renderNode({ node, x, y }: PlacedNode, item?: EditItem) {
    if (!item) {
      // Without a grid, the diagram still starts where one would be
      const add = () => this._leave(() => this._add(this._data!.items[0]!.id, "grid"));
      return svg`<g class="node absent" role="button" tabindex="0" aria-label="No grid. Add one"
        @click=${add} @keydown=${(e: KeyboardEvent) => this._onKey(e, add)}>
        <circle class="ring" cx=${x} cy=${y} r=${RADIUS}></circle>
        <text class="value" x=${x} y=${y + 5}>+ Grid</text>
      </g>`;
    }
    const kind = KIND_NAMES[item.kind]!;
    const breaker = item.fields["breaker"] && item.values["breaker"] as Values | undefined;
    const rating = breaker?.["rating"] ? `${breaker["type"] ?? ""}${breaker["rating"]}${breaker["type"] ? "" : " A"}` : undefined;
    const open = () => this._leave(() => this._open(item.id));
    const add = () => this._leave(() => this._add(item.id));
    const isSelected = item.id === this._draft?.id;
    const isParent = this._draft?.id === undefined && this._draft?.values["connected_to"] === item.id;
    const badge = (dy: number, text: string, title: string) => svg`<g>
      <title>${title}</title>
      <circle class="badge" cx=${x + RADIUS * 0.75} cy=${y + dy} r="9"></circle>
      <text class="badge-text" x=${x + RADIUS * 0.75} y=${y + dy + 4}>${text}</text>
    </g>`;
    const isIncomplete = item.notes.length > 0 || this._lacksCable(item);
    const label = [
      item.name,
      `${kind.name}${rating ? `, ${rating}` : ""}`,
      isIncomplete && "something is missing or guessed",
      item.discrepancies.length > 0 && "some values do not usually go together",
    ].filter(Boolean).join(", ");
    return svg`
      <g
        class="node ${isSelected ? "selected" : ""} ${isParent ? "parent" : ""}"
        role="button" tabindex="0" aria-label=${label} aria-pressed=${isSelected ? "true" : "false"}
        @click=${open} @keydown=${(e: KeyboardEvent) => this._onKey(e, open)}
      >
        <title>${label}</title>
        <circle class="ring" cx=${x} cy=${y} r=${RADIUS}></circle>
        <text class="value ${!rating && kind.short.length > 6 ? "long" : ""}" x=${x} y=${rating ? y + 1 : y + 4}>${rating ?? kind.short}</text>
        ${rating ? svg`<text class="kind" x=${x} y=${y + 14}>${kind.short}</text>` : nothing}
        ${isIncomplete ? badge(RADIUS * 0.75, "?", "Something is missing or guessed") : nothing}
        ${item.discrepancies.length > 0 ? badge(-RADIUS * 0.75, "!", "Some values do not usually go together") : nothing}
        <text class="name" x=${x} y=${y + RADIUS + 19}>${truncate(node.name, 24)}</text>
      </g>
      ${
        this._data!.kinds[item.kind]?.connects
          ? svg`<g class="plus" role="button" tabindex="0" aria-label="Connect something to ${item.name}"
              @click=${add} @keydown=${(e: KeyboardEvent) => this._onKey(e, add)}>
              <title>Connect something to ${item.name}</title>
              <circle class="hit" cx=${x + RADIUS + 12} cy=${y} r="16"></circle>
              <circle class="dot" cx=${x + RADIUS + 12} cy=${y} r="10"></circle>
              <path d="M${x + RADIUS + 7},${y} h10 m-5,-5 v10"></path>
            </g>`
          : nothing
      }
    `;
  }

  // The form

  private _renderDraft(draft: Draft) {
    const item = this._item(draft.id);
    const kind = draft.values["kind"] as string;
    const info = this._data!.kinds[kind]!;
    const fields = item?.parent === null ? item.fields : info.fields;
    const isNew = draft.id === undefined;
    const move = (by: number) => this._send({ action: "move", item: draft.id, by });
    const isLocked = this._isBusy || this._isChanged;
    return html`
      <form
        class="form"
        @submit=${(e: Event) => {
          e.preventDefault();
          this._save();
        }}
      >
        <div class="title">
          <h3>${isNew ? `Connect something to ${this._item(draft.values["connected_to"] as string)?.name ?? ""}` : item?.name}</h3>
          ${
            item
              ? html`<div class="tools">
                  ${item.up || item.down
                    ? html`<button type="button" ?disabled=${isLocked || !item.up} @click=${() => move(-1)}>Move up</button>
                        <button type="button" ?disabled=${isLocked || !item.down} @click=${() => move(1)}>Move down</button>`
                    : nothing}
                  ${info.connects
                    ? html`<button type="button" ?disabled=${this._isBusy} @click=${() => this._leave(() => this._add(item.id))}>Connect something</button>`
                    : nothing}
                  ${item.parent !== null
                    ? html`<button type="button" class="danger" ?disabled=${isLocked} @click=${() => (this._removing = true)}>Remove</button>`
                    : nothing}
                </div>`
              : nothing
          }
        </div>
        ${this._removing && item ? this._renderRemove(item) : nothing}
        <div class="fields">
          ${(isNew ? ["name", "kind", "connected_to"] : [])
            .concat(fields[""]!.filter((name) => !isNew || !["name", "kind", "connected_to"].includes(name)))
            .filter((name) => name !== "notes")
            .map((name) => this._renderField("", name, kind, isNew))}
        </div>
        ${isNew ? html`<p class="help">${KIND_NAMES[kind]!.help} Leave anything you do not know empty.</p>` : nothing}
        ${Object.entries(fields).map(([section, names]) =>
          section === "" ? nothing : this._renderSection(section, names, kind, isNew),
        )}
        <div class="fields">${this._renderField("", "notes", kind, isNew)}</div>
        ${item && (item.calculated.length + item.notes.length + item.discrepancies.length > 0 || this._lacksCable(item)) ? this._renderNotes(item) : nothing}
        ${this._renderAnswer()}
        ${
          this._wanted
            ? html`<div class="ask" role="alert">
                <p>You have not saved your changes${item ? ` to ${item.name}` : ""}.</p>
                <button type="button" @click=${() => this._wanted!()}>Discard them</button>
                <button type="button" @click=${() => (this._wanted = undefined)}>Keep editing</button>
              </div>`
            : nothing
        }
        <div class="actions">
          <button type="submit" class="main" ?disabled=${this._isBusy || (!isNew && !this._isChanged)}>
            ${isNew ? "Add" : "Save"}
          </button>
          ${isNew ? html`<button type="button" ?disabled=${this._isBusy} @click=${() => this._save(true)}>Add, then another</button>` : nothing}
          <button type="button" ?disabled=${this._isBusy} @click=${() => this._close()}>${isNew || this._isChanged ? "Cancel" : "Close"}</button>
        </div>
      </form>
    `;
  }

  /** Open if something was entered there, or it is where most people begin */
  private _renderSection(section: string, names: string[], kind: string, isNew: boolean) {
    const original = JSON.parse(this._draft!.original) as Values;
    const entered = Object.entries((original[section] as Values | undefined) ?? {}).some(
      ([name, value]) => names.includes(name) && !["unknown", "usual", false].includes(value as string),
    );
    const isFirst = isNew ? ["cable", "breaker"].includes(section) : section === "sensors" && kind === "grid";
    const help = SECTION_HELP[section];
    return html`<details ?open=${entered || isFirst}>
      <summary>${SECTION_NAMES[section]}</summary>
      ${help ? html`<p class="help">${help}</p>` : nothing}
      <div class="fields">
        ${names.map((name) => html`
          ${section === "cable" && name === SIZE_FIELDS[0] && kind !== "grid" ? this._renderCableSize() : nothing}
          ${this._hasField(section, name, kind) ? this._renderField(section, name, kind, isNew) : nothing}
        `)}
      </div>
    </details>`;
  }

  /** The sizes are chosen together, unless they are not a usual pair. Meter tails are not twin and earth. */
  private _hasField(section: string, name: string, kind: string): boolean {
    if (section !== "cable" || !SIZE_FIELDS.includes(name) || kind === "grid") return true;
    return cableSize((this._draft!.values["cable"] as Values | undefined) ?? {}) === "other";
  }

  private _renderCableSize() {
    const cable = (this._draft!.values["cable"] as Values | undefined) ?? {};
    const current = cableSize(cable);
    return html`<label>Cable size
      <select data-field="cable.size" @change=${(e: Event) => this._set("", "cable", withCableSize(cable, (e.target as HTMLSelectElement).value))}>
        ${CABLE_SIZES.map(([v, text]) => html`<option value=${v} .selected=${v === current}>${text}</option>`)}
      </select>
      <small>
        T&amp;E is flat twin and earth. Its earth size follows from the <a href="https://datasheet.prysmian.com/pdf/datasheet/en-GB/312416/GB00_6242Y" target="_blank" rel="noreferrer">Prysmian 6242Y datasheet</a>.
        Older cable may differ. For that, and for any other type of cable, choose Other sizes.
      </small>
    </label>`;
  }

  private _renderField(section: string, name: string, kind: string, isNew: boolean) {
    const field = FIELDS[section]?.[name];
    if (!field) return nothing;
    const { values, id } = this._draft!;
    const value = (section ? (values[section] as Values | undefined) : values)?.[name];
    const set = (next: unknown) => this._set(section, name, next);
    const label = field.unit ? `${field.label} (${field.unit})` : field.label;
    const help = field.help ? html`<small>${field.help}</small>` : nothing;
    const key = section ? `${section}.${name}` : name;
    if (field.type === "yes") {
      return html`<label class="yes">
        <input type="checkbox" data-field=${key} .checked=${!!value} @change=${(e: Event) => set((e.target as HTMLInputElement).checked)} />
        <span>${label}${help}</span>
      </label>`;
    }
    if (field.type === "entity" || field.type === "entities") {
      return this._renderSensors(name, key, label, help, field, value, set);
    }
    if (field.type === "choice") {
      const kinds = isNew ? Object.keys(KIND_NAMES) : this._data!.kinds[kind]!.becomes;
      const options =
        name === "kind"
          ? kinds.map((k) => [k, KIND_NAMES[k]!.name] as const)
          : name === "connected_to"
            ? places(this._data!, id)
            : [["", ""] as const, ...field.options!].filter(([v]) => v !== "" || !["shape", "backup", "supply", "load"].includes(name));
      const current = value === undefined ? "" : String(value);
      const all = options.some(([v]) => v === current) ? options : [...options, [current, current] as const];
      return html`<label>${label}
        <select data-field=${key} @change=${(e: Event) => set((e.target as HTMLSelectElement).value || undefined)}>
          ${all.map(([v, text]) => html`<option value=${v} .selected=${v === current}>${text}</option>`)}
        </select>${help}
      </label>`;
    }
    if (field.type === "suggest") {
      const known = field.options!;
      const name = known.find(([v]) => v === value)?.[1] ?? String(value ?? "");
      return html`<label>${label}
        <input type="text" list="${key}-list" data-field=${key} .value=${name} @change=${(e: Event) => {
          const text = (e.target as HTMLInputElement).value.trim();
          set((known.find(([, l]) => l.toLowerCase() === text.toLowerCase())?.[0] ?? text) || undefined);
        }} />
        <datalist id="${key}-list">${known.map(([, l]) => html`<option value=${l}></option>`)}</datalist>${help}
      </label>`;
    }
    if (field.type === "long") {
      return html`<label class="wide">${label}
        <textarea rows="2" data-field=${key} .value=${String(value ?? "")} @input=${(e: Event) => set((e.target as HTMLTextAreaElement).value || undefined)}></textarea>
      </label>`;
    }
    const isNumber = field.type === "number";
    return html`<label>${label}
      <input
        type=${field.type}
        data-field=${key}
        step=${isNumber ? "any" : nothing}
        min=${isNumber && !field.signed ? "0" : nothing}
        ?required=${key === "name"}
        .value=${String(value ?? "")}
        @input=${(e: Event) => {
          const input = e.target as HTMLInputElement;
          set(input.value === "" ? undefined : isNumber ? input.valueAsNumber : input.value);
        }}
      />${help}
    </label>`;
  }

  /** One box for each sensor, and an empty one to add another */
  private _renderSensors(
    name: string, key: string, label: string, help: TemplateResult | typeof nothing,
    field: Field, value: unknown, set: (value: unknown) => void,
  ) {
    const states = this.hass?.states ?? {};
    const isList = field.type === "entities";
    const chosen = (Array.isArray(value) ? value : value ? [value] : []) as string[];
    const boxes = isList || chosen.length === 0 ? [...chosen, ""] : chosen;
    const change = (index: number, id: string) => {
      const next = boxes.map((old, i) => (i === index ? id.trim() : old)).filter(Boolean);
      set(next.length === 0 ? undefined : isList ? next : next[0]);
    };
    return html`<div class="sensors" role="group" aria-label=${label}>
      <span>${label}</span>
      ${boxes.map(
        (id, i) => html`<input
            type="text"
            list="${key}-list"
            data-field=${i === 0 ? key : `${key}.${i}`}
            aria-label=${i === 0 ? label : `${label}, sensor ${i + 1}`}
            placeholder=${i === 0 ? "Choose a sensor" : name === "voltage" ? "Add another, to use the lowest" : "Add another, to add them up"}
            .value=${id}
            @change=${(e: Event) => change(i, (e.target as HTMLInputElement).value)}
          />${id ? html`<small>${sensorNow(id, states)}</small>` : nothing}`,
      )}
      <datalist id="${key}-list">
        ${sensorsFor(name, states).map(([id, text]) => html`<option value=${id}>${text}</option>`)}
      </datalist>
      ${help}
    </div>`;
  }

  private _renderNotes(item: EditItem) {
    const list = (title: string, texts: string[]) =>
      texts.length > 0
        ? html`<h4>${title}</h4><ul>${texts.map((text) => html`<li>${linked(text)}</li>`)}</ul>`
        : nothing;
    return html`<div class="notes">
      ${list("Worked out so far, as an estimate", item.calculated)}
      ${list("Entered values that do not usually go together", item.discrepancies)}
      ${list("Guesses and gaps", [
        ...(this._lacksCable(item)
          ? ["What its cable adds to Zs is not known. Enter its size and length, or R1+R2 from a test"]
          : []),
        ...item.notes,
      ])}
      <p>Guesses are not recommendations. A qualified electrician should decide on any work.</p>
    </div>`;
  }

  private _renderRemove(item: EditItem) {
    const names = behind(this._data!, item.id);
    const remove = (withConnected: boolean) =>
      this._send({ action: "remove", item: item.id, with_connected: withConnected });
    const above = this._item(item.parent)?.name;
    return html`<div class="ask" role="alert">
      <p>Remove ${item.name}?${names.length > 0 ? ` Connected to it: ${names.join(", ")}.` : ""}</p>
      ${
        names.length > 0
          ? html`<button type="button" ?disabled=${this._isBusy} @click=${() => remove(false)}>Remove, and connect the rest to ${above}</button>
              <button type="button" class="danger" ?disabled=${this._isBusy} @click=${() => remove(true)}>Remove all of them</button>`
          : html`<button type="button" class="danger" ?disabled=${this._isBusy} @click=${() => remove(false)}>Remove</button>`
      }
      <button type="button" @click=${() => (this._removing = false)}>Keep</button>
    </div>`;
  }

  /** Problems, or a question to answer before the change is saved */
  private _renderAnswer() {
    const { problems, clears, resumes, stale } = this._answer ?? {};
    const again = (more: Values) => this._send({ ...this._pending!, ...more });
    const cancel = html`<button type="button" @click=${() => (this._answer = undefined)}>Cancel</button>`;
    if (problems) {
      return html`<div class="ask problem" role="alert">
        <p>To put right:</p>
        <ul>${problems.map((text) => html`<li>${text}</li>`)}</ul>
      </div>`;
    }
    if (clears) {
      return html`<div class="ask" role="alert">
        <p>
          The load steps collected for ${clears.join(", ")} no longer apply after this change. They will be
          deleted, and a resistance is unknown until there are enough new ones.
        </p>
        <button type="button" class="danger" @click=${() => again({ clear: true })}>Save and delete them</button>${cancel}
      </div>`;
    }
    if (resumes) {
      return html`<div class="ask" role="alert">
        <p>
          There are load steps from before for ${resumes.join(", ")}. Keep them only if it is still in the
          same place and the wiring has not been changed.
        </p>
        <button type="button" @click=${() => again({ steps: "keep" })}>Keep them</button>
        <button type="button" class="danger" @click=${() => again({ steps: "clear" })}>Delete them and start again</button>${cancel}
      </div>`;
    }
    if (stale) {
      const id = this._draft?.id;
      return html`<div class="ask problem" role="alert">
        <p>The installation was changed somewhere else meanwhile, so nothing was saved.</p>
        <button type="button" @click=${() => (id === undefined ? this._close() : this._open(id))}>
          Discard my changes and show the latest
        </button>
      </div>`;
    }
    return nothing;
  }

  static styles = [
    formStyles,
    css`
      :host {
        display: block;
        color: var(--primary-text-color, #212121);
      }
      .message,
      .hint {
        margin: 0;
        padding: 12px 16px;
      }
      .hint {
        font-size: 12px;
        color: var(--secondary-text-color, #666);
      }
      .help {
        margin: 4px 0 8px;
      }
      .scroll {
        overflow-x: auto;
        padding: 0 8px 8px;
      }
      .scroll svg {
        display: block;
        width: 100%;
        margin: 0 auto;
      }
      .link,
      .node,
      .plus {
        cursor: pointer;
        outline: none;
      }
      .line {
        fill: none;
        stroke: var(--secondary-text-color, #666);
        stroke-width: var(--width);
      }
      .link:hover .line,
      .link.selected .line {
        stroke: var(--primary-color, #03a9f4);
        stroke-width: calc(var(--width) + 2px);
      }
      .link.legs:hover .line,
      .link.legs.selected .line {
        stroke-width: calc(var(--width) + 1px);
      }
      path.hit {
        fill: none;
        stroke: transparent;
        stroke-width: 18;
        pointer-events: stroke;
      }
      circle.hit {
        fill: transparent;
      }
      .ring,
      .badge {
        fill: var(--card-background-color, #fff);
        stroke: var(--secondary-text-color, #666);
        stroke-width: 3;
      }
      .badge {
        stroke-width: 2;
      }
      .absent .ring {
        stroke-dasharray: 5 5;
      }
      .node:hover .ring,
      .node:focus-visible .ring,
      .node.parent .ring {
        stroke: var(--primary-color, #03a9f4);
      }
      .node.selected .ring {
        stroke: var(--primary-color, #03a9f4);
        stroke-width: 6;
      }
      .dot {
        fill: var(--primary-color, #03a9f4);
      }
      .plus path {
        stroke: var(--text-primary-color, #fff);
        stroke-width: 2;
      }
      .plus:hover .dot,
      .plus:focus-visible .dot {
        stroke: var(--primary-text-color, #212121);
        stroke-width: 2;
      }
      text {
        font-family: inherit;
        font-size: 11px;
        text-anchor: middle;
        fill: var(--secondary-text-color, #666);
        paint-order: stroke;
        stroke: var(--card-background-color, #fff);
        stroke-width: 3px;
      }
      .value,
      .name,
      .badge-text {
        fill: var(--primary-text-color, #212121);
      }
      .value {
        font-size: 14px;
        font-weight: 600;
      }
      .value.long {
        font-size: 11px;
      }
      .kind {
        font-size: 9px;
      }
      .name {
        font-size: 13px;
      }
      .badge-text {
        font-weight: 700;
        stroke: none;
      }
      .form {
        padding: 12px 16px 16px;
        border-top: 1px solid var(--divider-color, #ddd);
      }
      .title,
      .tools,
      .actions {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        align-items: center;
      }
      .title {
        justify-content: space-between;
        margin-bottom: 8px;
      }
      h3 {
        margin: 0;
        font-size: 17px;
        font-weight: 500;
      }
      .actions {
        margin-top: 16px;
      }
      .notes p {
        font-size: 12px;
        color: var(--secondary-text-color, #666);
      }
    `,
  ];
}
