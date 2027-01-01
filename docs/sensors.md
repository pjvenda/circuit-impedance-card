# Impedance sensors

For agents working on `circuit-impedance-card`. Read after `CLAUDE.md` and the [strategy](strategy.md), which holds the overall plan. First written 2026-12-26 against commit `f36d922`; keep it up to date as decisions are made and code is written.

These notes cover how to derive resistance from live voltage and current, and where that code should live. They contain no real house data, and none should be added: this repo is public.

## Status of each point

| Point | Status |
| --- | --- |
| Voltage change ÷ current change gives a usable source resistance | Worked through by hand with the owner. Coded in `estimator.py` and tested on synthetic data and tried on one real incomer |
| Creating and maintaining sensors is part of the project's own setup, not left to the user | **Owner decision, 2026-12-26** |
| Do that in a companion integration that also ships the card | **Approved by the owner, 2026-12-26.** The specification may still be refined |
| Using the current of the plug or appliance itself for circuits | **Built, 2026-12-28.** Checked on the simulator, not on real meters |
| Estimates up to smart plugs are optional | **Owner decision, 2026-12-28** |
| Architecture details, setup flow, estimator details, thresholds, entity names | Proposal |
| Calculator project notes mentioned in `CLAUDE.md` | **Owner decision, 2026-12-26:** these notes replace them |
| Voltage probes may be offset, so resistance comes only from voltage changes seen when a circuit is loaded, never from comparing two probes directly | **Owner decision, 2026-12-26** |
| Resistance calculation and monitoring logic lives in this repo | **Owner decision, 2026-12-26** |

Do not treat a recommendation or proposal here as an owner decision.

## What was worked out

**Source resistance from a load step**

    R = -(V_after - V_before) / (I_after - I_before)

Example with made-up figures: a 50 A step that lowers the voltage by 5 V gives 0.10 Ω.

- At the incomer, R is the line-neutral resistance of everything upstream: meter tails, service cable, street main and transformer.
- It mostly shows resistance, not reactance, because household loads are mostly resistive.
- It is **not** Ze or Zs. On TN-C-S the two can be close, because neutral and earth share a conductor outside the house, but never fill in `supply.ze` from it.
- It does not show spare transformer capacity. That is a thermal limit set by everyone's load, while resistance is nearly constant.
- The length of the supply cable can be inferred only roughly (a factor of two or three), because its conductor sizes are unknown. Do not offer this as a feature. For a circuit's own cable, see [From the live resistance](schema.md#from-the-live-resistance).

**Voltage probes cannot be compared directly**

Two meters at the same point can read different voltages, because each has its own offset. The plain difference between two probes is therefore the real drop plus an unknown error, and dividing it by the current does not give a reliable resistance.

Example with made-up figures: a 0.37 Ω circuit at 5 A loses 1.85 V. If the downstream probe reads 1 V low, the difference is 2.85 V, which would give 0.57 Ω. Comparing before and after a 5 A step gives 1.85 V and 0.37 Ω, because the same 1 V is in both readings.

- Accept a resistance only from a load change that was observed: the circuit's current stepped, both voltages settled, and nothing else explains the change.
- Validate it over many such steps and at different loads. The voltage change should grow in proportion to the current. If it does not, something else is involved.
- With little or no current in the segment, the two probes should read the same. What they differ by then is their relative offset. It can be learnt and used to correct displayed drops, but must be rechecked, because it can drift with time, temperature and voltage.
- An offset that changes must not raise a drift alert. Only a change in the resistance found from load steps may do that.
- Using changes removes a fixed offset but not a scale error. A probe that reads 1% high still makes its changes 1% too large.

**Suggesting a calibration** (requested by the owner, 2026-12-26; built from idle readings, see the [specification](#specification-calibrating-voltage-sensors))

The correction is `voltage_offset`. It can also be set by hand, following [these steps](card.md#correcting-voltage-sensors).

**Idle readings are enough to calibrate** (owner, 2026-12-26). With no current in the segment there is no drop, so the difference between the probes is the offset, and no resistance is needed. At mains voltage this also takes in nearly all of a scale error, because the voltage only varies by a few percent. It needs near-zero current through the whole segment, readings taken close together, and several of them.

Where a segment is never idle, its resistance is needed first. Once that is known with reasonable confidence, the card can suggest how far its probes are offset and how to correct them:

    offset = median of (V_upstream - V_downstream - I × R)

- R must come from validated load steps, which are not affected by a fixed offset. Do not use R from cable data: a deteriorating joint would then be mistaken for a probe offset and calibrated away.
- **At least one probe must be marked as known reliable** (owner decision, 2026-12-26). The result is relative: it shows that two probes disagree, not which one is wrong. The user marks the reference, for example after checking it against a calibrated tester. Never assume that the consumer unit's probe is right just because of its position.
- Work outwards from the reference, one segment at a time. If it is not at the consumer unit, correct the consumer unit against it first, then the other circuits against the consumer unit.
- Without a marked reference, report only that probes disagree and by how much. Do not suggest a correction. If two marked probes disagree while idle, say so and suggest nothing until the user has checked them.
- Resistance from load steps needs no reference, because a fixed offset cancels out.
- Show the suggestion with its confidence, such as "Kitchen reads 1.0 V low against Consumer unit, from 40 readings". The user applies it. Never correct silently, and always show that a correction is in use.
- If the offset grows with current, it is not an offset. Suspect the resistance or a scale error, and do not suggest a calibration.
- Suggest it again only when it has clearly changed. Correcting an offset must not alter the resistance baseline.

**What spoils a reading**

- **Resolution.** ±1 V on a 5 V drop is ±20%. A joint adding 0.02 Ω changes a 50 A drop by only 1 V, so one step cannot reveal it. Combine many steps.
- **Other loads.** Neighbours' loads and upstream voltage changes move the reading too. Loads that start at a fixed time, such as a cheap-rate period, coincide across many homes and bias the result. Switching a load off and on mid-session is a better test.
- **Wrong current.** Use the current through the segment being measured. At the incomer that is grid import, not house load: batteries and solar make them differ.
- **Meter position.** The result includes all wiring between the source and the point where voltage is sensed.
- **Timing.** Voltage and current must be sampled together. Slow or separate polling can pair values from before and after a step.
- **Loads switching together.** Another load on the same circuit switching at the same moment adds a voltage change that the measured current does not explain.
- **Temperature.** Copper changes by about 0.4% per °C, so a 30 °C rise adds about 12%.

**Extending it to a circuit inside the house**

    R_segment = -Δ(V_downstream - V_upstream) / ΔI

ΔI must be a step that flows through the whole segment.

Subtracting the upstream voltage removes supply movement, and using changes removes fixed offsets between the two meters. Scale errors remain. This needs:

- a voltage reading at each end of the segment
- the current of a load at or beyond the downstream voltage reading

A smart plug reads voltage at its own socket, so the result covers the wiring up to that socket only. A circuit with only a power sensor can feed the Load view but cannot produce a resistance. With voltage probes along it, it can give a minimum: see [general circuits](#stage-2-general-circuits).

The result is line plus neutral resistance. It says nothing about the CPC.

**Which current to use**

Current measured at the breaker is only right when the load that switched is at or beyond the downstream voltage reading. If a load elsewhere on the circuit switches, its current passes through only part of the cable. With a load halfway along, 0.37 Ω would read as about 0.19 Ω.

For a circuit measured with a smart plug, use steps in the **plug's own current**, while the rest of the circuit is steady:

    R = -Δ(V_plug - V_incomer) / ΔI_plug

- The circuit then needs only a plug reporting voltage and current (or power), plus the incomer voltage. A meter at the breaker is optional.
- If there is a breaker meter, use it as a check: accept the step only when the breaker and plug currents change by about the same amount.
- The same rule applies to a sub-board: use steps that flow through the whole segment.
- On a ring final, the result depends on where the plug is on the ring, so compare a plug only with its own baseline. Moving the plug to another socket needs a new baseline.

Where a meter reports active power, `ΔP / V` is the better current. In small cables the voltage drop follows the resistive part of the load, and RMS currents with different power factors do not subtract exactly.

**Several sources**

- **Incomer:** use signed grid current. Import lowers the voltage and export raises it, so the same formula works in both directions.
- **A battery can hide load steps.** When it covers the house load, grid current hardly moves, so the incomer sees few usable steps. Expect fewer readings, not wrong ones.
- **A battery can also provide steps.** Starting to charge or discharge is often a large step. A fixed tariff start time is still a poor moment, because neighbours do the same.
- **Ramps are not steps.** Batteries respond over seconds and solar drifts with cloud. If the battery answers a load step part way through, the before and after readings no longer match. Reject any pair where a source changed during the settling time.
- **Circuits are less affected.** The plug method compares the plug with the voltage at the consumer unit, so it works whichever source is feeding the house. The upstream voltage must be measured at the consumer unit.
- **A source's own link** can be measured the same way, using the inverter's AC voltage and current against the consumer unit.
- **Separate inverters:** read each inverter's own current. Rejecting a pair needs to know that either one changed.
- **Grid disconnected:** stop collecting incomer steps, because the readings would describe the inverter and not the supply.

## Expected accuracy

Synthetic test, 1,000 trials per case, showing the range that holds 90% of the median estimates. It assumes voltage and current are perfectly paired, so real results will be worse. Incomer cases include random supply movement, with a larger shift in 10% of steps.

| Case | Voltage resolution | 20 steps | 100 steps |
| --- | --- | --- | --- |
| Incomer, true 0.10 Ω, 10–40 A steps | 1 V | 0.085–0.113 | 0.093–0.105 |
| Incomer, true 0.10 Ω, 10–40 A steps | 0.1 V | 0.090–0.110 | 0.096–0.105 |
| Incomer, true 0.10 Ω, 3–15 A steps | 1 V | 0.050–0.144 | 0.084–0.119 |
| Circuit, true 0.37 Ω, 2–13 A steps | 1 V | 0.343–0.398 | 0.357–0.384 |
| Circuit, true 0.37 Ω, 2–13 A steps | 0.1 V | 0.364–0.377 | 0.367–0.373 |

- A joint adding 0.05 Ω to a circuit looks detectable from tens of good steps. A joint adding 0.02 Ω at the incomer needs large steps and many of them.
- The median did about as well as current-weighted and least-squares fits, which supports using it.
- With enough steps, temperature becomes the larger problem: 30 °C adds about 0.044 Ω to 0.37 Ω, close to the size of that joint.
- Pairing error was not simulated in this table and is the main unknown. The estimator's tests cover late, slow and separately polled readings, but not how real meters behave. Many meters report voltage and current separately, or only after a set change.

## Trial on exported history

`dev/trial.py` runs the estimator on a CSV from Home Assistant.

1. In Home Assistant, open **History**, choose the sensors and a period within the last 10 days, then **Download data**. Older data may be hourly averages, which are no use here.
2. Keep the file outside the repo. The command refuses files inside it, and `.gitignore` excludes `*.csv`.
3. Run it for a circuit, using the plug's own current or power:

       python3 dev/trial.py ~/history.csv \
         --current sensor.plug_power:W --voltage sensor.plug_voltage \
         --upstream sensor.incomer_voltage --report-within 10

4. For the incomer, leave out `--upstream`, use signed grid current with import positive, and add each battery or inverter:

       python3 dev/trial.py ~/history.csv \
         --current sensor.grid_power:W --voltage sensor.incomer_voltage \
         --source sensor.battery_power:W --source sensor.solar_power:W \
         --grid binary_sensor.grid_status --report-within 10

- Units are `A`, `mA`, `W` or `kW`. A minus sign reverses the direction, such as `:-W`.
- History leaves out repeated values, so a silent voltage sensor looks the same as a slow one. `--report-within` says how long a sensor can take to report a change, up to 30 seconds. Without it, many steps are rejected as `not_aligned`. Set it from how the meter really behaves: too low a value pairs old voltages with new currents, and the resistance comes out too small.
- Where voltage arrives late, raise `--guard` to at least the delay. Cloud-polled sensors can take 30 seconds. Too short a guard makes the resistance come out too small. Compare a few values: the result should stop changing.
- The output shows how often each sensor reports, its smallest change, accepted and rejected steps, and the median for each day. The spread between days is what the drift thresholds should be based on.

## Where sensors should be created

| Option | Assessment |
| --- | --- |
| User creates template sensors | Works today, but is error-prone, repeated per circuit, and the maths is awkward in templates |
| Card creates helpers from its editor | Possible in principle by calling Home Assistant's config flow API. Not recommended |
| **Companion integration creates them, and ships the card** | **Chosen** |

**Why not the card itself**

- The config flow endpoints need an admin user (checked in core, `components/config/config_entries.py`).
- A card runs only while a dashboard is open, so it cannot collect steps or raise alerts.
- It has no dependable lifecycle. Copying a card could duplicate its sensors, and deleting it would leave them orphaned.
- The template helper's UI flow has no triggers option (checked in core), so a helper created that way cannot hold the paired history an estimator needs.

**Why the integration**

- It runs continuously, can restore its state after a restart, and owns its entities.
- Setup and maintenance happen in Home Assistant's own dialogs, which is what the owner asked for in substance.
- Alerts work through ordinary automations.

## Proposed architecture

The integration is approved. The details below are a starting point and may change.

    custom_components/circuit_impedance/   Python: setup, estimator, entities
      frontend/circuit-impedance-card.js   built card, copied in at release
    src/                                   TypeScript card, unchanged role

**Responsibilities**

- **Integration:** circuit list, source sensors, estimation, baseline, drift, alerts.
- **Card:** layout, views, static Zs from cable data, and showing the integration's entities.
- Limits and pass or fail stay only in `src/model.ts`. The integration calculates Zs itself for its overview, in `inference.py`. A test keeps its copper resistances the same as the card's.

**Setup**

- One config entry per installation (grid supply, incomer voltage and signed current sensors).
- The next two points are replaced by one document per installation (owner decision, 2026-12-28). See [Storage in Home Assistant](schema.md#storage-in-home-assistant).
- One config subentry per other source, such as solar or a battery.
- One config subentry per circuit, with a reconfigure flow. The form is built on the server, so the parent list can offer the current circuits.
- Match `NodeConfig` field names so both sources feed the same `buildTree`.

### Card config: exactly one of

- Neither, or `entry: <id>`: circuits come from the integration, through its WebSocket command. The id is needed only if there are several installations. **Built, 2026-12-28.**
- `nodes: [...]`: manual YAML. Keep this working without any sensors.

The command is `circuit_impedance/subscribe`, with an optional `entry`. It is in `websocket.py`.

- It sends `{ entry, config }` at once and after every change. `config` is what the card would accept as YAML, plus marks for guesses and gaps, or null if nothing has been described yet.
- It sends `{ entry, removed: true }` when the installation is removed.
- Errors are `not_found`, and `several` when an `entry` is needed.
- Any signed-in user can call it, because people who are not administrators also see dashboards. It includes names, notes on guesses, test results and entity names.

**Entities, only where the inputs exist**

| Entity | Purpose |
| --- | --- |
| `sensor.<circuit>_line_neutral_resistance` | Line-neutral resistance, Ω. Never name it Zs or impedance |
| `sensor.<circuit>_resistance_change` | Change from baseline, % |
| `binary_sensor.<circuit>_resistance_high` | Problem state for automations |
| Diagnostic: accepted steps, last accepted step, rejected steps by reason | Shows whether the estimate can be trusted |

**Estimator, first version** (steps 1 to 4 are built in `custom_components/circuit_impedance/estimator.py`; its `Settings` are starting values)

1. Detect a step: the plug's current (or grid import, at the incomer) changes by more than a set minimum, then settles.
2. Pair voltage and current from just before and just after. If either voltage reading is missing or dead, discard the step and report the resistance as unknown, not the last value. Reject the pair if the readings are stale or not aligned.
3. Reject negative or implausible results. Count rejected steps by reason: "no steps large enough" and "readings not aligned" need different fixes.
4. Record the current level and time of each accepted step, so results can be compared at similar load and temperature. Report the median of recent accepted steps, and unknown until there are enough.
5. Set the baseline only when the user confirms it, after the [learning period](strategy.md#resistance-monitoring-and-alerts). Allow a reset after electrical work.
6. Alert only on a sustained rise beyond the temperature allowance.

Keep it in a module with no Home Assistant imports and test it on synthetic data: noise, coarse resolution, delayed samples, a neighbour's step, a load elsewhere on the circuit, two loads switching together, a battery that responds part way through a step, export, and a slow rise.

Every result is an estimate and does not replace inspection and testing.

**Commands for the [page](strategy.md#setting-up-circuits)** are in `editor.py` and `files.py`, and only for administrators:

- `circuit_impedance/edit`, with an optional `entry`, sends the card's config and every item with its place, the values of its form, the fields that apply, its calculated Zs, guesses and discrepancies, an overview, and a `version`. It sends them again after each change.
- `circuit_impedance/change` makes one change: `start`, `add`, `put`, `move` or `remove`. It needs the `version` that was being looked at. The answer is one of:
  - `saved`, with the `item` to show next
  - `problems`, a list of what to put right
  - `clears`, the estimates whose load steps would be deleted. Send the change again with `clear: true` to go ahead
  - `resumes`, the estimates that have earlier steps. Send it again with `steps: keep` or `steps: clear`
  - `stale`, because the installation is no longer the given `version`
- `circuit_impedance/import` takes a `text` and the `version`. With `connected_to` it adds to that item, and otherwise it replaces the installation. Apart from `problems` and `stale`, the answers are, in this order:
  - `sensors`, those named in the text and whether each exists here. Send the text again with `sensors`, each with the one to `use`
  - `review`, what would change. Send all of it again with `save`, set to the review's `clears`, to go ahead
  - `saved`
- `circuit_impedance/export` gives the `text` of an `item` and everything connected through it, with `sensors: true` to include those.
- `circuit_impedance/steps` lists the estimates that have load steps, and the `baselines` of those that are running. `circuit_impedance/restart` deletes the steps and baseline of one `item`. The supply is `null`.
- `circuit_impedance/baseline` with the action `confirm` sets what was learned for one `item` as its baseline, and `renew` starts learning again. The answer is `saved` or `problems`.
- `circuit_impedance/settings` saves `steps_needed`, the load steps before a resistance is shown, and `learning_days`, the days before a baseline can be set. They are kept beside the installation in the entry's options, so exports leave them out.
- Nothing is saved with any answer but `saved`.

## Step 4 specification: incomer only

Status: **confirmed by the owner and built, 2026-12-28.** Checked on the simulator, not yet run on real meters. Refined from the first trial on real meters. Where this differs from the proposed architecture above, this section applies to step 4.

**Goal:** one sensor showing the line-neutral resistance of the supply, running continuously for a few weeks, so that drift thresholds can be chosen from its real spread.

**Not in this step:** circuits, other sources, baseline, percentage change, alerts, WebSocket command, or packaging the card. The card and its release stay as they are. Single-phase only.

**What the trial showed**

| Finding | Effect on the specification |
| --- | --- |
| Voltage from a cloud service arrived up to 30 s after the load changed. A 5 s guard read a few percent low | The timing is set from the slowest sensor, not fixed at 5 s |
| Only a few usable steps a day, in a house with a battery. The first 20 took days | Steps must survive restarts |
| The median of 50 steps moved much less than the median of 20 | Report from 20 steps, use up to 50 |
| Checking the battery and solar sensors made almost no difference, because the grid current already shows when they respond | Leave other sources out of this step |
| One current sensor gave only the size of the current, not its direction | Ask for signed readings, and detect a reversed sign |

**Trial settings,** for repeating it on the same kind of meters: a grid power sensor every 5 s, and a cloud voltage sensor every 30 s. They gave a steady result with `--guard 30 --window 40 --report-within 30 --min-step 4`. The plugs tried had loads below 2 A or no usable steps, which is too weak. The results are house data, so they are not kept here.

**Setup form** (replaced by [the installation's sensors](#specification-use-the-installations-sensors), with the same fields and rules)

| Field | Rules |
| --- | --- |
| `name` | Defaults to "Supply" |
| `voltage` | Required. Sensor with device class `voltage`, at the incomer or consumer unit |
| `power` or `current` | Exactly one. Signed grid reading, import positive. Units come from the entity: W, kW, A or mA. Power is preferred |
| `invert` | Off by default. For sensors that are positive when exporting |
| `grid_status` | Optional `binary_sensor`, on while connected |
| `update_interval` | How long the slowest of these sensors takes to show a change. 5 to 60 s, default 30 |
| `min_step` | Smallest load change used. 2 to 20 A, default 4 |

- Field names match the card's `supply` and `grid_status` options.
- `update_interval` sets three estimator settings, so users never see them: `guard` and `report_within` equal it, and `window` is 10 s longer, with a minimum of 30 s.
- The form explains that the voltage must be measured near the meter. A plug on a circuit adds that circuit's wiring whenever something else on it is in use.
- Changing a sensor or `invert` clears the stored steps, after a warning. Changing only the timing or minimum step keeps them.

**Entities** (one device per entry)

| Entity | Details |
| --- | --- |
| `sensor.<name>_line_neutral_resistance` | Ω, 3 decimals, `state_class: measurement` so that long-term statistics are kept. Unknown until there are 20 steps. No device class, because Home Assistant has none for resistance |
| `sensor.<name>_resistance_status` | Diagnostic, one of the states below |
| `sensor.<name>_accepted_steps` | Diagnostic. Total since the steps were last cleared |
| `sensor.<name>_last_accepted_step` | Diagnostic timestamp |

Status, first match wins:

| State | Meaning |
| --- | --- |
| `sensor_unavailable` | A voltage, current or `grid_status` reading is missing, or a voltage or current sensor has gone silent |
| `grid_disconnected` | `grid_status` is off. The last resistance stays, and no steps are collected |
| `collecting` | Fewer steps than needed: 20, or the number chosen on the page |
| `wrong_direction` | Voltage rises when import rises. The sign is probably reversed. No resistance is shown |
| `too_coarse` | Voltage changes are smaller than the meter can show, or lost in noise. No resistance is shown |
| `inconsistent` | Small and large steps disagree. The resistance is shown, but should not be trusted |
| `ok` | None of the above |

Rejected steps by reason, and the standard error, go in the status sensor's attributes and are not recorded. Names and descriptions say line-neutral, never Zs, Ze or impedance.

**Collecting readings**

- Listen to both state changes and state reports. Home Assistant fires a report when an integration writes the same value again, which the exported history leaves out. Some integrations do not write unchanged values, so `report_within` is still needed.
- Treat a voltage or current sensor that has been silent for 10 minutes as missing. Without this, a frozen voltage sensor looks like steps with no voltage change, and pulls the result down.
- Use the time in the event, not the time it is handled. Never let time run backwards: move a late reading up to the latest time seen.
- Advance the estimator's clock every 10 s, so a step completes without a new reading.
- `unavailable`, `unknown` and unexpected units are missing readings, never zero.

**Storage**

- Save accepted steps and the rejection counts in Home Assistant's storage, shortly after each accepted step and at shutdown. Reload them at startup. Removing the entry deletes the file.
- Keep the latest 1,000 steps with time, current before and after, and voltage drop. The estimate uses the latest 50. The rest are for choosing thresholds.
- A step in progress during a restart is lost.
- Home Assistant's diagnostics download includes the stored steps and settings, but not entity names. It is still house data: never attach it to a public issue.

**Changes made in `estimator.py`** (still no Home Assistant imports, each with tests)

1. Export and restore steps and rejection counts.
2. Keep more steps than the estimate uses. The default for the estimate changed from 100 to 50.
3. Report a reversed sign, instead of only returning no result.
4. Time out a silent sensor.

**Files**

    custom_components/circuit_impedance/
      manifest.json  __init__.py  config_flow.py  sensor.py  diagnostics.py
      collector.py   feeds events to the estimator, and stores steps
      estimator.py   as now
      translations/en.json

**Development and tests**

- Mount the integration read-only into the development container, and point it at the simulator. **Switch the oven and kettle every minute** in the test dashboard makes the load steps. Set the slowest sensor to 5 s, because the default of 30 s needs longer between steps.
- `npm test` keeps running the tests that need no packages. Tests for setup, storage and restarts need Home Assistant's test package, so they are in `test/ha` and run as a separate CI job, next to `hassfest`.
- Until there is a release, install it by copying the folder into `config/custom_components/` and restarting Home Assistant.

**Done when**

1. The simulator's supply resistance is found within 10%, with loads switched by an automation.
2. The steps survive a restart.
3. Each status appears when its cause is simulated.
4. On the owner's system, the result agrees with the history trial within the spread seen there.

Then leave it running for at least 4 weeks before choosing drift thresholds in step 6. Step 5 does not have to wait.

## Specification: use the installation's sensors

Status: **confirmed by the owner and built, 2026-12-28.** First part of step 6 in the [strategy](strategy.md#order-of-work). It changes where the supply estimate gets its sensors, not how it works.

**Problem:** the same sensors could be entered twice, in the setup form and on the installation's items. The setup form came first, before the integration could describe an installation. The owner agrees that asking twice makes no sense (2026-12-28). The card preferred the items, while the estimate used only the setup form, so the two could disagree without anyone noticing.

**Goal:** each sensor is entered once, in the installation. Load steps collected so far are kept.

**Not in this step:** estimates for circuits, showing resistance on the card, baselines and alerts.

### Where each setting goes

| Setup form before | In the installation |
| --- | --- |
| `power` or `current`, `invert` | The `grid` item |
| `grid_status` | The `grid` item. One on the islanding switch also works. The grid's comes first, also for the card |
| `update_interval`, `min_step` | The `grid` item, on its form for the first time |
| `voltage` | The first item, usually the consumer unit |

- **Voltage for the estimate** is the grid's own `voltage`, or the first item's if that is empty. Use the grid's for a sensor at the meter, when the first item has a different one. The card keeps showing the first item's.
- `voltage_offset` is ignored, because a fixed offset cancels out.
- Sign, units and defaults stay the same: import is positive, 30 s and 4 A.
- The limits also stay: 5 to 60 s and 2 to 20 A. Importing a value outside them is refused.

### When there is an estimate

It runs when there is a grid with one `power` or `current` sensor, and a voltage sensor as above. Otherwise there are no resistance entities, and the overview says what is missing.

- If the grid has both `power` and `current`, power is used.
- **Lists are not used,** unless they have only one sensor. Sensors that are added up change at different moments, which looks like load steps that did not happen. The card still accepts lists.
- `grid_status` follows the card's rules: `off`, `disconnected` and the other words in `src/live.ts` mean disconnected. `unavailable` and `unknown` are missing readings. Anything else means connected. The form offers binary sensors, sensors and switches, because some systems report it in words.

### Setup and changes

- **Adding the integration** asks only for a name. Sensors are never asked for there. The next step is to describe the installation, by starting with a consumer unit and grid or by importing one, and sensors are entered on its items.
- **Reconfigure is removed.** Sensors are changed on the item, so there is only one place.
- **Before clearing steps, ask.** Changing the voltage, power or current sensor used by the estimate, or its sign, clears the collected steps. The item form and the import review say so and need confirming. There is no question if no steps have been collected. Changing the timing, `min_step`, `grid_status` or `voltage_offset` keeps them.
- Removing the sensors or the grid stops the estimate but keeps the steps. They return if the same sensors do. Home Assistant shows the entities as unavailable meanwhile, which keeps their names and history.
- **Importing** a file that has sensors adds a step to [match them](schema.md#matching-sensors) to the ones in this Home Assistant. A file without sensors, which is how exports are made by default, keeps those already on matching items.
- The integration reloads only if something the estimate uses has changed, because a reload loses a step in progress.
- The same supply voltage sensor cannot be used by two installations.

### Existing setups

Moved automatically when Home Assistant starts with the new version. The steps stay, because they are still matched to the same sensors and sign.

| Found | Result |
| --- | --- |
| Nothing described yet | A consumer unit and a grid are created with the sensors |
| Described, without a grid | A grid is added to the first item, because grid sensors were set. `backup: yes` is removed from anything with no islanding switch between it and that grid, with a warning in the log |
| The item's sensor is empty or the same | The setup sensor is written there |
| The first item has a different voltage sensor | It stays, and the setup one goes on the grid. Nothing is lost |
| The grid has a different `power`, `current`, `invert`, `voltage`, `grid_status` or timing | The setup form's replace them, because the steps came from those. A warning in the log names both |
| `update_interval` or `min_step` outside the limits, on any item | Moved to the nearest limit, with a warning in the log |

An older version of the integration cannot read the entry afterwards.

### Code

- `supply.py` works out the estimate's sensors and settings from an installation, or why there are none. It is now `estimates.py`, which also covers circuits.
- `migration.py` moves the setup form's sensors, for entry version 2.
- `matching.py` matches the sensors named in an import.
- None of these import Home Assistant. `collector.py` and `diagnostics.py` use `supply.py` instead of `entry.data`.

### Done when

1. An existing setup keeps its steps, resistance, entities and history after the move, in every case in the table above.
2. The card and the estimate use the same grid sensors.
3. Changing a sensor asks first, then clears the steps. Changing the timing or a circuit does neither.
4. The integration can be added with only a name, and used with the card without sensors.
5. The simulator's supply resistance is still found within 10%.

## Specification: circuit resistance

Status: **stage 1 confirmed by the owner and built, 2026-12-28.** Checked on the simulator, not yet run on real meters. Stage 2 is proposed and not built. Second part of step 6 in the [strategy](strategy.md#order-of-work).

**Goal:** the line-neutral resistance of the wiring from a board to points where voltage is measured, collected in the same way as the supply's. Collecting takes weeks, so it comes before showing the results.

**From the owner, 2026-12-28:**

- Estimates up to smart plugs are optional, because plugs are moved and reused.
- Resistance can be found at devices that measure their own voltage and power or current, such as a car charger or immersion heater. It can also be found on a general circuit with a power meter and one or more voltage probes along it.
- Results are worked out from there back towards the supply or supplies.

**Stages**

| Stage | Covers | Result |
| --- | --- | --- |
| 1 | Points where the load and the voltage reading are in the same place | The full resistance between the two ends |
| 2 | General circuits, where the load can be anywhere | At least this resistance, shown as "≥" |

Stage 1 mostly uses what the estimator already does. [Stage 2](#stage-2-general-circuits) needs new logic, and its details are to be settled after stage 1.

**Not in either stage:** the card, baselines, percentage change and alerts. The results are ordinary Home Assistant sensors until then.

**What to expect:** only a load that switches by at least 2 A (about 460 W) gives a usable step, such as a car charger, immersion heater or kettle. No circuit had enough large steps in the [trial on exported history](#trial-on-exported-history), so this has not been shown to work on real meters.

### Which items get an estimate

| Item | Estimate | Why |
| --- | --- | --- |
| `appliance` (new) | On by default | Hard-wired, so it stays where it is, and it measures voltage at its own end of the cable |
| `board`, other than the first item | On by default | Everything it measures flows through the whole cable feeding it |
| `plug` | Off by default | It can be moved. Turn it on for one that stays in its socket |
| `circuit`, `spur` | Not by itself. A plug on it that measures voltage can use its meter: [stage 2](#stage-2-general-circuits) | A load part way along uses only part of the cable |
| `junction`, `islanding_switch`, `solar`, `battery`, `generator` | Not yet | Possible with the same method, but left out to keep this small |

**Additions to the [installation format](schema.md)**

| Addition | Applies to | Meaning |
| --- | --- | --- |
| `appliance` | A new kind | A hard-wired appliance on a circuit or spur. Like a `plug`, it has no cable of its own and nothing connected to it. Its sensors are at the appliance, not at the breaker |
| `estimate` | `appliance`, `plug`, and any `board` but the first item | `yes` or `no`. On the forms: "Estimate the resistance of the wiring to here" |
| `single_load` | `circuit` | `yes` if the circuit feeds only one appliance |

**Voltage** comes from the item's own sensor.

**Current** comes from the item's own `power` or `current` sensor. For a plug without one, see [stage 2](#stage-2-general-circuits). An appliance without one can use the meter on its circuit, but only if that circuit has `single_load: yes`. The software cannot check this, so the form explains that anything else on the circuit makes the result wrong. There is no estimate if the installation shows a second appliance or plug on that circuit.

As for the supply, power is preferred, lists are not used and `voltage_offset` is ignored.

**The other end** is the nearest board, islanding switch or junction above it that has one `voltage` sensor.

- The result covers all the wiring between the two. If a sub-board has no voltage sensor, an appliance on it is compared with the main board, and the result includes the cable between the boards. The entity names both ends, so that this is clear.
- A voltage sensor on a circuit or spur is never used, at either end. A meter at the breaker often reports voltage as well, and that is the board's voltage, not the far end's.
- The sensor on the grid is not used either. Enter a voltage measured at the consumer unit on the consumer unit.
- On a ring, the result depends on where the appliance or plug is on it, so compare it only with its own earlier results.
- **Another supply on the way** prevents an estimate, unless it is solar. If a battery joins at a sub-board without a voltage sensor, it can feed a load beyond that board itself. The current then does not flow through all of the wiring, and the result would be wrong. The overview asks for a voltage sensor on that board. (Added while building.)
- **Sign:** for an appliance that can also supply the house, positive means supplying, as elsewhere in the format.

### Moving or reusing a plug

| What happens | Effect on the estimate |
| --- | --- |
| Another appliance in the same plug and socket | None. The result describes the wiring. With loads below 2 A it stops updating |
| Moved to another socket on the same circuit | **The software cannot tell.** Old and new steps mix, and the result shifts as if the wiring had changed. Use **Start again** |
| Moved to another circuit, and the installation updated | It asks, then clears the steps |
| Moved to another circuit, and the installation not updated | If the old circuit has a meter, steps are rejected because the two disagree. If not, they mix as above |

- The form says this when the estimate is turned on for a plug.
- Turning an estimate off stops it and keeps its steps. Turning it on again asks whether to keep them or start again. An import that turns one on continues with them, and its review says so.
- Planned with the drift alerts: a sudden, lasting change asks whether the plug has been moved. It never resets by itself, because a failing connection could look the same.

### Collecting

The estimator already handles two voltages and a breaker meter, and has tests for both.

- **Supply changes cancel out,** because both ends see them. Steps are collected whether or not the grid is connected, and `grid_status` is not used.
- **A meter on the circuit is a check.** If a circuit or spur between the two ends has one `power` or `current` sensor, a step counts only when that meter changes by about the same amount. If there are several, the nearest to the item is used. A sub-board has no such check, and neither does an appliance that uses the circuit's meter as its own.
- **A quiet check meter is not a fault.** An idle one can say nothing for hours. The status is `sensor_unavailable` only when Home Assistant shows it as unavailable or unknown. If it is frozen, every step is rejected as `breaker_mismatch`, which the status attributes show.
- **An idle load is not a silent sensor.** This needs a change in the estimator. It now takes a current sensor that says nothing for 10 minutes as missing, then misses the next step. A load at 0 W can be quiet for hours, because some integrations do not write unchanged values. For these estimates, the current is taken as unchanged for as long as the voltage sensor at the same item keeps reporting. The supply keeps the present rule.
- **Timing:** `update_interval` on the item covers its own sensors, the voltage at the other end, and any meter used on the circuit. 5 to 60 s, default 30.
- **Smallest load change:** `min_step` on the item. 2 to 20 A, default 2 instead of the supply's 4, because loads on circuits are smaller.
- 20 steps are needed before a result is shown, and the latest 50 are used, as for the supply.
- The 20 can be changed on the integration's page, from 5 to 50, for the whole installation (owner asked for fewer while testing, 2026-12-30). The default is the same in every build. With fewer than 15, small and large steps cannot be compared, so `inconsistent` is not noticed. The card marks a result from fewer than 20.
- There is no minimum time. Only the timing around each step is fixed by the sensors: see `update_interval`. It is not relaxed for testing, because steps would then be measured before the sensors have settled.

### Entities

One device for each item, named after the installation and the item, and linked to the installation's device.

| Entity | Details |
| --- | --- |
| Line-neutral resistance | As for the supply. Attributes name the two ends |
| Resistance status | Diagnostic. The same states as the supply, without `grid_disconnected` |
| Accepted steps, last accepted step | Diagnostic, and off by default, so that ten items do not add forty entities |

- Names and descriptions say line-neutral, never Zs, Ze or impedance. The result says nothing about the earth path.
- Renaming an item renames its device. Entity ids and history stay.
- The overview says for each appliance, plug and sub-board what the estimate uses, what is missing, or that it is turned off. For a circuit or spur with both power or current and voltage, it says why there is none.

### Changes that clear the steps

The steps describe one stretch of wiring, seen by certain sensors. **Ask first, naming each estimate that would lose its steps,** in the item form, when removing an item, and in the import review. There is no question if none have been collected.

| Change | Steps |
| --- | --- |
| The voltage, power or current sensor used, or its sign | Cleared |
| The voltage sensor at the other end, or which item that is | Cleared, for every estimate that uses it |
| The items between the two ends, such as moving a plug to another circuit | Cleared |
| Removing the item | Deleted, with its entities |
| Removing its sensors, or turning the estimate off | Kept. They return if the same sensors do, as for the supply |
| Timing, `min_step`, the meter used as a check, names, cable sizes or lengths, breakers, tests | Kept |

**Start again** is a button beside each estimate on the page, for the supply or any item (in a menu until 2026-12-29). The software cannot see a plug moved to another socket on the same circuit, or a repaired connection, and both change the resistance. It asks for confirmation.

### Code

- `installation.py` and the forms get the additions to the format. `card.py` draws an `appliance` like a `plug`, without a Zs.
- `supply.py` becomes `estimates.py`. It lists every estimate for an installation: its sensors, its two ends, what its steps describe, and why an item has none.
- `collector.py` follows one estimate, for the supply or an item. One clock serves them all.
- `estimator.py` gets the rule for an idle load.
- **Storage:** a file for each item, next to the supply's, which stays as it is. Nothing has to be migrated, and a new step rewrites only its own file.
- The integration still reloads as a whole when any estimate changes. This can lose a step in progress on other circuits, but none already collected.
- `options_flow.py` gets the timing fields on these items, the wider confirmation, and "Start an estimate again".
- Diagnostics include each estimate without entity or item names.

### Development and tests

- The simulator gets three more things: a hard-wired appliance on a circuit of its own, with a power meter at the board and a voltage reading at the appliance; a smart plug on the kettle, on part of the kitchen cable; and a switch that turns the kettle on and off by itself. The garage already has a power and a voltage sensor, so it can serve as the sub-board.
- Tests without Home Assistant: choosing the current and the other end, each reason for no estimate, what clears the steps, and a load that is idle for hours before a step.

### Done when

This is for stage 1.

1. The resistance to the simulator's appliance, plug and sub-board is found within 10%.
2. The plug's result stays within 10% while the oven, on the same circuit, switches at other times.
3. A load that has been idle and silent for hours still records its next step.
4. A plug has no estimate until it is turned on.
5. The supply keeps its steps, entities and history.
6. Each change in the table above keeps or clears the steps as it says, and asks first where it should.
7. On the owner's system, at least one item reaches 20 steps with a result that is steady from day to day.

### Stage 2: general circuits

A circuit with a power meter at the board and one or more voltage probes along it. The meter says how large a load step was, but not where the load is:

| Where the load is | What a probe's voltage change gives |
| --- | --- |
| At the probe or beyond it, on a radial | The full resistance from the board to the probe |
| Before the probe, or on another branch | Only the part of the cable they share, so it is too low |
| Elsewhere on a ring | Too low, because current flows both ways round |

- **Each probe gets its own result,** shown as "≥". It comes from the highest group of steps that agree, not the median of all, so that loads nearer the board do not pull it down. A single high step is noise, so a group needs enough steps to count. The [trial](#trial-on-made-up-data) shows how to find that group.
- **Several probes help on a radial.** If a probe further along drops clearly more than a nearer one, the load is beyond the nearer one, so that step gives the full resistance to the nearer one. This compares changes only, so probe offsets do not matter.
- **Drift is weaker evidence here.** Using an appliance in a different socket can look like a change in the wiring. Compare only similar steps, and never treat the result like one from stage 1.
- The grouping has been tried on made-up data only. The card says how far to trust a result. Review it with real readings before a release for general use.

#### Trial on made-up data

2027-01-01, with the code that is used. A radial with 0.37 Ω of line and neutral, a meter at the board and a probe 60% of the way along. Loads of 2 to 13 A switch at five places, with 0.15 V of noise on each voltage reading and a cable that warms by up to 10 °C.

**Simply taking the highest steps that agree within 8% fails.** With 5 steps needed, it read up to 33% too high when many loads were beyond the probe, because it picks out the noise.

**The highest peak works.** Each step counts as a spread as wide as its own error, which is smaller for larger loads. The result is the highest peak that has at least 10 steps and is at least 15% as high as the highest density:

| Steps at or beyond the probe | Result ÷ true value, readings in 0.1 V | Readings in 1 V |
| --- | --- | --- |
| None | 0.64 | 0.54 |
| 30% | 0.97 | 0.63 |
| 60% | 1.01 | 0.93 |
| All | 1.02 | 1.01 |

- These are typical results of 80 runs with 200 steps each. None was more than 10% too high. With 50 steps, up to 2% were.
- **It can be far too low** if few loads are beyond the probe, and nothing in the readings shows that. So it must never be used to say that a cable is short or a connection good.
- **Noise makes it read too high.** With twice the noise, up to 5% of runs were more than 10% too high, or 12% with 50 steps. A sensor that reports only every 30 s [has about that much](#trial-on-made-up-data-1). With four times the noise, it was up to half of them. Since 0.0.5 the [measured noise](#noise) is used if it is more than assumed, which [lowers this](#trial-on-made-up-data-1).
- On a ring, an earlier version of the same rule typically gave half of the most that the probe can show, which is itself at most a quarter of the loop.

#### Specification

Confirmed by the owner and built, 2027-01-01. Not tried on real readings yet.

1. **Format:** no new kind. A probe is a `plug` with a voltage sensor, `estimate: yes` and no power or current sensor of its own. It uses the meter of its circuit, or of its spur if that has one. A further meter on the way is the check, as in stage 1.
2. **Voltage probes are never compared with each other** (owner). Only how much each one changes at a step is used, so a probe that reads low or high makes no difference.
3. **Order along the circuit** is not entered. Each probe gets its own result. Comparing the changes of several probes can come later, if real readings show that it helps.
4. **Steps needed:** 50, which is 2.5 times the number set on the page. The latest 200 that are large enough are compared. A step is large enough if its error is at most 0.09 Ω: about 2.4 A with voltage readings in 0.1 V, and about 7 A in whole volts.
5. **Shown as "≥",** without "±", with the number of steps that agree and a note that it can be far too low. The entity is called "Line-neutral resistance, at least".
6. **Status `scattered`** means that too few of the larger steps agree. `inconsistent` is not used, because small and large loads can be in different places.
7. **No baseline, change or warning,** because using a load in another socket looks like a change.
8. **No guess of a length or size** from it.
9. **Adding a power or current sensor to the plug** makes it a normal estimate, and clears the steps after asking.

The 0.15 V, 0.09 Ω, 10 steps, 15% and 200 steps are our own choices from this trial, to be reviewed with real readings.

### Later

**Sections by subtraction,** with the results on the card. For example, main board to appliance, less main board to sub-board, leaves sub-board to appliance. Only resistances found from load steps are subtracted. Errors add up, so short sections are less certain, and the result is marked as an estimate.

**Spurs on ring circuits** (requested by the owner, 2026-12-28; noted only, not to be built yet). There should be a way to find out which points are spurs off a ring, and to describe and measure them. The owner suggests a smart plug as a temporary probe at the point where the spur joins.

How this could work, from reasoning only and not tested. X is the socket where the spur may join, and S is the point that may be on the spur. Voltage is measured at both:

| Load at | Compare | Meaning |
| --- | --- | --- |
| X | S drops as much as X | S is probably fed through X. Elsewhere on the ring, it would drop less |
| X | S drops clearly less than X | S is not fed through X. Try another socket |
| S | How much more S drops than X, divided by the current | The resistance of the spur's cable, if S is fed through X |

- Points close together on a ring differ very little, so an equal drop does not prove a spur. It depends on the meters' resolution and needs a large load and several steps.
- A spur that joins at a junction box has no socket to put a plug in.
- Steps from a temporary probe describe one place for a short time. Keep them apart from the plug's normal estimate, and end the test before the plug is moved.
- To settle: how to start and end such a test, how the format describes where a spur joins the ring (positions around a ring are unsupported at present), and how that would affect Zs, which now treats every spur as joining at the ring's (r1+r2)/4 point.
- Word the result as a guess, as in [Wording](schema.md#wording). Confirming a spur is for a qualified electrician.

### Next

The card shows these results in the next step, before stage 2 (owner, 2026-12-28): see the [proposed specification](#specification-resistance-on-the-card).

## Specification: resistance on the card

Status: **confirmed by the owner and built 2026-12-28.** Follows stage 1 of [circuit resistance](#specification-circuit-resistance).

**Goal:** see the estimated resistance of the supply and of the wiring, and how far to trust it, by selecting an item on the card.

**Not in this step:** anything new on the diagram itself, baselines, change over time, alerts, general circuits, sections by subtraction, and showing resistance from other sources in the card's own YAML.

### What is shown

A block in the details panel, below what the view already shows. It is the same in the Impedance, Load and Voltage views. Made-up example:

    Line and neutral (L-N) resistance, live estimate
    Consumer unit to Garage          0.334 Ω ± 0.004
    Status                           OK
    Load steps                       50 used, 212 collected
    Last step                        2 hours ago

    Measured from voltage drop under load. Zs (L-E) is different: it uses
    the earth wire, which this cannot check. Not a substitute for
    inspection and testing.

- **The supply's** is shown when the grid is selected: "Supply, up to the voltage sensor".
- **The wiring's** is shown on the appliance, plug or board at its far end, and names both ends. It can cover several cables.
- **±** is the standard error. It covers scatter only, not the accuracy of the meters or temperature, and its hover text says so.
- **Select the value** to open Home Assistant's own history of it. The card draws no graph.
- **No colour, percentage or limit.** There is no published limit for this value, and it must not look like a Zs result.

### When there is no value

| Situation | Shown |
| --- | --- |
| Fewer than 20 steps | "Collecting: 12 of 20 load steps" instead of a value |
| `wrong_direction`, `too_coarse` or `sensor_unavailable` | No value. The status in words, with what to check |
| `inconsistent` | The value, with "Small and large loads disagree, so do not rely on this" |
| `grid_disconnected` (supply only) | The last value, with "Paused while the grid is off" |
| Not estimated, for an appliance or sub-board | "Not estimated, because …", with the reason the overview gives |
| Not estimated, for a plug that is turned off, or a circuit | Nothing |
| The entity was turned off in Home Assistant | "Turned off in Home Assistant" |

### How it works

- The integration adds the ids of the resistance and status entities to what it [sends the card](#card-config-exactly-one-of), found through their unique ids. It sends again when one is renamed or turned off.
- The card reads the values from Home Assistant's states, as it does for sensors, so they are always current.
- The number of steps and the time of the last one are added to the status entity's attributes, not recorded. The entities for them are off by default on items.
- These entities do not count as live sensors. They do not decide which view opens first, or whether the notice about missing sensors shows.
- The card's own YAML does not change.

### Done when

1. Selecting the simulator's garage board, kettle plug, immersion heater and grid shows the same values as their entities, in all three views.
2. Each row of the table above is shown when its cause is simulated.
3. Renaming an entity does not break the link.
4. Nothing changes for a card with its own YAML, or for items without an estimate.
5. It is readable in light and dark themes, and by a screen reader.

### Decisions

Owner, 2026-12-28:

1. **All three views,** not only Impedance. It depends on neither Zs nor the present load.
2. **No comparison with cable data yet.** The estimate also includes joints and terminals, the cable's temperature is not known, and the place of an appliance or plug along its circuit is not known. A difference could look like a fault when it is not one. For a sub-board, where the cable is fully described, it could be added later.
3. **Say which impedance is meant.** Wherever the card or overview shows Zs or Ze, it is labelled line-earth (L-E), so it cannot be confused with this line-neutral (L-N) resistance.

## Specification: baseline and drift

Status: **confirmed by the owner and built, 2027-01-01.** Checked in tests and in a separate Home Assistant with made-up load steps, not yet on real meters. Item 7 under [Done when](#done-when) is still open. It comes before general circuits (owner, 2026-12-31). Last part of step 6 in the [strategy](strategy.md#order-of-work).

**Goal:** notice when the line-neutral resistance of a stretch of wiring rises and stays higher, because that can mean a deteriorating connection. It works for every estimate there is: the supply, boards, appliances and chosen plugs.

**In two parts:**

- **Part A, baseline and change:** the learning period, confirming a baseline, and showing the change.
- **Part B, the warning:** an entity for automations that turns on when a rise lasts. Its limits are provisional until there are at least 4 weeks of real readings.

**Not in either part:** general circuits, calibration of voltage probes, a view of its own, sending notifications, and measuring cable temperature.

### Baseline

The baseline is what later results are compared with. It says what was normal at the time, **not that the wiring was sound.** A connection that was already poor is part of it. The page says so where the baseline is confirmed.

1. **Learning.** The learning period starts at the oldest load step kept since the estimate last started again. Steps collected before this feature existed count. It is 28 days by default (owner: 4 weeks), and can be set from 1 to 90 days on the integration's page, such as 2 for testing (owner).
2. **Ready.** A baseline is offered when all of these are true:
   - the learning period has passed
   - there are at least 50 steps from the period
   - the status is `ok`
   - the first and second half of the steps differ by no more than 6% plus three standard errors
3. **Confirming.** An administrator confirms it on the page (owner), which shows the value, its ±, and the dates and number of steps it comes from. Nothing is confirmed automatically.
4. **After that it does not move.** A baseline that followed the readings would also follow a slow deterioration, and hide it.

What is stored: the median and standard error of the steps in the period, the number of steps, the first and last date, the learning period used, and the timing settings used. It is stored with the steps of that estimate. Exports of the installation leave it out, and Home Assistant's backups include it.

**When it is cleared or replaced**

| Change | Baseline |
| --- | --- |
| Anything that [clears the steps](#changes-that-clear-the-steps), or **Start again** | Cleared with the steps |
| **Set a new baseline,** such as after a repair or in another season | Learning starts again from that moment. The earlier steps are kept, but not used for the new baseline. The old one stays in use until the new one is confirmed |
| `update_interval` or `min_step` | Kept, but the page says that it was made with other settings, because both can shift the result |
| Learning period | Kept. It applies to the next baseline |
| Names, cable sizes and lengths, breakers and tests | Kept |

### Change

- **Recent result:** the estimate as shown today, the median of the latest 50 steps.
- **Change** = (recent - baseline) ÷ baseline, in %.
- **Margin** = three times the combined standard error of both, √(e₁² + e₂²). A change within the margin is shown as "no clear change".
- There is no change without a baseline and a recent result. It is then unknown, never 0%.
- **Old readings:** if fewer than 20 of the latest 50 steps are newer than 28 days, the change is unknown. An appliance that is rarely used must not look checked.

### Warning

It turns on when the recent result is higher than the baseline by **more than 12% plus the margin,** and stays so for a tenth of the learning period (just under 3 days for 28, about 5 hours for 2), with at least 20 new steps in that time. It turns off after the result has been back below 12% for as long. The learning period is the one the baseline was set with. Both times continue over a restart, and while the change is not known.

**Why 12%:** copper gains 0.4% per °C, the [figure the IET gives](reference.md) for BS 7671, so 12% is a cable 30 °C warmer than during the learning period. The cable's temperature is not known. The allowance is a choice of ours, not a published limit, and the page and docs say so.

**What a simulation gave,** with the code as built, checked after every step (2027-01-01). 80 runs per case, 8 steps a day, a 28-day learning period. The cable varies by ±10 °C over the year, with 3 °C of daily scatter and up to 10 °C of its own warming. Voltage noise is 0.5 V at the supply and 0.2 V on a circuit, with readings perfectly paired. Rises start on day 60.

| Case | Voltage resolution | False warnings in a year: no allowance | 6% | 12% | Rise found within 30 days, at 12% |
| --- | --- | --- | --- | --- | --- |
| Supply 0.10 Ω, 10–40 A steps | 0.1 V | 18% | 0% | 0% | 0.02 Ω: 41%. 0.05 Ω: 100%, after about 7 days |
| Supply 0.10 Ω, 4–15 A steps | 1 V | 10% | 1% | 0% | 0.02 Ω: 1%. 0.05 Ω: 80%, after about 12 days |
| Circuit 0.37 Ω, 2–13 A steps | 0.1 V | 60% | 4% | 0% | 0.05 Ω: 32%. 0.10 Ω: 100%, after about 7 days |
| Circuit 0.37 Ω, 2–13 A steps | 1 V | 28% | 0% | 0% | 0.05 Ω: 5%. 0.10 Ω: 85%, after about 8 days |

- "0%" means none in 80 runs, not that it cannot happen. Real meters will do worse, mainly because readings are not perfectly paired.
- It finds most clear rises within one to two weeks. **It misses small ones,** such as 0.05 Ω on a 0.37 Ω circuit, which is about 14%.
- It is **not a safety device.** It cannot see a fault that develops within hours, a loose earth, or anything while no load switches. Say so wherever the warning is described.

**Wording.** The software cannot tell why a resistance rose, so it lists what could explain it and recommends nothing:

> The line-neutral resistance from Consumer unit to Garage has been higher than its baseline for 3 days: 0.41 Ω, 24% above 0.33 Ω. Possible reasons include a connection that has changed, a warmer cable, or a change in the sensors or in how loads are used. This is an estimate and says nothing about the earth.

Advice on what to do next is added only with an official source, which has not been looked for yet.

A clear fall is shown as a change, but gives no warning. It may mean that the baseline no longer applies.

### Entities

Each estimate gets two more, on the same device:

| Entity | Shows |
| --- | --- |
| `sensor.<name>_resistance_change` | Change from the baseline in %, with 1 decimal. Unknown without one. Attributes: baseline, margin, and when it was set |
| `binary_sensor.<name>_resistance_high` | Device class `problem`. **Unknown,** not off, when there is no baseline or no recent result, so that "off" always means it was checked. Attribute: since when |

- The integration sends no notifications. Automations use the binary sensor (as planned in the [strategy](strategy.md#resistance-monitoring-and-alerts)).
- The trend is the history of the resistance sensor, which already has long-term statistics.

### On the page and the cards

- **Page, under Resistance estimates:** each estimate shows "Learning: day 5 of 28, 34 of 50 steps", "Ready to set" with a button, or its baseline and change with **Set a new baseline**. The learning period is set beside **Load steps needed for a result**.
- **Cards:** the details panel adds the baseline and the change, such as "+4.0%, no clear change" or "+24.0%, higher than the baseline", or "+24.0%, higher for 3 days" with a warning. An estimate with a warning is marked in the views as well as in its details, using **!** and the amber already used for "close to the limit", with its own text. Red stays for a limit that is exceeded, and this is not one.
- **A short learning period is pointed out** in both places: "From 2 days, for testing. 28 are normal." The setting stays after an update.
- As elsewhere, everything is labelled line-neutral (L-N) and an estimate.

### Code

- `drift.py`: the baseline, change and warning. No Home Assistant imports, so it can be tested alone. Running it on exported history with `dev/trial.py` is not built.
- `collector.py` keeps the baseline with the steps and calls it. Files from 0.0.1 are read without converting them, and keep the same version, so that going back to 0.0.1 only loses the baseline.
- 1000 steps are kept for each estimate. At more than about 35 a day, the first ones would be gone before 28 days have passed. While a baseline is being learned, steps are then dropped from the day that has the most, so that every day stays represented. The 50 behind the estimate are never dropped.
- Commands: `circuit_impedance/baseline` with `confirm` or `renew` for one item, and `learning_days` in `circuit_impedance/settings`. For administrators only.
- The defaults are constants, the same in every build. A test checks that the learning period is 28 days, so a period for testing cannot end up in a release.

### Done when

**Part A**

1. In tests, steps from a made-up house give a baseline after 28 days and not before, and not with too few steps, a poor status, or halves that disagree.
2. The baseline survives a restart, an update from 0.0.1 and a change of the learning period, and is cleared with the steps.
3. The change is unknown, never 0%, without a baseline or recent steps.
4. A separate Home Assistant gives a baseline with a short learning period. Checked with made-up load steps in the format of 0.0.1, because the shortest period is a day.

**Part B**

5. In tests, a year of seasons with no fault gives no warning, and a rise of 0.10 Ω on a 0.37 Ω circuit gives one within two weeks.
6. The warning is unknown in the cases above, and does not flicker around the limit.
7. On the owner's system, at least 4 weeks of readings give no false warning. The limits are then reviewed against the real spread between days.

### Decided by the owner, 2027-01-01

1. **12% to start with.** 6% finds smaller rises, but had false warnings in up to 4% of the simulated years.
2. **The supply gives a warning too.** The rise may be on the network operator's side, and the text then says "up to the voltage sensor".
3. **Part A is published for testing before part B is built,** so that real baselines start early.

## Specification: calibrating voltage sensors

Status: **confirmed by the owner and built, 2027-01-01.** Checked in tests and in a separate Home Assistant with made-up readings, not yet on real sensors. Items 5 and 6 under [Done when](#done-when-4) are open. It builds on the rules already decided under [Suggesting a calibration](#what-was-worked-out).

**Goal:** suggest how far each voltage sensor is off against one that is trusted, and show how noisy each one is.

- **The Voltage view gets better,** because an offset now looks like a drop or rise that is not there.
- **Resistance estimates do not use the offset.** They use only how much each sensor changes, never one reading against another. Accepting a correction clears no load steps and moves no baseline.
- **The noise does matter to them,** mainly to the "≥" results.

**Not in this part:** circuits that are never idle, which need their resistance first, correcting by a percentage, and anything about power or current sensors.

### The trusted sensor

- An administrator marks it with a new tick box under its sensors: **I trust this voltage sensor**, for example after a competent person has checked it with a calibrated tester. None is marked by default, not even at the consumer unit.
- Its own `voltage_offset`, if it has one, counts as part of its reading.
- Without one, sensors are compared on the way to the first one in the installation. The page shows how far they differ, and suggests nothing.
- If several are marked, they are compared only with each other. If they disagree by more than the limit below, the page says so and suggests nothing until one is unmarked or corrected.
- It is saved as `voltage_trusted: yes` with the item's sensors. It belongs to one sensor, so choosing another one removes it, as for `voltage_offset`. This is a new field, so the [format](schema.md#format-versions) is 2, and versions before this feature cannot read such an export.

### When readings are compared

Work goes outwards from the trusted sensor, one stretch of wiring at a time. Each sensor is compared with the nearest one that is already trusted, corrected or found to agree. So a sensor in a sub-board waits for the main board's.

An **idle period** is 5 minutes in which all of these are true:

- **Almost no current:** every cable between the two sensors carries at most 0.2 A (about 46 W). Each has to have a meter that shows its whole current: the circuit's own, or the sub-board's. A smart plug's meter does not show other loads on its circuit, so it is not enough. Without such a meter there is no suggestion, and the page says which meter is missing.
- **Both sensors report** and are available for the whole period.
- **There is voltage,** and no load switched within the update interval before it.

One idle period is used per hour at most, so that one quiet night does not decide everything. Its result is the average of one sensor less the average of the other, from the readings without `voltage_offset`.

**No current in a cable means no voltage drop in it,** so what is left comes from the sensors. A poor connection cannot be hidden this way, as long as the meters show every load. A load that no meter sees could be, so the page says to switch off what it can while collecting.

### Settings

On the page, under **Voltage sensors** (owner, 2027-01-01). They are not part of the installation, so exports leave them out.

| Setting | Default | Range |
| --- | --- | --- |
| No load | 0.2 A | 0.05 to 2 A |
| Idle periods needed | 24 | 5 to 100 |
| Smallest correction | 0.3 V | 0.1 to 2 V |
| Largest correction | 5 V | 2 to 20 V |

- **The days follow the idle periods:** one for every 8, rounded up. So 24 need 3 days, and 5 need one.
- Allowing more current than the default, or fewer periods, is pointed out on the page. At 2 A, a real drop of 0.7 V over 0.37 Ω would be taken for a sensor error.
- Periods already collected are kept. Those with more current than is now allowed do not count.
- Below, the defaults are given.

### The suggestion

It is shown when there are at least **24 idle periods, on at least 3 days,** and the earlier and later half differ by no more than the smallest correction, 0.3 V. The correction is the median, rounded to 0.1 V.

| Difference from what is set now | What the page shows |
| --- | --- |
| Less than 0.3 V | "Agrees with Consumer unit", and no suggestion |
| 0.3 to 5 V | "Reads 1.8 V low against Consumer unit, from 31 idle periods over 4 days", with the button **Set correction to +1.8 V** |
| The whole correction would be more than 5 V | The difference, with "Too far apart to correct. Check the sensors and where they are connected". No button |
| The halves disagree | "Not steady", and no button |

- **Nothing is corrected until an administrator presses the button.** It sets `voltage_offset` on that item, which can also be typed in or removed on its form from then on. The cards already show a correction that is in use.
- The suggestion is the whole correction, and not something to add to the one that is set.
- Comparing goes on afterwards. The page suggests a new correction only when the last 24 idle periods differ from the one in use by 0.3 V or more.
- Collecting does not wait for a trusted sensor. It starts again for a sensor when that sensor, the one it is compared with, or the meters between them change. Accepting a correction does not restart it.

### Noise

Most of the error of a load step is the noise of the two voltage sensors. It can be measured without a trusted sensor and without an idle circuit: at times when the current does not change, the estimator's own calculation is done as if a load had switched. Any voltage change it then finds is noise.

- It is measured for each resistance estimate that has two voltage sensors, at most once an hour. 50 measurements are needed, and the latest 200 count.
- The page shows it beside the estimate, such as "Voltage noise 0.3 V, from 120 measurements".
- **For "≥" results it replaces the assumed noise,** but never goes below it, because steps that seem too exact make the result too high. Other estimates do not use it.
- **Above 0.6 V,** the page says that the "≥" result may be too high or take many more steps, and that a sensor that reports more often, or in finer steps, would help.

### Trial on made-up data

2027-01-01, 60 runs per case for the correction. The far sensor reads 1.8 V low. The mains wanders, and up to 0.2 A flows through 0.37 Ω. Each sensor reports every 5 s.

| Voltage resolution | Noise of one reading | Largest error, 24 idle periods | With an extra 1 Ω poor joint |
| --- | --- | --- | --- |
| 0.1 V | 0.15 V | 0.06 V | 0.18 V |
| 0.1 V | 0.6 V | 0.09 V | 0.23 V |
| 1 V | 0.15 V | 0.07 V | 0.19 V |
| 1 V | 0.6 V | 0.11 V | 0.25 V |

- So 0.3 V is the smallest difference worth correcting, even with readings in whole volts.
- 12 idle periods were nearly as good. 24 over 3 days allows for real sensors drifting with temperature, which the trial leaves out.

Noise, measured from 100 moments without a load change in 40 runs, with readings in 0.1 V. The "≥" results assume at least 0.22 V:

| Noise of one reading | A reading every 5 s | Every 30 s |
| --- | --- | --- |
| 0.15 V | 0.14–0.17 V | 0.28–0.34 V |
| 0.3 V | 0.26–0.31 V | 0.55–0.67 V |
| 0.6 V | 0.51–0.61 V | 1.09–1.33 V |

**How often a sensor reports matters as much as its noise.** One that reports every 30 s has more error than is assumed even when it is quiet, so "≥" results from it came out too high before the noise was measured.

**What measuring the noise does to the "≥" results,** for the [same made-up radial](#trial-on-made-up-data), 200 steps and 100 runs, with all loads at or beyond the probe, which is the worst case. The share of runs more than 10% too high:

| Noise against what was assumed | Before, 0.1 V | Now, 0.1 V | Before, 1 V | Now, 1 V |
| --- | --- | --- | --- | --- |
| As assumed | 0% | 0% | 0% | 0% |
| Twice | 2% | 0% | 4% | 5% |
| Four times | 54% | 13% | 20% | 16% |

- With 60% or fewer of the loads beyond the probe, it is now at most 4% in all cases.
- **Four times the noise still misses the 10% aimed for.** What is left is the scatter of few usable steps. Withholding results until they are more precise was tried: it removed most results before it removed the high ones. So the page points out noise above 0.6 V instead.

### Code

- `calibration.py`: idle periods, the suggestion and its words. No Home Assistant imports.
- `estimator.py`: the measurement without a load change, and the measured noise in place of `NOISE_VOLTS`.
- `voltages.py`: feeds the idle periods, and stores them in a file of their own.
- `collector.py`: the noise goes with the load steps, in a field that earlier versions ignore.
- `installation.py`, `forms.py` and `src/edit.ts`: `voltage_trusted`, and `voltage_offset` on the form.
- The page gets a part of its own, **Voltage sensors**, for administrators only. A new command accepts a suggestion, and refuses if it changed meanwhile.

### Done when

1. In tests, a made-up house with a sensor 1.8 V low gets a suggestion within 0.3 V after 3 days and not before, also with readings in whole volts.
2. There is none while a load is on, without a meter for every cable on the way, without a trusted sensor, or with two that disagree.
3. Accepting it changes the Voltage view and the export, and no load step, baseline or resistance.
4. A sensor that starts to drift gets a new suggestion, and no resistance warning.
5. The "≥" results with four times the assumed noise are more than 10% too high in fewer than 10% of runs. **Not fully met:** up to 16% in the worst case, from up to 54%. See the [trial](#trial-on-made-up-data-1).
6. On the owner's system, the corrected sensors agree within 0.3 V while idle, a week later.

### Decided by the owner

2027-01-01:

1. **The trusted sensor is marked with a tick box** and saved with the installation, so the format is 2. An import then brings it along with the corrections that depend on it.
2. **The limits are accepted as defaults,** and the no-load threshold, the number of idle periods and the range of corrections are [settings](#settings). The defaults are our own choices from the trial, not published figures.
3. **The measured noise is used in the "≥" results** without asking. They can come out lower, or need more steps.

## Specification: loss of power and unusual voltage

Status: **confirmed by the owner and built for 0.0.6, 2027-01-01.** Checked in tests and with the simulator, not yet on real sensors. Item 4 under [Done when](#done-when-5) is open.

**Goal:** two kinds of on/off entity, kept up to date by the integration:

1. **Circuit without power:** everything measured on a circuit has gone at once, so its breaker may have tripped.
2. **Voltage out of range:** a voltage sensor reads outside set limits around the nominal voltage.

**What is shown** (owner, 2027-01-01):

- **No power:** while it is on, both cards show a notice with the circuit, what was noticed and for how long, and the possible reasons. The circuit is marked with an amber **!**, or "no power" on the Board card, and its details panel repeats what was noticed. The reasons are always the same list, because the readings cannot tell them apart: a breaker, RCD or fuse operated, somebody switched it off, its devices are off or offline, or a connection is loose or broken. The notice says not to take the circuit to be dead.
- **Voltage out of range:** only the entity. Nothing is shown on the cards.
- **No notification is sent** for either. Use the entities in an automation for that.

### Circuit without power

One for each circuit that has a sensor beyond its breaker: a voltage sensor on an appliance, plug or spur, or a smart plug with any sensor. Boards fed from another board have one too, where their own voltage also counts. There has to be a voltage sensor before the breaker: the nearest board's, or else the grid's. Without either there is no entity.

**A smart plug without power does not report 0 V. It becomes unavailable,** as it also does when Wi-Fi fails or someone unplugs it. So the integration looks at everything on the circuit together, and at what is before the breaker:

| What is seen | State |
| --- | --- |
| A sensor on the circuit reads a normal voltage, or any power | Off |
| A voltage on the circuit is below 50 V, none there is normal, and the board has voltage | On |
| At least two devices on the circuit became unavailable within 2 minutes of each other, none is left, and the board has voltage | On |
| The only device on the circuit is unavailable | Unknown: it may be unplugged or offline |
| Devices on other circuits became unavailable at the same time | Unknown: more likely the network, or an RCD that feeds several circuits |
| The board has no voltage, or its sensor is unavailable | Unknown: a power cut, or nothing to compare with |
| Just after Home Assistant starts, until a sensor on the circuit has been seen working | Unknown |

- It has to last for 1 minute before the entity turns on. It turns off as soon as there is power again.
- **The circuit's own meter** is normally at the board, before or at the breaker, so its voltage says nothing about the circuit. A current of zero does not show a trip either, because the circuit may be idle. But any current through it shows that the breaker is on, so the state is then off.
- "Any power" is more than 10 W or 0.05 A, because meters can show a little while nothing flows. A smart plug that reports at all counts as having power, unless it says that its voltage is below 50 V.
- Devices are told apart by their device in Home Assistant, and each item counts once at most, so the power and voltage of one plug are one device.
- **It cannot tell why.** A breaker, RCD or fuse may have operated, or someone switched the circuit off. So it is named "No power", not "Breaker tripped", and its attributes say what it rests on.
- It is not a safety device. Off or unknown does not show that a circuit is safe to work on, and neither does on.

**What it gets wrong:**

- **It depends on how soon Home Assistant notices** that a device is gone. Until then, the last reading still counts as power. For some Zigbee and Wi-Fi devices that takes many minutes, and if two are noticed more than 2 minutes apart, the state is unknown.
- **If all the devices are on one circuit,** a network failure looks like a loss of power, because nothing elsewhere goes with it. If devices elsewhere go a little later, it can be on for up to a minute first.
- **Some plugs report 0 V while switched off.** If nothing else on the circuit has power, that counts as no power.

### Voltage out of range

One for each item with a voltage sensor, including the grid and the consumer unit.

- **On** when the voltage is more than 10% above or 6% below nominal, so above 253 V or below 216.2 V for 230 V. Nominal is the `voltage` of the installation. These are the limits for the supply in Great Britain (owner, 2027-01-01, instead of the 20% first planned), from [regulation 27 of the ESQCR 2002](https://www.legislation.gov.uk/uksi/2002/2665/regulation/27). Its page was offline, so the percentages come from extracts and are still to be checked against its text.
- **Each limit is a setting** on the page, from 1 to 30%.
- It uses the voltage as shown, with its `voltage_offset`. With several sensors on an item, any one of them is enough.
- It has to last for 10 seconds and two readings, so that one wrong reading does not count. A single one counts if the sensor says nothing else for twice its update interval (60 seconds by default), because some only report changes. It turns off when the voltage has been back in range for as long.
- **Unknown** while the sensor is unavailable. 0 V is out of range, so a circuit that is switched off can turn this on as well as the one above.
- Attributes give the reading, the limits and since when.

**What the limits mean:**

- They apply at the supply terminals. Along a loaded circuit the voltage is lower, so a sensor at its far end can go below 216.2 V while the supply is within limits. Then allow more below nominal.
- A supply can be close to 253 V for long periods, and a sensor can be a few volts wrong. So this entity turns on more often than with 20%, and does not show a fault by itself.
- A lost neutral or a badly loose one can push the voltage well outside the limits, in either direction.
- The network operators have proposed a lower limit of 207 V. No decision was found by 2027-01-01. If it changes, change `supply_voltage` in `reference.json`.

### Entities

- Both are binary sensors with the device class `problem`, on the device of the item. Items without a resistance estimate get a device for this.
- Off means that it was checked. Anything that cannot be checked is unknown.
- They need no sensor that is not already entered, and no change to the installation format.
- They are not stored. After a restart they start as unknown.
- Changing a limit, a name or a correction does not start them again. Changing a sensor does.

### Code

- `watch.py`: both rules, without Home Assistant imports, and with tests on made-up sequences.
- `watching.py`: feeds them from the sensors and tells the entities.
- `binary_sensor.py`: the entities. `saving.py`, `editor.py` and the page: the limits.
- `src/power.ts`: the text and reasons of the notice. `websocket.py` tells the card which entity belongs to each circuit.

### Done when

1. In tests, each row of the table gives its state, and so do a power cut, a network failure and a single unplugged plug.
2. In tests, a voltage outside the limits turns its entity on after 10 seconds, and one wrong reading does not.
3. In the simulator, switching off a circuit turns on only that circuit's entity.
4. On the owner's system, switching off one breaker does the same, and a week of normal use turns on neither kind.

### Decided by the owner, 2027-01-01

1. **Two devices are needed** if they only become unavailable. With a single one the state is unknown, because a trip cannot be told from no information. A circuit without any sensor beyond its breaker has no such entity, for the same reason.
2. **The name is "No power",** not "Breaker tripped", because the readings cannot show which it was.
3. **The times are accepted:** 1 minute and 10 seconds. They are our own choices.
4. **No power shows a notice** with the possible reasons. Before, neither entity was to be shown.
5. **The voltage limits follow the regulations** by default, and can be changed by hand.

## What the integration changes

These are reflected in the [strategy](strategy.md) and `CLAUDE.md`:

- **Setting up circuits:** circuit editing is in the integration. A card editor would only choose the installation and view, so the undocumented `ha-form` dependency may not be needed. YAML-only users have no visual circuit editor.
- **Design decisions, "must have a visual editor":** met by the diagram.
- **Design decisions, "estimating from live sensors is out of scope":** still true for the card, in scope for the project.
- **Drift monitoring:** the source of the values is settled (the integration). Thresholds and minimum load stay open.
- **Inferred cable data, "never infer from live sensors":** changed (owner, 2027-01-01). See [From the live resistance](schema.md#from-the-live-resistance).
- **Publishing:** the HACS type becomes Integration instead of Dashboard. Nothing has been released, so this is the cheapest time to change.

Consequences to handle:

- HACS allows one integration per repo, under `custom_components/<name>/`.
- Installing needs a Home Assistant restart.
- ~~The integration can register the card automatically only for storage-mode dashboards.~~ Built with Home Assistant's `add_extra_js_url`, which loads the card on every page, so it works for YAML dashboards too.
- ~~Browsers and the mobile apps can keep an old card after an update.~~ The card is sent with `Cache-Control: no-cache`, so browsers ask each time whether it changed.
- ~~`dist/` is not committed, so the release must package the built card inside the integration.~~ Built as a zip release, which HACS unpacks into the integration's folder.
- The card is loaded once the integration has been added in Home Assistant, and then needs a page reload.
- CI needs the `integration` category, `hassfest` and Python tests.

## Suggested order

This is the detail for the sensor work. The [strategy](strategy.md) has the order for the whole project.

1. ~~Owner approves or rejects the integration.~~ Approved 2026-12-26.
2. Finish the static Impedance view. This does not depend on the integration, so it can go ahead in parallel with steps 3 and 4.
3. ~~Write the estimator and its tests, with no Home Assistant code.~~ Built.
4. **Started:** done for one incomer, circuits still to do. Run the estimator on exported history from real meters. This shows within days whether they are good enough, and the results should refine the specification before the integration is built. Home Assistant keeps full-detail history for 10 days by default; long-term statistics are hourly and no use for finding steps. **Exports are real house data. Never store them in the repo.**
5. Integration with the incomer only: one resistance sensor. See the [specification](#step-4-specification-incomer-only). It needs one meter, so it tests the idea cheaply. Run it for a few weeks and look at the spread before choosing thresholds.
6. Per-segment resistance for circuits: [stage 1 is built](#specification-circuit-resistance).
7. ~~Card reads from the integration.~~ Built, as are the Load and Voltage views.
8. Baseline, drift and alerts.
9. ~~Board card.~~ Built.

## Questions for the owner

1. Which meters give voltage **and** current, how often do they update, and to what resolution? Check the entities themselves: a figure shown in a vendor's app may not reach Home Assistant.

## Sources

- [Config subentries](https://developers.home-assistant.io/blog/2025/02/16/config-subentries)
- [HACS integration requirements](https://hacs.xyz/docs/publish/integration/)
- [Community guide: embedding a card in an integration](https://community.home-assistant.io/t/developer-guide-embedded-lovelace-card-in-a-home-assistant-integration/974909)
- [Home Assistant core](https://github.com/home-assistant/core), development branch, read 2026-12-26
