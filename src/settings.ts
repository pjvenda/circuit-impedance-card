import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import type { Editable } from "./edit";
import type { Hass } from "./installation";
import { VIEWS, type InstallationConfig, type UserConfig, type View } from "./types";
import { VIEW_NAMES } from "./base-card";
import { versionText } from "./version";

/** Address of the page for an installation. None if the integration could not add it: see panel.py */
const pageOf = (hass?: Hass, entry?: string): string | undefined => {
  const page = Object.values(hass?.panels ?? {}).find((p) => p.config_panel_domain === "circuit_impedance");
  return page && `/${page.url_path}${entry ? `?config_entry=${entry}` : ""}`;
};

interface Entry {
  entry_id: string;
  title: string;
}

/** The installations there are. Only administrators may ask. */
const installations = async (hass?: Hass): Promise<Entry[]> => {
  try {
    return (await hass?.callWS?.<Entry[]>({ type: "config_entries/get", domain: "circuit_impedance" })) ?? [];
  } catch {
    return [];
  }
};

/**
 * Shown when a card is edited on a dashboard: its few options, then the
 * circuits themselves on a diagram.
 */
export class CircuitImpedanceCardEditor extends LitElement {
  static properties = {
    hass: { attribute: false },
    _config: { state: true },
    _entries: { state: true },
  };
  declare hass?: Hass;
  declare _config?: InstallationConfig;
  declare _entries?: Entry[];

  setConfig(config: UserConfig): void {
    // Home Assistant then shows the YAML, with this message
    if ("nodes" in config || "supply" in config) {
      throw new Error(
        "This card lists its own circuits, so it is edited as YAML. To edit them on a diagram, describe them in the Circuit Impedance integration",
      );
    }
    this._config = config;
  }

  updated(): void {
    if (this._entries || !this.hass) return;
    this._entries = [];
    void installations(this.hass).then((entries) => (this._entries = entries));
  }

  /** Keeps every option that is not shown here */
  private _set(key: keyof InstallationConfig, value: unknown): void {
    const config = { ...this._config! } as Record<string, unknown>;
    if (value === undefined || value === "") delete config[key];
    else config[key] = value;
    this._config = config as unknown as InstallationConfig;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }

  render() {
    if (!this._config) return nothing;
    const { type, title, entry, default_view: view, stale_after: stale } = this._config;
    const entries = this._entries ?? [];
    const page = pageOf(this.hass, entry);
    const text = (e: Event) => (e.target as HTMLInputElement | HTMLSelectElement).value;
    return html`
      <h3>Card</h3>
      <div class="fields">
        <label>Title<input type="text" .value=${title ?? ""} @input=${(e: Event) => this._set("title", text(e))} /></label>
        ${
          entries.length > 1 || entry !== undefined
            ? html`<label>Installation
                <select @change=${(e: Event) => this._set("entry", text(e))}>
                  <option value="" .selected=${!entry}></option>
                  ${entries.map((e) => html`<option value=${e.entry_id} .selected=${e.entry_id === entry}>${e.title}</option>`)}
                </select></label>`
            : nothing
        }
        ${
          type.endsWith("board-card")
            ? nothing
            : html`<label>View to open
                <select @change=${(e: Event) => this._set("default_view", text(e) as View)}>
                  <option value="" .selected=${!view}>Load if there are sensors, otherwise Impedance</option>
                  ${VIEWS.map((v) => html`<option value=${v} .selected=${v === view}>${VIEW_NAMES[v]}</option>`)}
                </select></label>`
        }
        <label>Mark readings as old after (s)
          <input type="number" min="1" .value=${String(stale ?? "")} @change=${(e: Event) => {
            const seconds = (e.target as HTMLInputElement).valueAsNumber;
            this._set("stale_after", seconds > 0 ? seconds : undefined);
          }} /></label>
      </div>
      <h3>Circuits</h3>
      <p>
        These are saved as you go, not with the card. Cancelling this dialog does not undo them.
      </p>
      <circuit-impedance-diagram .hass=${this.hass} .entry=${entry}></circuit-impedance-diagram>
      ${
        page
          ? html`<p><a href=${page} target="_blank">Overview, import and export</a> are on a page of their own.</p>`
          : nothing
      }
    `;
  }

  static styles = css`
    h3 {
      margin: 16px 0 8px;
      font-size: 16px;
      font-weight: 500;
    }
    p {
      margin: 0;
      font-size: 13px;
      color: var(--secondary-text-color, #666);
    }
    a {
      color: var(--primary-color, #03a9f4);
    }
    circuit-impedance-diagram + p {
      margin-top: 8px;
    }
    .fields {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
      gap: 12px;
      align-items: end;
    }
    label {
      display: flex;
      flex-direction: column;
      gap: 4px;
      font-size: 13px;
    }
    input,
    select {
      box-sizing: border-box;
      width: 100%;
      min-height: 38px;
      padding: 8px;
      font: inherit;
      font-size: 14px;
      color: var(--primary-text-color, #212121);
      background: var(--secondary-background-color, #f3f3f3);
      border: 1px solid var(--divider-color, #ddd);
      border-radius: 4px;
      color-scheme: light dark;
    }
    circuit-impedance-diagram {
      margin-top: 8px;
      background: var(--card-background-color, #fff);
      border: 1px solid var(--divider-color, #ddd);
      border-radius: 8px;
    }
  `;
}

/**
 * The page that the Configure button of the integration opens. Everything about
 * an installation is here: the diagram, then the tools below it.
 */
export class CircuitImpedancePanel extends LitElement {
  static properties = {
    hass: { attribute: false },
    _entries: { state: true },
    _entry: { state: true },
    _data: { state: true },
  };
  declare hass?: Hass;
  declare _entries?: Entry[];
  declare _entry?: string;
  declare _data?: Editable;

  connectedCallback(): void {
    super.connectedCallback();
    this._entry = new URLSearchParams(location.search).get("config_entry") ?? undefined;
  }

  updated(): void {
    if (this._entries || !this.hass) return;
    this._entries = [];
    void installations(this.hass).then((entries) => {
      this._entries = entries;
      this._entry ??= entries[0]?.entry_id;
    });
  }

  render() {
    const entries = this._entries ?? [];
    return html`
      <header>
        <button type="button" aria-label="Back" @click=${() => history.back()}>←</button>
        <h1>Your installation</h1>
        ${
          entries.length > 1
            ? html`<select aria-label="Installation" @change=${(e: Event) => (this._entry = (e.target as HTMLSelectElement).value)}>
                ${entries.map((e) => html`<option value=${e.entry_id} .selected=${e.entry_id === this._entry}>${e.title}</option>`)}
              </select>`
            : nothing
        }
      </header>
      <main>
        ${
          this._entry || this._entries?.length === 0
            ? html`<circuit-impedance-diagram
                  .hass=${this.hass}
                  .entry=${this._entry}
                  @installation=${(e: CustomEvent<Editable | undefined>) => (this._data = e.detail ?? undefined)}
                ></circuit-impedance-diagram>
                ${this._data
                  ? keyed(this._data.entry, html`<circuit-impedance-tools .hass=${this.hass} .data=${this._data}></circuit-impedance-tools>`)
                  : nothing}`
            : nothing
        }
        ${this._data ? this._renderVersions(this._data) : nothing}
      </main>
    `;
  }

  private _renderVersions({ integration }: Editable) {
    const { text, problem } = versionText(integration);
    return html`<footer>
      ${problem ? html`<p role="alert">${problem}.</p>` : nothing}
      ${text}
    </footer>`;
  }

  static styles = css`
    footer {
      margin: 16px;
      font-size: 13px;
      color: var(--secondary-text-color, #666);
    }
    footer p {
      margin: 0 0 8px;
      padding: 8px 12px;
      color: var(--primary-text-color, #212121);
      border-left: 4px solid var(--warning-color, #ffa600);
    }
    :host {
      display: block;
      min-height: 100vh;
      background: var(--primary-background-color, #fafafa);
      color: var(--primary-text-color, #212121);
    }
    header {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      padding: 8px 16px;
      color: var(--app-header-text-color, #fff);
      background: var(--app-header-background-color, #03a9f4);
    }
    h1 {
      flex: 1;
      margin: 0;
      font-size: 20px;
      font-weight: 400;
    }
    header button {
      font: inherit;
      color: inherit;
      background: none;
      border: 0;
    }
    header button {
      padding: 8px;
      font-size: 20px;
      cursor: pointer;
    }
    select {
      padding: 6px;
      font: inherit;
    }
    main {
      max-width: 1400px;
      margin: 16px auto;
    }
    circuit-impedance-tools {
      display: block;
      margin: 16px;
    }
    circuit-impedance-diagram {
      margin: 0 16px;
      background: var(--card-background-color, #fff);
      border: 1px solid var(--divider-color, #ddd);
      border-radius: 12px;
    }
  `;
}
