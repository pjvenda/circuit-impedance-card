# Strategy and planned functionality

What this project is for, what will be built, and in what order. Nothing here is available until its status says **Built**. For what the card does today, see the [README](../README.md).

Related documents:

- [Impedance sensors](sensors.md): how resistance is derived from live readings, and where that code should live
- [Mockups](mockups/README.md): proposed views and the ideas behind them

## Purpose

1. **Show** the electrical condition of each circuit in a home: impedance, load and voltage, on one map.
2. **Generate** the live data that needs calculating, mainly wiring resistance.
3. **Warn** when a circuit's resistance drifts upwards, because that can mean a deteriorating connection.

Every calculated value is an estimate. None of this replaces inspection and testing.

## Principles

- **Useful without sensors.** Zs from cable data or test results always works. Each sensor added unlocks more.
- **Honest about gaps.** Measured, estimated and unknown values look different. A missing reading is never shown as zero.
- **Nothing assumed about the installation.** Users choose their own circuits, meters and groups.
- **Line-neutral resistance is not Zs.** Live readings say nothing about the CPC, so the two are never mixed or given the same name.
- **The card displays; it does not monitor.** It runs only while a dashboard is open, so collecting data and raising alerts must happen elsewhere in Home Assistant.

## Functionality

| Area | Status |
| --- | --- |
| Static Zs map with limits and details panel | **Built** (v0.1.0, not released) |
| Impedance view styling | **Built** (not released) |
| Load and Voltage views, with a selector | Decided |
| Board card | Decided |
| Setting up circuits visually | Decided, in the integration's setup dialogs |
| Inferred cable length and size | Decided; rules below are proposed |
| Resistance calculation and monitoring in this repo | Decided |
| Companion integration | Decided; specification may be refined |
| Drift alerts | Required; design open |
| Pan and zoom | Only if real trees prove too large to read |

### Views

Impedance, Load and Voltage show the same tree in one pane, switched with a selector. They are separate because their limits and colours differ.

**Impedance**

- Nodes show Zs, with an arc for the share of the limit used. Links show the R1+R2 they add.
- A ring final is drawn as a double line, with a visible note explaining it whenever the tree contains one. Keep this in all views (owner decision, 2026-12-26).
- Nodes showing a measured Zs carry a small "M", which is also in the accessible label.
- Nodes close to or over the limit carry a "!" or "✕", so status does not depend on colour alone.
- Link width is proportional to the R1+R2 the link adds, relative to the largest in the tree. The other views do the same with their own quantity: current in Load, drop in Voltage.
- A node and the link feeding it select the same thing, because each link feeds exactly one node.
- Selecting a node outlines the links back to the supply, not the nodes, and the details panel shows what each step adds. The other views should do the same.
- Neutral lines use `--secondary-text-color`, because `--disabled-color` is too faint in dark themes.
- Links that add nothing are drawn at the minimum width.

**Load**

- Nodes show current against the device rating. Link width and the speed of the moving dots follow current.
- A node's own reading takes priority. Otherwise load is added up from the circuits below.
- If only some of the circuits below have sensors, the total is a minimum. Proposed: show it as "≥".

**Voltage**

- Nodes show voltage, marked "M" for a sensor or "≈" for an estimate. Links show the drop. The details panel compares the two where both exist.
- Drop uses line and neutral resistance, not R1+R2, so cables need an optional neutral size that defaults to the line size.
- Limits of 3% for lighting and 5% for other circuits are quoted from memory of BS 7671 Appendix 4. The owner will check them. The config needs a way to mark lighting circuits.

Load and Voltage need `hass` to be reactive. Re-render only when a configured entity changes.

### Board card

A consumer unit schematic with one row per circuit, showing Zs, current, drop and voltage side by side. It is a second card type in the same bundle and uses the same circuit config format.

### Sensors and groups

- Each circuit takes optional `power`, `current` and `voltage` entities.
- `power` and `current` accept one entity or a list, which is summed. For a `voltage` list, use the lowest reading.
- One meter covering several circuits is set on a parent node, with those circuits below it.

### Setting up circuits

Users must be able to set up circuits, sensors, and optional cable length and conductor size (CSA) without writing YAML. YAML keeps working.

- **In the integration:** circuits are set up in Home Assistant's own dialogs. The card editor only chooses the installation and view.
- **YAML-only users** have no visual circuit editor. If one is wanted later, it could go in the card editor: `getConfigElement` returns a small Lit element that wraps Home Assistant's `ha-form` and fires `config-changed`, with no new dependencies.
  - The circuit list uses the object selector with `fields` and `multiple: true`. Sensors use the entity selector, filtered by device class.
  - The simpler `getConfigForm` is static, so it cannot offer the current circuits as a `parent` list.
  - `ha-form` is not a documented API for custom elements. Check it in the dev container first.

Incomplete circuits must be handled while they are being entered, and a card editor must never drop config keys it does not recognise.

### Inferred cable data

Length and CSA are both optional, and are worked out where there is enough information.

- Inputs are `r1_r2`, or `measured.zs` minus the Zs of the parent. Prefer `r1_r2`. Both are cold readings, so compare with 20 °C values.
- **CSA known, length missing:** length = resistance ÷ (r1 + r2 per metre), times 4 for a ring.
- **Length known, CSA missing:** choose the nearest standard line/CPC pair, only when the match is close and clearly better than the next. Otherwise leave it unknown. For example, 2.5/1.5 and 4/1.5 differ by only about 15% per metre.
- **Both missing:** do not guess. A known R1+R2 is still enough for Zs, but not for voltage drop.
- Never infer CSA from the breaker rating. An undersized cable is exactly the fault that would hide.
- Never infer from live sensors.
- Mark inferred values "≈" and do not write them to the config. A value inferred from a measured Zs cannot be used to check that same reading, so do not show a measured vs calculated comparison there.

### Resistance monitoring and alerts

The method, accuracy, estimator and architecture are in [Impedance sensors](sensors.md). What the user should see:

- Current resistance, baseline, percentage change and trend for each monitored circuit.
- How far to trust it: number of accepted readings, and why others were rejected.
- An alert only for a sustained rise beyond what temperature explains, sent through an ordinary Home Assistant automation.

Open: baseline period, alert thresholds, minimum load, and whether the trend appears in the details panel or as a fourth view.

## Order of work

1. ~~**Impedance view.**~~ Built.
2. **Resistance estimator:** Python with tests and no Home Assistant code, then a trial on exported history from real meters.
3. **Integration,** starting with the incomer only. Refine its specification from the trial results first.
4. **Selector, Voltage and Load views,** starting with sensor readings. Then load totals and estimated drop in `src/model.ts`, with tests.
5. **Circuit setup** in the integration.
6. **Per-circuit resistance, baseline, drift and alerts,** with thresholds chosen from the real spread.
7. **Inferred cable data.**
8. **Board card.**

Before the first release, the owner checks the copper resistances and the B/C/D trip multiples in `src/model.ts` against BS 7671. They have not been verified against the published tables.

## Not planned

- Calculating Zs, or filling in Ze, from live readings.
- Estimating supply cable length or spare transformer capacity.
- A force-directed layout. Nodes stay in the same place between loads.
- Editing circuits by dragging nodes.

## Open questions

1. Which parts of the integration's specification need refining? See [Impedance sensors](sensors.md).
2. Which meters give voltage and current, how often do they update, and to what resolution? This matters for the history trial, not for the design: the card supports whatever is configured.
