# Strategy and planned functionality

What this project is for, what will be built, and in what order. Nothing here is available until its status says **Built**. For what is available today, see [The cards](card.md) and [The integration](integration.md).

Related documents:

- [Installation format](schema.md): how to describe boards, circuits, cables and sensors
- [Impedance sensors](sensors.md): how resistance is derived from live readings, and where that code should live
- [Mockups](mockups/README.md): proposed views and the ideas behind them

## Purpose

1. **Show** the electrical condition of each circuit in a home: impedance, load and voltage, on one map. Mainly live data, as current as the sensors allow.
2. **Generate** the live data that needs calculating, mainly wiring resistance.
3. **Warn** when a circuit's resistance drifts upwards, because that can mean a deteriorating connection.

Every calculated value is an estimate. None of this replaces inspection and testing.

## Principles

- **Useful without sensors.** Zs from cable data or test results always works. Each sensor added unlocks more.
- **Live first.** Real-time readings are the main use once sensors are set up. Zs is the fixed background to them.
- **Honest about lag.** Readings arrive late and at different times. Old or mismatched values are marked, never passed off as current.
- **Honest about gaps.** Measured, estimated and unknown values look different. A missing reading is never shown as zero.
- **Nothing assumed about the installation.** Users choose their own circuits, meters and groups.
- **Line-neutral resistance is not Zs.** Live readings say nothing about the CPC, so the two are never mixed or given the same name.
- **The card displays; it does not monitor.** It runs only while a dashboard is open, so collecting data and raising alerts must happen elsewhere in Home Assistant.

## Functionality

| Area | Status |
| --- | --- |
| Static Zs map with limits and details panel | **Built** (v0.1.0, not released) |
| Impedance view styling | **Built** (not released) |
| Load view, live sensors and the view selector | **Built** (not released) |
| Voltage view | **Built** (not released) |
| Fault current view | Possible, not scheduled |
| Live data as the main use of the card | Decided (owner, 2026-12-26) |
| Multiple sources, two-way flow, configurable backup | **Built** (not released) |
| Board card | **Built** (not released) |
| Installation format, with import and export | **Built** in the integration (not released), and shown by the card. See [Installation format](schema.md) |
| Setting up circuits visually | **Built** on the diagram (not released), which replaced the integration's setup dialogs |
| Editing on the diagram | **Built** (not released): in the card's settings and on the integration's page. See [Setting up circuits](#setting-up-circuits) |
| Matching sensors when importing | **Built** in the integration (not released). See [Installation format](schema.md#matching-sensors) |
| Inferred cable length and size | **Built** in the integration (test builds only). The card shows the results, marked as guesses |
| Finding and describing spurs on ring circuits | Requested (owner, 2026-12-28), noted for [later](sensors.md#later) |
| Resistance estimator | **Built** (not released, tried on one incomer) |
| Resistance monitoring in this repo | Decided |
| Companion integration | Supply resistance, describing circuits, and the wiring to appliances, plugs and sub-boards **built** (test builds only). General circuits, a baseline, the change from it and a warning **built** (test builds only) |
| Correcting a voltage probe by hand (`voltage_offset`) | **Built** (not released) |
| Suggested calibration of voltage probes | **Built** (test builds only), with a check of sensor noise. Not tried on real sensors yet. See the [specification](sensors.md#specification-calibrating-voltage-sensors) |
| Circuit without power, voltage out of range | Requested for 0.0.6 (owner, 2027-01-01). [Specification](sensors.md#specification-loss-of-power-and-unusual-voltage) confirmed. **Built** (not released). The cards show a notice for a circuit without power, and the voltage limits follow the regulations by default (owner, 2027-01-01) |
| Baseline and drift warnings | Required. [Specification](sensors.md#specification-baseline-and-drift) confirmed. **Built** (test builds only). Its limits are provisional until there are 4 weeks of real readings |
| Pan and zoom | **Built** (test builds only): pinch the tree, or use the buttons below it |

### Views

Impedance, Load and Voltage show the same tree in one pane, switched with a selector. They are separate because their limits and colours differ.

**Impedance**

- Nodes show Zs, with an arc for the share of the limit used. Links show the R1+R2 they add.
- A ring final is drawn as a double line, with a visible note explaining it whenever the tree contains one. Keep this in all views (owner decision, 2026-12-26).
- Nodes showing a measured Zs carry a small "M", which is also in the accessible label.
- Nodes close to or over the limit carry a "!" or "✕", so status does not depend on colour alone.
- Link width follows the size of the line conductor, with a note that says so (owner, 2027-01-01). In the other views it is proportional to their own quantity, relative to the largest in the tree: current in Load, drop in Voltage.
- Breaker and cable are not shown permanently (owner decision, 2026-12-26). They appear along the selected route in a short form, such as "B32 · 6 mm² · 8 m", and in the hover text. The details panel gives every conductor size. The same applies to all views.
- A node and the link feeding it select the same thing, because each link feeds exactly one node.
- Selecting a node outlines the links back to the supply, not the nodes, and the details panel shows what each step adds. The other views should do the same.
- Neutral lines use `--secondary-text-color`, because `--disabled-color` is too faint in dark themes.
- Links whose cable size is not known are drawn at the minimum width. A link without cable data says so and never shows zero. Its node shows no Zs, and the nodes below it show "≥" without a status, unless they are already over the limit.
- A Zs that rests on a guess is marked "≈" and is not compared with a limit. In this view only, the item where the guess was made carries a "?" with a tooltip that says what it was based on, instead of the word "guess" (owner, 2026-12-28). The details panel lists each guess, why it was made and its source.

- If a node's voltage sensor fails, its Zs is not shown (owner decision, 2026-12-26). A missing reading affects that node only. No voltage also affects the nodes below it.
- The links leading only to that node lose their R1+R2 too and are drawn dashed. They end at the last working voltage sensor or where something else joins, so links shared with healthy circuits stay. Points along those links lose their Zs as well, because they have no working sensor of their own (owner decision, 2026-12-26).

**Load**

- Nodes show the power each circuit uses, as for the sources. Links show the current above the line and the power lost as heat in the cable, I²R, below it (owner decision, 2026-12-26). Colour and arc show current against the breaker rating. Link width and the speed of the moving dots follow current.
- A node's own reading takes priority. Otherwise load is added up from the circuits below.
- If only some of the circuits below have sensors, the total is a minimum. It is shown as "≥".

**Voltage**

- Nodes show voltage, marked "M" for a sensor or "≈" for an estimate. Links show the drop. The details panel compares the two where both exist.
- Drop uses line and neutral resistance, not R1+R2, so cables need an optional neutral size that defaults to the line size.
- Limits are 3% for lighting and 5% for other circuits on a public supply. They are recommended maximums from BS 7671 Appendix 4, as [reported by the IET](reference.md). They have not been checked against the standard itself. Lighting circuits are marked with `lighting: true`.

- Without a voltage reading at the consumer unit, nominal voltage is assumed there, with a notice. Readings are never compared with an assumed voltage.
- A failed voltage sensor is treated as in the Impedance view: nothing is estimated there or along the links leading only to it.
- **Known limitation** (raised by the owner, 2026-12-26): voltage probes may be offset from each other. Where both ends of a link are measured, the view shows the plain difference, so its drop, percentage and status include that offset, unless it is corrected with `voltage_offset`. The integration suggests the correction from idle readings, once one probe is marked as trusted. To address later: circuits that are never idle, which need their resistance first. See [calibrating voltage sensors](sensors.md#specification-calibrating-voltage-sensors).
- Selecting a node outlines the links as in the Impedance view. With the grid off, the outline ends at the consumer unit, where drop is measured from.

**Fault current (possible later view)**

- Suggested by the owner on 2026-12-26 as another view beside Impedance and Load. Not agreed in detail and not scheduled.
- It would show the current available in an earth fault at each point against the current the breaker needs to trip, in amps, for the grid or the backup source.
- To settle first: where a source's fault current figure comes from, and how to treat circuits with an RCD, which trips at a far lower current.

### Multiple sources

An installation can be fed by the grid, solar and a battery at the same time. The grid is the `supply`; others are in `sources`.

Decided by the owner, 2026-12-26:

- Grid and battery flow in either direction.
- Solar and battery can have separate inverters, each a source with its own link.
- Running from the battery in a power cut is supported, and what it feeds is configurable.
- In the Load view, selecting a circuit highlights the routes to every source feeding it at that moment. In the Impedance view the route always runs back to the grid.

How it is built:

**Config and layout**

- `supply` stays as the grid connection and keeps `ze`, so existing configs still work. Other sources go in an optional `sources` list: `id`, `name`, `type`, the node they connect to, and optional cable, protection and sensors.
- A source can connect to any node, not only the consumer unit. Solar on a garage board is common.
- One AC connection is one source. Separate solar and battery inverters are two sources. A hybrid inverter with panels and a battery behind it is a single link, with solar and battery shown as details of it. The DC side is not mapped.
- Sources joining at the consumer unit are drawn on the left beside the grid. An islanding switch (gateway) connected there with no circuits beyond it is drawn between the consumer unit and its own sources (owner, 2026-12-28). With circuits beyond it, it stays on the right, because they do. Others are drawn like circuits of the node they join, with dots running the other way. The layout stays fixed.

**Load view**

- Flow has a direction. The grid can import or export and a battery can charge or discharge, so dots move the way power flows and reverse when it does. Width follows size, ignoring the sign.
- A charging battery or an exporting grid is a load at that moment, not a source, so it is left out of the highlighted routes and can be selected like a circuit.
- Power from several sources mixes, so the card shows which sources are supplying, not which one a circuit's power "came from".
- At any node, power in equals power out. House load is grid + solar + battery, with export and charging negative. This must not be read from the grid meter alone.
- Sensors differ in which sign means import or discharge, so each source needs an option to invert it.
- A node with a source below it can feed back up its link. The link then shows the net flow.

**Voltage view**

- Exporting raises the voltage towards the source. Show a rise as "+" and do not count it against the drop limit.
- Drop is measured from the consumer unit, or from the supply if the consumer unit has a cable of its own. With the grid off it is always measured from the consumer unit.

**Impedance view**

- Zs is worked out for the grid connection only, using its `ze`, and the route highlight runs back to the grid. Solar and battery links show their cable, and their Zs limit where protection is set.
- **With the grid disconnected, Zs is worked out from the source providing backup** (owner decision, 2026-12-26): its own impedance and cable, then the circuit. The route highlight starts there too.
- **Show Zs only in that case, with no percentage or status** (owner decision, 2026-12-26). The usual limits assume a grid supply, and an inverter supplies much less current into a fault. Whether breakers would trip on a backup source belongs in a separate view, if it is built. See **Fault current** under Views.
- Assumes the neutral is earthed at the installation while running alone, and that the inverter cable's R1+R2 is part of the loop. The owner should confirm both against BS 7671 and the inverter documentation.

**Backup operation**

Running without the grid is called island mode. The device that separates the house from the grid is a switching device for islanding (SDFI), often sold as a gateway. It is optional: without one, batteries and solar supply the house only while the grid is up, and stop when it drops (owner, 2026-12-28). See [Islanding switch](schema.md#islanding-switch), with sources.

- `backup` on a source sets what it feeds when the grid is off: `all`, a list of nodes (each including everything below it), or nothing, which is the default.
- An optional `grid_status` entity says whether the grid is connected. Without one, do not guess from zero grid power, because a battery covering the load looks the same.
- With the grid off: the grid link is shown as disconnected, and circuits without backup as "no supply".
- A separate solar inverter may stop or keep running in a power cut, depending on the installation. Show its reading rather than assume either.

**Resistance monitoring:** see "Several sources" in [Impedance sensors](sensors.md).

### Live data

- When any live sensor is configured, the card opens on the Load view. Otherwise it opens on Impedance. `default_view` overrides this.
- `hass` becomes reactive. Re-render only when a configured entity changes.
- The details panel shows the age of each reading. A reading older than a limit is faded and marked as old. This is off unless `stale_after` is set, because many meters report only on change, and a steady load would look old.
- **Totals need care.** Sensors update at different moments, so a sum of grid, solar and battery can be briefly wrong, or even negative, when something switches. Treat small mismatches as lag, never show a negative house load, and say "updating" when the figures do not agree.
- The card shows live values. Trends and alerts come from Home Assistant's history and the integration.

### Board card

A schematic of each board with one row per circuit, showing Zs, current, drop and voltage side by side. It is a second card type in the same bundle (`circuit-impedance-board-card`) and uses the same circuit config format. Built 2026-12-29:

- It is drawn like the mockup: a bar, and a wire to each circuit with its breaker and moving dots. A first version, a plain table, did not look like the mockup (owner, 2026-12-29).
- The wires are SVG. Names and values are HTML buttons in rows of a fixed height, so a screen reader can read them and they reflow on a phone.
- All quantities come from the same code as the three views, so the two cards cannot disagree. A wire takes the most serious status of anything on its circuit.
- Selecting a value opens the details panel of that view below the board.
- It shows the layout of the boards (owner, 2026-12-29): a bar and its first set of breakers. The bars run from left to right in the order they feed each other, such as gateway, consumer unit and garage. The circuits of a sub-board come straight after the breaker that feeds it. Every circuit with a breaker in the board is shown, also if it feeds a single appliance such as an immersion heater (owner, 2026-12-29). Everything else is a plain wire, so spurs, plugs and appliances further along are left out. One that is close to or over a limit is named under its circuit, so that nothing serious is hidden.
- A gateway is drawn as a board, with supplies and their breakers on its left (owner, 2026-12-29). Isolators cannot be entered yet, so they are not drawn.
- The integration says which items are boards (`board`). Without it, a node with breakers connected to it is one.
- The layout follows from the room there is: supplies beside the bar they feed, then above the drawing, then values under the names. On a very wide screen it stays compact and centred.
- Differences from the mockup: Zs is headed "Zs (L-E)", the earth conductor size is in the details only, the supplies include solar and battery, spurs are left out, and a sub-board has a bar.

### Sensors and groups

- Each circuit takes optional `power`, `current` and `voltage` entities.
- `power` and `current` accept one entity or a list, which is summed. For a `voltage` list, use the lowest reading.
- One meter covering several circuits is set on a parent node, with those circuits below it.

### Setting up circuits

Users must be able to set up circuits, sensors, and optional cable length and conductor size (CSA) without writing YAML. YAML keeps working.

Reviewed on 2026-12-29, when the owner asked for circuits to be easier to add, remove and change where the card is set up. What made it hard:

- The circuits were not where people look for them. Editing the card on a dashboard only showed YAML, and the forms were in the integration's settings.
- Every change went through a menu, then a list of names, then a long form, with no picture of where the item is.
- Nothing showed which circuits still had something missing. Their order could only be changed by importing.

What was built is one diagram editor, opened from two places. The [mockup](mockups/README.md#editing-on-the-diagram) shows the idea.

- **Where the card is set up:** editing either card on a dashboard shows its few options, with the diagram below. The preview beside it follows each change. Circuits are saved as they are changed, not with the card, and the dialog says so.
- **On the integration's page,** opened by its Configure button. The whole setup is on this one screen: the diagram, then the overview, resistance estimates, import and export. It is for administrators only and is not in the sidebar.
- **The dialogs are gone** (owner, 2026-12-29). The menu, the forms to add, change and remove an item, and the import and export steps were removed once the diagram and page could do everything they did.

How it works:

- Selecting a circle or cable opens its form below the diagram. **+** on an item connects something new to it, and suggests the likeliest kind. **Add, then another** is for entering a whole board.
- An item can be moved up or down among those beside it, moved elsewhere with "Connected to", or removed with or without what is connected to it.
- A "?" marks an item with something missing or guessed, and "!" one whose values do not usually go together. This diagram describes the installation, so the rule that keeps "?" out of the Load and Voltage views does not apply to it.
- It uses the same layout code as the card. The integration decides which fields apply, checks every change, and asks before load steps are lost.
- If somebody else changed the installation meanwhile, nothing is saved and the person is told. Unsaved changes are never dropped without asking.
- The fields are plain HTML inputs, not Home Assistant's `ha-form`, which is not a documented API for custom elements.
- **`config_panel_domain`** makes the Configure button of each installation open the page, with the config entry in the address. Checked in 2026.12, also with two installations.
- The page uses the card that is packaged in the integration. If another dashboard already has its address, or the card is missing, the page is left out and everything else works. The Configure button then opens a dialog that says what to do. It cannot edit anything, so that nothing has to be kept in step twice. Until the page is back, the diagram in a card's settings still works, unless the card itself is missing.
- An import is worked out again from its text at each step, so nothing is kept in Home Assistant until it is saved.
- Dragging items to move them is not planned: "Connected to" is a list. There is no undo.
- **YAML-only users** have no visual circuit editor. A card that lists its own circuits opens as YAML, with a message that says why.

Incomplete circuits must be handled while they are being entered, and a card editor must never drop config keys it does not recognise.

### Inferred cable data

Length and CSA are both optional, and are worked out where there is enough information. The rules as built are in [Installation format](schema.md#working-out-what-is-missing).

- Inputs are `r1_r2`, or `measured.zs` minus the Zs of the parent. Prefer `r1_r2`. Both are cold readings, so compare with 20 °C values.
- **CSA known, length missing:** length = resistance ÷ (r1 + r2 per metre), times 4 for a ring.
- **Length known, CSA missing:** choose the nearest standard line/CPC pair, only when the match is close and clearly better than the next. Otherwise leave it unknown. For example, 2.5/1.5 and 4/1.5 differ by only about 15% per metre.
- **Both missing:** do not guess. A known R1+R2 is still enough for Zs, but not for voltage drop.
- Never infer CSA from the breaker rating. An undersized cable is exactly the fault that would hide.
- The live line-neutral resistance gives a length or size only as a last choice (owner, 2027-01-01). See [the rules](schema.md#from-the-live-resistance). It is never used to judge the same resistance.
- Mark inferred values "≈" and do not write them to the config. A value inferred from a measured Zs cannot be used to check that same reading, so do not show a measured vs calculated comparison there.

### Resistance monitoring and alerts

The method, accuracy, estimator and architecture are in [Impedance sensors](sensors.md). What the user should see:

- Values only from voltage changes validated while the circuit was loaded, never from the difference between two probes (owner decision, 2026-12-26).
- Current resistance, baseline, percentage change and trend for each monitored circuit.
- How far to trust it: number of accepted readings, and why others were rejected.
- An alert only for a sustained rise beyond what temperature explains, sent through an ordinary Home Assistant automation.

**Learning period** (owner, 2026-12-30), built: how long readings are collected before a baseline can be set and drift judged. It is configurable, so that it can be about 2 days while testing. Releases use 4 weeks, or whatever the real spread shows to be suitable.

All of this is specified in [Specification: baseline and drift](sensors.md#specification-baseline-and-drift).

## Where things stand

As of 2027-01-01. Update this when it changes.

- **Branches** (owner, 2026-12-31): code is on `dev`, and `main` is an empty placeholder. See [Branches](development.md#branches). Live since 2026-12-31: `v0.0.0` is the placeholder. The pre-releases are `v0.0.1`, `v0.0.2`, `v0.0.3`, `v0.0.4` and `v0.0.5` (2027-01-01).
- **Versions** (owner, 2026-12-30): every build has its commit in its version, such as `0.1.0-0ab32c1`, and a release is its alias, `0.1.0`. The first ones, from 0.0.1, are for the owner's testing. See [Releasing](development.md#releasing). The installation format has [its own version](schema.md#format-versions), and older ones are converted.
- **Last built** (2026-12-29): the [Board card](#board-card), and [editing on the diagram](#setting-up-circuits). The editor was checked in a separate Home Assistant 2026.12: adding, changing, moving and removing items, a change made in two windows at once, the card's settings, the page, a dark theme and a phone width.
- **One page for setup** (owner, 2026-12-29): the [page](#setting-up-circuits) replaced the setup dialogs. Checked in a separate Home Assistant 2026.12 with two installations: importing with mistakes, matching sensors, the review, export, a change made in two windows at once, starting an estimate again, and the page's address being taken.
- **Packaging** (owner, 2026-12-29): the card is inside the integration, which loads it on every dashboard. Checked by unpacking the release zip into a clean Home Assistant 2026.12 without a card resource.
- **Before that:** stage 1 of [circuit resistance](sensors.md#specification-circuit-resistance), confirmed by the owner on 2026-12-28. It estimates the wiring to hard-wired appliances and sub-boards, and to smart plugs if turned on. Checked in a separate Home Assistant with 5 steps each on the simulator: 0.273 Ω and 0.276 Ω for a true 0.267 Ω, and 0.334 Ω for 0.326 Ω. The full 20 steps, and hours of silence before a step, are covered by the tests only.
- **Also built:** the card shows those results in the details panel, in all three views. See the [specification](sensors.md#specification-resistance-on-the-card). Zs and Ze are labelled line-earth (L-E) wherever they show (owner, 2026-12-28).
- **Simulator:** it now has a gateway between the supplies and the consumer unit. A separate Home Assistant with 5 load steps each gave 0.107 Ω for the supply (0.10 Ω true), 0.0054 Ω for the cable to the consumer unit (0.0052 Ω) and 0.267 Ω for the kettle plug (0.267 Ω).
- **Guess marks** (owner, 2026-12-28): built. The "?" on a circle belongs to impedance, so only the Impedance view shows it. In the Load and Voltage views, the details panel names the items whose guessed cable a cable loss, voltage or drop rests on.
- **In 0.0.5:** [calibrating voltage sensors](sensors.md#specification-calibrating-voltage-sensors), with limits that can be changed on the page (owner, 2027-01-01). The installation format is now 2, which 0.0.4 and earlier cannot read.
- **Next:** trying it, and [general circuits](sensors.md#stage-2-general-circuits) on real readings, with the owner's sensors. [Baseline and drift](sensors.md#specification-baseline-and-drift) is published in 0.0.3, with the warning. General circuits are in 0.0.4. The first release for general use comes after testing. The icon is accepted for now (owner, 2026-12-29).
- **Just built, for 0.0.6** (owner, 2027-01-01): entities for [a circuit without power and a voltage out of range](sensors.md#specification-loss-of-power-and-unusual-voltage), with a notice on the cards for the first and the regulations' limits for the second. Next for them: a week on the owner's system, and checking the limits against the text of the regulation, which was offline.
- **Rings** (owner, 2027-01-01): drawn as a double line on the cards and the setup diagram, also when the length is not known. In 0.0.5.
- **Line thickness by cable size** (owner, 2027-01-01): in 0.0.5, on the setup diagram and in the Impedance view only. Load, Voltage and the Board card keep showing their own values. The width is 1.5 px × √CSA, in proportion to the conductor's diameter, so 1 to 35 mm² becomes 1.5 to 8.9 px. Neighbouring sizes such as 1.5 and 2.5 mm² are hard to tell apart, so the labels stay.
- **Cable sizes** (owner, 2026-12-31): the editor offers flat twin and earth by its line size, such as "T&E 2.5 mm²" (owner, 2027-01-01). The earth size follows from the [published figures](reference.md). Separate sizes are for anything else.
- **Incomplete cables** (owner, 2027-01-01): the card says what is missing, such as "no cable size", instead of "cable part known". A length that is not known gets no label on the diagrams, and only the details say so. A Zs that leaves out such a cable says "minimum".
- **Zooming** (owner, 2027-01-01): pinching zooms the tree inside the card, or use the buttons below it. The size is not kept after a reload. In 0.0.3. Works on the owner's phone, after resetting the app's frontend cache.
- **Guesses from the live resistance** (owner, 2027-01-01): in 0.0.4. They give a cable's [length or size](schema.md#from-the-live-resistance). Checked in a separate Home Assistant with made-up load steps: 20 m for 0.30 Ω of 2.5 mm², and 6 mm² for 0.077 Ω over 12 m.
- **Needs time, not work:** the alert limits for releases depend on at least 4 weeks of readings from real meters. The feature can be built and tried before that, with a shorter [learning period](#resistance-monitoring-and-alerts). 0.0.1 has been running on the owner's own system, installed through the Marketplace, since 2026-12-31.
- An older version of the integration may be unable to read an installation once a newer one has saved it. Export it before updating.

## Order of work

1. ~~**Impedance view.**~~ Built.
2. **Live data.** Built: the simulator, sources, live sensors, the selector and the Load and Voltage views.
3. **Resistance estimator:** Python with tests and no Home Assistant code. Built, with a command to run it on exported history. The first trial on real meters gave a steady result for the incomer. No circuit has had enough large steps yet. See [Trial on exported history](sensors.md#trial-on-exported-history).
4. **Integration,** starting with the incomer only. Built to its [specification](sensors.md#step-4-specification-incomer-only). Next, run it on real meters for at least 4 weeks before choosing thresholds. Step 5 can go ahead meanwhile.
5. **Circuit setup** in the integration. Built: the page with the diagram, import and export, and the card shows the installation from the integration.
6. **Per-circuit resistance, baseline, drift and alerts,** with thresholds chosen from the real spread. The first part is built: the supply estimate uses [the installation's own sensors](sensors.md#specification-use-the-installations-sensors), so none are entered twice. So is the wiring to appliances, plugs and sub-boards: [circuit resistance](sensors.md#specification-circuit-resistance). The card shows the results. So are baselines, the change from them and the warning. So are [general circuits](sensors.md#stage-2-general-circuits) (owner, 2027-01-01), not tried on real readings yet.
7. **Inferred cable data.** Built in the integration, ahead of step 6. See [the rules](schema.md#working-out-what-is-missing).
8. ~~**Board card.**~~ Built.

The electrical figures come from free published sources, listed in [Reference figures](reference.md). They do not replace BS 7671. Until the owner has a copy to check them against, they are used as they are and the source is shown to users (owner, 2026-12-28).

## Not planned

- Calculating Zs, or filling in Ze, from live readings.
- Estimating supply cable length or spare transformer capacity.
- A force-directed layout. Nodes stay in the same place between loads.
- Editing circuits by dragging nodes.

## Open questions

1. Which parts of the integration's specification need refining? See [Impedance sensors](sensors.md).
2. Which meters give voltage and current, how often do they update, and to what resolution? This matters for the history trial, not for the design: the card supports whatever is configured.
