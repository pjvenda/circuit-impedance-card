import { LitElement, css, html, nothing } from "lit";
import { linked } from "./base-card";
import {
  FIELDS,
  places,
  sensorNow,
  sensorsFor,
  tree,
  type Answer,
  type CalibrationSetting,
  type Editable,
  type ImportAnswer,
  type Overview,
  type Reference,
  type Review,
  type Setting,
  type VoltageResult,
  type VoltageSetting,
} from "./edit";
import { formStyles } from "./form-styles";
import type { Hass } from "./installation";
import { baselineText, changeText, learningText, type Drift } from "./resistance";

/** One import, from its text to the review. It is only saved after that. */
interface Import {
  text: string;
  /** Empty to replace the whole installation */
  to: string;
  /** The installation it was checked against */
  version?: string;
  sensors?: Reference[];
  /** The sensor to use for each of `sensors`. Empty to leave it out. */
  uses: string[];
  review?: Review;
  problems?: string[];
  isStale?: boolean;
  isSaved?: boolean;
}

type NumberSetting = "steps_needed" | "learning_days" | VoltageSetting | CalibrationSetting;

const CALIBRATION: Record<CalibrationSetting, { label: string; help: string }> = {
  idle_amps: {
    label: "No load (A)",
    help: "Sensors are compared while the cables between them carry no more than this. 0.2 A is about 46 W.",
  },
  idle_periods: {
    label: "Idle periods needed",
    help: "5 minutes each, and at most one an hour. They have to be spread over at least 1 day for every 8, so 24 need 3 days.",
  },
  correction_min: { label: "Smallest correction (V)", help: "Smaller differences count as agreeing." },
  correction_max: { label: "Largest correction (V)", help: "Nothing is suggested beyond this." },
};

const NEW: Import = { text: "", to: "", uses: [] };

/**
 * What can be done with an installation besides changing its parts on the
 * diagram: look at it in words, start estimates again, import and export. The
 * integration does the work, and this shows its answers.
 */
export class CircuitImpedanceTools extends LitElement {
  static properties = {
    hass: { attribute: false },
    data: { attribute: false },
    _import: { state: true },
    _export: { state: true },
    _steps: { state: true },
    _baselines: { state: true },
    _noise: { state: true },
    _voltages: { state: true },
    _restarting: { state: true },
    _isBusy: { state: true },
    _error: { state: true },
  };

  declare hass?: Hass;
  declare data?: Editable;
  declare _import: Import;
  declare _export: { item?: string; sensors: boolean; text?: string; note?: string };
  /** The estimates with load steps. The supply is null. */
  declare _steps: (string | null)[];
  /** Their baselines. Empty with an older integration. */
  declare _baselines: (Drift & { item: string | null; change: number | null })[];
  /** How noisy the voltage sensors of each estimate are, in words */
  declare _noise: { item: string | null; text: string }[];
  declare _voltages: VoltageResult[];
  /** The estimate that is about to lose them */
  declare _restarting?: string | null;
  declare _isBusy: boolean;
  /** What went wrong with an estimate or export */
  declare _error?: string;

  constructor() {
    super();
    this._import = NEW;
    this._export = { sensors: false };
    this._steps = [];
    this._baselines = [];
    this._noise = [];
    this._voltages = [];
    this._isBusy = false;
  }

  willUpdate(changed: Map<string, unknown>): void {
    if (!changed.has("data")) return;
    const before = changed.get("data") as Editable | undefined;
    if (before?.version === this.data?.version) return;
    // The text no longer describes the installation
    this._export = { sensors: this._export.sensors, item: this._export.item };
    this._restarting = undefined;
    void this._loadSteps();
    void this._loadVoltages();
  }

  private _call<T>(command: string, fields: Record<string, unknown> = {}): Promise<T> {
    return this.hass!.callWS!<T>({ type: `circuit_impedance/${command}`, entry: this.data!.entry, ...fields });
  }

  /** Runs one command at a time. Returns nothing if it failed. */
  private async _run<T>(command: string, fields: Record<string, unknown>, fail: (reason: string) => void) {
    if (this._isBusy || !this.hass?.callWS || !this.data) return undefined;
    this._isBusy = true;
    try {
      return await this._call<T>(command, fields);
    } catch (error) {
      fail((error as Error)?.message ?? "Home Assistant did not answer");
      return undefined;
    } finally {
      this._isBusy = false;
    }
  }

  // Estimates

  private async _loadSteps(): Promise<void> {
    try {
      const { items, baselines = [], noise = [] } = await this._call<{
        items: (string | null)[];
        baselines?: CircuitImpedanceTools["_baselines"];
        noise?: CircuitImpedanceTools["_noise"];
      }>("steps");
      this._steps = items;
      this._baselines = baselines;
      this._noise = noise;
    } catch {
      this._steps = [];
      this._baselines = [];
    }
  }

  private async _restart(item: string | null): Promise<void> {
    this._error = undefined;
    const fail = (reason: string) => (this._error = reason);
    const answer = await this._run<Answer>("restart", { version: this.data!.version, item }, fail);
    this._restarting = undefined;
    if (answer?.stale) fail("The installation was changed meanwhile, so nothing was deleted. Try again.");
    if (answer?.problems) fail(answer.problems.join(". "));
    await this._loadSteps();
  }

  private async _setBaseline(item: string | null, action: "confirm" | "renew"): Promise<void> {
    this._error = undefined;
    const fail = (reason: string) => (this._error = reason);
    const answer = await this._run<Answer>("baseline", { item, action }, fail);
    if (answer?.problems) fail(answer.problems.join(". "));
    await this._loadSteps();
  }

  // Voltage sensors

  private async _loadVoltages(): Promise<void> {
    // An older integration does not compare them
    if (!this.data?.calibration) return;
    try {
      this._voltages = (await this._call<{ items: VoltageResult[] }>("voltages")).items;
    } catch {
      this._voltages = [];
    }
  }

  private async _correct({ item, correction }: VoltageResult): Promise<void> {
    this._error = undefined;
    const fail = (reason: string) => (this._error = reason);
    const answer = await this._run<Answer>("correct", { version: this.data!.version, item, correction }, fail);
    if (answer?.stale) fail("The installation was changed meanwhile, so nothing was corrected. Try again.");
    if (answer?.problems) fail(answer.problems.join(". "));
    await this._loadVoltages();
  }

  private _setting(name: NumberSetting): Setting {
    if (name === "steps_needed" || name === "learning_days") return this.data![name]!;
    if (name === "voltage_above" || name === "voltage_below") return this.data!.voltage_range![name];
    return this.data!.calibration![name];
  }

  private async _setNumber(name: NumberSetting, event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    this._error = undefined;
    if (input.reportValidity() && input.value) {
      await this._run<Answer>("settings", { [name]: input.valueAsNumber }, (reason) => (this._error = reason));
    }
    // What is saved, if this was not
    input.value = String(this._setting(name).value);
    await Promise.all([this._loadSteps(), this._loadVoltages()]);
  }

  // Import

  private async _next(more: Record<string, unknown> = {}): Promise<void> {
    const { text, to, sensors, uses } = this._import;
    const isFirst = this._import.version === undefined;
    const version = this._import.version ?? this.data!.version;
    const answer = await this._run<ImportAnswer>(
      "import",
      {
        version,
        text,
        ...(to ? { connected_to: to } : {}),
        ...(sensors
          ? { sensors: sensors.map(({ field, entity }, i) => ({ field, entity, ...(uses[i] ? { use: uses[i] } : {}) })) }
          : {}),
        ...more,
      },
      (reason) => (this._import = { ...this._import, problems: [reason] }),
    );
    if (!answer) return;
    if (answer.saved) this._import = { ...NEW, isSaved: true };
    else {
      this._import = {
        ...this._import,
        problems: answer.problems,
        isStale: answer.stale,
        review: answer.review,
        // Until the text is accepted, it is checked against the latest
        version: answer.problems && isFirst ? undefined : version,
        ...(answer.sensors
          ? { sensors: answer.sensors, uses: answer.sensors.map(({ entity, exists }) => (exists ? entity : "")) }
          : {}),
      };
    }
    await this.updateComplete;
    this.renderRoot.querySelector("#import")?.scrollIntoView({ block: "nearest" });
  }

  /** Back to the text, or to the sensors if there are any and `toText` is not set */
  private _back(toText = false): void {
    const { text, to, sensors, uses, version } = this._import;
    this._import = toText || !sensors ? { ...NEW, text, to } : { text, to, sensors, uses, version };
  }

  private async _readFile(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this._import = { ...NEW, to: this._import.to, text: await file.text() };
    input.value = "";
  }

  // Export

  private async _show(): Promise<void> {
    this._error = undefined;
    const { item = this.data!.items[0]!.id, sensors } = this._export;
    const answer = await this._run<{ text?: string; problems?: string[] }>("export", { item, sensors }, (reason) => {
      this._export = { ...this._export, note: reason };
    });
    if (answer) this._export = { ...this._export, text: answer.text, note: answer.problems?.join(". ") };
  }

  private async _copy(): Promise<void> {
    let note = "Copied.";
    try {
      await navigator.clipboard.writeText(this._export.text!);
    } catch {
      // Browsers only allow it over HTTPS
      this.renderRoot.querySelector<HTMLTextAreaElement>("#exported")?.select();
      note = "The browser does not allow copying here. The text is selected, so copy it from the keyboard or menu.";
    }
    this._export = { ...this._export, note };
  }

  private _download(): void {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([this._export.text!], { type: "text/yaml" }));
    link.download = "installation.yaml";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  // Drawing

  render() {
    if (!this.data) return nothing;
    const { overview } = this.data;
    if (!overview) return this._renderImport(true);
    return html`
      <details>
        <summary>Overview</summary>
        ${this._renderOverview(overview)}
      </details>
      ${this._renderEstimates(overview)} ${this._renderVoltages()} ${this._renderImport(false)} ${this._renderExport()}
    `;
  }

  private _renderOverview({ items, discrepancies, source }: Overview) {
    return html`
      <ul class="tree">
        ${items.map(({ name, depth, text }) => html`<li style="padding-left:${depth * 20}px"><b>${name}</b>${text ? ` · ${text}` : ""}</li>`)}
      </ul>
      ${
        discrepancies.length > 0
          ? html`<h4>Entered values that do not usually go together</h4>
              <ul>${discrepancies.map(({ name, text }) => html`<li><b>${name}:</b> ${linked(text)}</li>`)}</ul>`
          : nothing
      }
      <p class="help">
        ≈ marks a guess. "At least" and "plus unknown cables" mean that a cable on the way is not known. Zs is
        estimated at operating temperature, and test results are as entered. These are estimates and do not replace
        inspection and testing. ${linked(source)}
      </p>
    `;
  }

  private _renderEstimates({ estimates }: Overview) {
    return html`<details @toggle=${(e: Event) => (e.target as HTMLDetailsElement).open && this._loadSteps()}>
      <summary>Resistance estimates</summary>
      <p class="help">
        Line and neutral only, from voltage changes when loads switch. They say nothing about the earth. Start one again
        after moving a plug or appliance, or when its wiring was repaired or changed.
      </p>
      ${
        this._baselines.length > 0
          ? html`<p class="help">
              A baseline is what later results are compared with. It says what was normal when it was set, not that the
              wiring was sound. It never changes by itself. A warning starts when the resistance stays more than 12% above
              it, beyond the scatter, for a tenth of the learning period. The 12% allows for a cable 30 °C warmer and is a
              choice made here, not a published limit. It is not a safety device: it cannot see a fault that develops
              within hours, a loose earth, or anything while no load switches.
            </p>`
          : nothing
      }
      <ul class="tree">
        ${estimates.map(({ id, name, text }) => html`<li>
          <b>${name}</b> · ${text}
          ${this._steps.includes(id) && this._restarting !== id
            ? html`<button type="button" ?disabled=${this._isBusy} aria-label="Start again: ${name}"
                @click=${() => (this._restarting = id)}>Start again</button>`
            : nothing}
          ${this._restarting === id
            ? html`<div class="ask" role="alert">
                <p>
                  The load steps collected for ${name} will be deleted, with its baseline if it has one, and its resistance is unknown until there are
                  enough new ones. The history in Home Assistant stays.
                </p>
                <button type="button" class="danger" ?disabled=${this._isBusy} @click=${() => this._restart(id)}>Delete them and start again</button>
                <button type="button" @click=${() => (this._restarting = undefined)}>Keep them</button>
              </div>`
            : this._renderBaseline(id, name)}
          ${this._noise.filter(({ item }) => item === id).map(({ text: noise }) => html`<div class="baseline">${noise}.</div>`)}
        </li>`)}
      </ul>
      <div class="fields">${this._renderStepsNeeded()} ${this._renderLearningDays()}</div>
      ${this._renderTrialNote()}
      ${this._error ? html`<p class="ask problem" role="alert">${this._error}</p>` : nothing}
    </details>`;
  }

  private _renderVoltages() {
    const settings = this.data?.calibration;
    if (!settings) return nothing;
    const signed = (volts: number) => `${volts < 0 ? "−" : "+"}${Math.abs(volts).toFixed(1)} V`;
    const field = (name: CalibrationSetting) => {
      const { value, default: usual, limits } = settings[name];
      return html`<label>${CALIBRATION[name].label}
        <input type="number" required step=${name === "idle_periods" ? "1" : "any"} min=${limits[0]} max=${limits[1]}
          .value=${String(value)} ?disabled=${this._isBusy} @change=${(e: Event) => this._setNumber(name, e)} />
        <small>From ${limits[0]} to ${limits[1]}, normally ${usual}. ${CALIBRATION[name].help}</small>
      </label>`;
    };
    const { idle_amps: amps, idle_periods: periods } = settings;
    return html`<details @toggle=${(e: Event) => (e.target as HTMLDetailsElement).open && this._loadVoltages()}>
      <summary>Voltage sensors</summary>
      <p class="help">
        Without current in a cable, its two ends have the same voltage, so any difference comes from the sensors. This
        cannot tell which one is wrong: on the diagram, tick <b>I trust this voltage sensor</b> for one that is known to
        be right. Nothing is corrected until you choose it. A load that no meter shows would be taken for a sensor error,
        so switch off what you can while this is collected. Resistance estimates do not use corrections.
      </p>
      ${
        this._voltages.length > 0
          ? html`<ul class="tree">
              ${this._voltages.map((found) => html`<li>
                <b>${found.name}</b> · ${found.text}.
                ${found.correction !== null
                  ? html`<button type="button" ?disabled=${this._isBusy} @click=${() => this._correct(found)}
                      aria-label="Set the correction of ${found.name} to ${signed(found.correction)}"
                    >${found.correction === 0 ? "Remove the correction" : `Set correction to ${signed(found.correction)}`}</button>`
                  : nothing}
              </li>`)}
            </ul>`
          : html`<p>No item has a voltage sensor.</p>`
      }
      <div class="fields">${(Object.keys(CALIBRATION) as CalibrationSetting[]).map(field)}</div>
      ${this._renderRange()}
      ${
        amps.value > amps.default
          ? html`<p class="ask">
              More than ${amps.default} A causes a real voltage drop, which is then taken for a sensor error. A correction
              could hide a poor connection.
            </p>`
          : nothing
      }
      ${
        periods.value < periods.default
          ? html`<p class="ask">Fewer than ${periods.default} idle periods is for trying it out. A correction can then rest on one unusual day.</p>`
          : nothing
      }
      ${this._error ? html`<p class="ask problem" role="alert">${this._error}</p>` : nothing}
    </details>`;
  }

  private _renderRange() {
    const range = this.data?.voltage_range;
    if (!range) return nothing;
    const nominal = this.data!.config?.supply?.voltage ?? 230;
    const field = (name: VoltageSetting, label: string) => {
      const { value, default: usual, limits } = range[name];
      const volts = nominal * (1 + (name === "voltage_above" ? value : -value) / 100);
      return html`<label>${label}
        <input type="number" required step="any" min=${limits[0]} max=${limits[1]}
          .value=${String(value)} ?disabled=${this._isBusy} @change=${(e: Event) => this._setNumber(name, e)} />
        <small>Now ${volts.toFixed(1)} V. From ${limits[0]} to ${limits[1]}, normally ${usual}.</small>
      </label>`;
    };
    return html`<h4>Voltage out of range</h4>
      <p class="help">
        Beyond these limits for 10 seconds, the entity <b>Voltage out of range</b> of an item turns on. The normal values
        are what
        <a href="https://www.legislation.gov.uk/uksi/2002/2665/regulation/27" target="_blank" rel="noreferrer">regulation 27 of the ESQCR 2002</a>
        allows at the supply terminals in Great Britain. Further along a loaded circuit the voltage is lower, so allow
        more below if sensors there turn it on.
      </p>
      <div class="fields">${field("voltage_above", "Above nominal (%)")} ${field("voltage_below", "Below nominal (%)")}</div>`;
  }

  private _renderBaseline(id: string | null, name: string) {
    const drift = this._baselines.find(({ item }) => item === id);
    if (!drift) return nothing;
    const baseline = baselineText(drift);
    const learning = learningText(drift);
    const button = (action: "confirm" | "renew", text: string) => html`<button type="button" ?disabled=${this._isBusy}
      aria-label="${text}: ${name}" @click=${() => this._setBaseline(id, action)}>${text}</button>`;
    return html`<div class="baseline">
      ${baseline
        ? html`<div>
            Baseline (L-N): ${baseline}. Change: ${changeText(drift, drift.change)}.
            ${drift.learning ? nothing : button("renew", "Set a new baseline")}
          </div>`
        : nothing}
      ${learning
        ? html`<div>
            ${baseline ? "Next baseline" : "Baseline (L-N)"}: ${learning}.
            ${drift.learning!.state === "ready" ? button("confirm", "Set as the baseline") : nothing}
            ${drift.learning!.state === "unsteady" ? button("renew", "Learn again from now") : nothing}
          </div>`
        : nothing}
    </div>`;
  }

  private _renderStepsNeeded() {
    if (!this.data?.steps_needed) return nothing;
    const { value, default: usual, limits } = this.data.steps_needed;
    return html`<label>Load steps needed for a result
      <input type="number" required step="1" min=${limits[0]} max=${limits[1]} .value=${String(value)}
        ?disabled=${this._isBusy} @change=${(e: Event) => this._setNumber("steps_needed", e)} />
      <small>From ${limits[0]} to ${limits[1]}, normally ${usual}. Steps already collected are kept. A plug that measures only voltage needs 2.5 times as many.</small>
    </label>`;
  }

  private _renderLearningDays() {
    if (!this.data?.learning_days) return nothing;
    const { value, default: usual, limits } = this.data.learning_days;
    return html`<label>Learning period for a baseline (days)
      <input type="number" required step="1" min=${limits[0]} max=${limits[1]} .value=${String(value)}
        ?disabled=${this._isBusy} @change=${(e: Event) => this._setNumber("learning_days", e)} />
      <small>From ${limits[0]} to ${limits[1]}, normally ${usual}. Load steps already collected count. Baselines already set stay.</small>
    </label>`;
  }

  private _renderTrialNote() {
    const { steps_needed: steps, learning_days: days } = this.data!;
    return html`
      ${
        steps && steps.value < steps.default
          ? html`<p class="ask">
              Fewer than ${steps.default} load steps is for trying it out. Results come sooner, but can be further out than the ± shows, and
              some problems with a sensor are not noticed.
            </p>`
          : nothing
      }
      ${
        days && days.value < days.default
          ? html`<p class="ask">
              Fewer than ${days.default} days is for testing. Such a baseline covers less of how the loads and temperature
              normally vary, so a later change is more likely to come from those.
            </p>`
          : nothing
      }
    `;
  }

  private _renderImport(isFirst: boolean) {
    const { text, sensors, review, problems, isStale, isSaved } = this._import;
    const step = review ? "Check before saving" : sensors ? "Match the sensors" : "";
    return html`<details id="import" ?open=${isFirst}>
      <summary>Import${step ? `: ${step.toLowerCase()}` : ""}</summary>
      ${review ? this._renderReview(review) : sensors ? this._renderMatch(sensors) : this._renderText()}
      ${
        problems
          ? html`<div class="ask problem" role="alert">
              <p>To put right:</p>
              <ul>${problems.map((each) => html`<li>${each}</li>`)}</ul>
            </div>`
          : nothing
      }
      ${
        isStale
          ? html`<div class="ask problem" role="alert">
              <p>The installation was changed somewhere else meanwhile, so nothing was saved.</p>
              <button type="button" @click=${() => this._back(true)}>Check the text again</button>
            </div>`
          : nothing
      }
      ${isSaved ? html`<p class="help" role="status">Imported.</p>` : nothing}
      ${
        isStale
          ? nothing
          : html`<div class="actions">
              ${
                review
                  ? html`<button type="button" class="main" ?disabled=${this._isBusy} @click=${() => this._next({ save: review.clears })}>Save</button>`
                  : html`<button type="button" class="main" ?disabled=${this._isBusy || !text.trim()} @click=${() => this._next()}>Continue</button>`
              }
              ${review || sensors ? html`<button type="button" ?disabled=${this._isBusy} @click=${() => this._back(!review)}>Back</button>` : nothing}
              ${text ? html`<button type="button" ?disabled=${this._isBusy} @click=${() => (this._import = NEW)}>Discard</button>` : nothing}
            </div>`
      }
    </details>`;
  }

  private _renderText() {
    const { text, to } = this._import;
    const change = (more: Partial<Import>) => (this._import = { ...NEW, text, to, ...more });
    return html`
      <p class="help">
        Paste a description of your installation, or part of it. A list of circuit names is enough to start. You can
        check the result before it is saved.
      </p>
      <label>Description
        <textarea rows="8" spellcheck="false" .value=${text} @input=${(e: Event) => change({ text: (e.target as HTMLTextAreaElement).value })}></textarea>
      </label>
      <div class="fields">
        <label>Or choose a file<input type="file" accept=".yaml,.yml,.txt,text/plain" @change=${this._readFile} /></label>
        ${
          this.data!.items.length > 0
            ? html`<label>What to do with it
                <select @change=${(e: Event) => change({ to: (e.target as HTMLSelectElement).value })}>
                  <option value="" .selected=${!to}>Replace the whole installation</option>
                  ${places(this.data!).map(([id, name]) => html`<option value=${id} .selected=${id === to}>Connect to ${name.trim()}</option>`)}
                </select></label>`
            : nothing
        }
      </div>
    `;
  }

  private _renderMatch(sensors: Reference[]) {
    const states = this.hass?.states ?? {};
    const { uses } = this._import;
    const set = (index: number, id: string) =>
      (this._import = { ...this._import, problems: undefined, uses: uses.map((old, i) => (i === index ? id : old)) });
    const fields = [...new Set(sensors.map(({ field }) => field))];
    return html`
      <p class="help">
        The text names ${sensors.length} ${sensors.length === 1 ? "sensor" : "sensors"}, and
        ${sensors.filter(({ exists }) => exists).length} of them exist here with the same name. Choose the matching
        sensor for each. Any left empty is not imported, but its item is.
      </p>
      <div class="fields">
        ${sensors.map(({ field, entity, items }, i) => html`<label>
          <span><b>${items.slice(0, 3).join(", ")}${items.length > 3 ? ` and ${items.length - 3} more` : ""}</b>, ${FIELDS["sensors"]![field]!.label.toLowerCase()}</span>
          <input type="text" list="match-${field}" placeholder="Leave out" .value=${uses[i] ?? ""}
            @change=${(e: Event) => set(i, (e.target as HTMLInputElement).value.trim())} />
          <small>In the text: ${entity}${uses[i] ? html`<br />${sensorNow(uses[i]!, states)}` : ""}</small>
        </label>`)}
      </div>
      ${fields.map((field) => html`<datalist id="match-${field}">
        ${sensorsFor(field, states).map(([id, name]) => html`<option value=${id}>${name}</option>`)}
      </datalist>`)}
    `;
  }

  private _renderReview(review: Review) {
    const { added, changed, removed, clears, resumes, left_out: leftOut, check_sign: checkSign, fixes } = review;
    const line = (title: string, names: string[]) =>
      names.length > 0 ? html`<li><b>${title} (${names.length}):</b> ${names.join(", ")}</li>` : nothing;
    return html`
      <ul>
        ${added.length + changed.length + removed.length === 0 ? html`<li>Nothing changes.</li>` : nothing}
        ${line("Added", added)} ${line("Changed", changed)} ${line("Removed", removed)}
        ${line("Sensors left out", leftOut)}
      </ul>
      ${
        removed.length > 0 && added.length > 0
          ? html`<p class="ask">
              If something was only renamed or moved, change it on the diagram instead. Otherwise its sensors and history
              are lost.
            </p>`
          : nothing
      }
      ${
        clears.length > 0
          ? html`<p class="ask">
              Saving deletes the load steps collected so far for ${clears.join(", ")}, because they no longer apply. A
              resistance is unknown until there are enough new ones.
            </p>`
          : nothing
      }
      ${
        resumes.length > 0
          ? html`<p class="ask">
              Continues with earlier load steps: ${resumes.join(", ")}. If one was moved meanwhile, start its estimate
              again afterwards.
            </p>`
          : nothing
      }
      ${
        checkSign.length > 0
          ? html`<p class="ask">
              Check the direction of ${checkSign.join(", ")}. The text reverses the sign, but you chose another sensor.
            </p>`
          : nothing
      }
      ${fixes.length > 0 ? html`<h4>Put right while reading</h4><ul>${fixes.map((fix) => html`<li>${fix}</li>`)}</ul>` : nothing}
      <h4>Result</h4>
      ${this._renderOverview(review.overview)}
    `;
  }

  private _renderExport() {
    const { item, sensors, text, note } = this._export;
    const current = item ?? this.data!.items[0]?.id;
    return html`<details>
      <summary>Export</summary>
      <p class="help">Exports contain names, notes and test results.</p>
      <div class="fields">
        <label>From this item onwards
          <select @change=${(e: Event) => (this._export = { sensors, item: (e.target as HTMLSelectElement).value })}>
            ${tree(this.data!).map(([id, name]) => html`<option value=${id} .selected=${id === current}>${name}</option>`)}
          </select></label>
        <label class="yes">
          <input type="checkbox" .checked=${sensors} @change=${(e: Event) => (this._export = { item, sensors: (e.target as HTMLInputElement).checked })} />
          <span>Include sensor names</span>
        </label>
      </div>
      ${text === undefined ? nothing : html`<textarea id="exported" rows="12" readonly aria-label="Exported text" .value=${text}></textarea>`}
      <div class="actions">
        ${
          text === undefined
            ? html`<button type="button" class="main" ?disabled=${this._isBusy} @click=${this._show}>Show the text</button>`
            : html`<button type="button" class="main" @click=${this._copy}>Copy</button>
                <button type="button" @click=${this._download}>Download</button>`
        }
      </div>
      ${note ? html`<p class="help" role="status">${note}</p>` : nothing}
    </details>`;
  }

  static styles = [
    formStyles,
    css`
      :host {
        display: block;
        color: var(--primary-text-color, #212121);
      }
      details {
        margin: 0 0 12px;
        padding: 0 16px;
        background: var(--card-background-color, #fff);
        border: 1px solid var(--divider-color, #ddd);
        border-radius: 12px;
      }
      details[open] {
        padding-bottom: 16px;
      }
      summary {
        font-size: 16px;
      }
      .help {
        margin: 0 0 12px;
      }
      .fields {
        margin-top: 12px;
      }
      .fields .yes {
        align-self: center;
      }
      textarea {
        font-family: monospace;
        white-space: pre;
      }
      #exported {
        margin-top: 12px;
      }
      .tree {
        padding: 0;
        list-style: none;
      }
      .tree li {
        padding: 5px 0;
        overflow-wrap: anywhere;
      }
      .tree button {
        margin-left: 8px;
        padding: 4px 12px;
      }
      .baseline {
        margin-top: 4px;
        color: var(--secondary-text-color, #666);
      }
      .baseline div + div {
        margin-top: 4px;
      }
      .tree + .help {
        margin-top: 12px;
      }
      .tree .ask button {
        margin: 0 8px 4px 0;
        padding: 8px 16px;
      }
      small {
        overflow-wrap: anywhere;
      }
      .actions {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin-top: 12px;
      }
    `,
  ];
}
