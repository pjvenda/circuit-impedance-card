# Circuit Impedance Card

A Home Assistant dashboard card that maps earth fault loop impedance (Zs) across a tree of electrical circuits.

> Values are estimates from the data you enter. They are not a substitute for inspection and testing by a competent person.

## Installation

The cards come inside the [Circuit Impedance integration](#circuit-impedance-integration-early-version), which needs Home Assistant 2026.10 or later.

There are only pre-releases so far, such as `0.0.1`. They are incomplete and for testing, not for general use.

1. Add this repository to HACS as a custom repository with the type **Integration** and open **Circuit Impedance**. While there are only pre-releases, HACS offers a commit such as `e788804` by default. Do not install that, because it has no built card. Choose the option for another version in the **⋮** menu at the top right, then the newest number, such as `v0.0.1`. Restart Home Assistant afterwards.
2. Go to **Settings > Devices & services > Add integration** and choose **Circuit Impedance**. Only a name is needed.
3. Reload the browser page. Both cards are now in the list when you add a card to a dashboard.

To install without HACS, download `circuit_impedance.zip` from the release, or make it with `npm run package`. Unpack it into `custom_components/circuit_impedance` in your Home Assistant configuration, then continue from the restart.

Before updating, export your installation with its sensors, and make a Home Assistant backup. An older version may be unable to read an installation that a newer one has saved.

If you added `circuit-impedance-card.js` under **Settings > Dashboards > Resources** before, remove it there. Otherwise an old copy could be used instead.

**Without the integration,** the cards still work with circuits listed in their options. Copy `circuit-impedance-card.js` to `config/www/` and add `/local/circuit-impedance-card.js` as a JavaScript module under **Settings > Dashboards > Resources**.

## Example

```yaml
type: custom:circuit-impedance-card
title: House circuits
supply: { voltage: 230, ze: 0.35 }
nodes:
  - id: cu
    name: Consumer unit
  - id: sockets
    name: Sockets
    parent: cu
    protection: { type: B, rating: 32 }
    cable: { live: 2.5, cpc: 1.5, length: 60, ring: true }
  - id: kitchen
    name: Kitchen radial
    parent: cu
    protection: { type: B, rating: 20 }
    cable: { live: 2.5, cpc: 1.5, length: 25 }
    measured: { zs: 0.86 }
```

## Circuits from the integration

If you described your home in the [Circuit Impedance integration](#circuit-impedance-integration-early-version), the card can show it without listing anything:

```yaml
type: custom:circuit-impedance-card
title: House circuits
```

The card follows changes made there. To change the circuits, edit the card on its dashboard: see [Your installation](#your-installation). Its only other options are `default_view`, `stale_after` and `entry`, which is needed only if there is more than one installation. The card then lists the values to choose from. Do not combine it with `nodes`.

## Reading the card

- The Impedance (Zs) view shows Zs, the loop impedance through the line and earth conductors (L-E). At the supply it is Ze.
- Each circle shows Zs in Ω. The arc and percentage show how much of the limit is used.
- **M** marks a measured value, which is compared with 80% of the maximum. Values without it are estimates.
- **!** means close to the limit and **✕** means over it.
- Each link shows the R1+R2 it adds at operating temperature. Links get thicker as the resistance they add rises, compared with the largest in the tree. A double line is a ring final, whose cable goes out and back as two legs.
- **≈** marks a value that rests on a guess made by the integration, and **≥** one that leaves out a cable that is not known. Neither is compared with a limit, except that a Zs already over the limit without the missing cable is still shown as over it. **?**, in this view only, marks the item where a guess was made. Point at it to see what the guess was based on, or select the circle for the details and sources. In the other views, the details name the items whose guessed cable a voltage drop or cable loss rests on.
- "no cable data" means neither `cable` nor `r1_r2` is set for that link, so what it adds or loses is unknown and its Zs is not shown. If a link really adds nothing, set `r1_r2: 0`. For the link from the supply, set `cable` on the consumer unit, but only if your `ze` does not already include that cable.
- Select a circle, or the link feeding it, for details. The links back to the supply are highlighted and labelled with their breaker and cable, by line conductor size. The details give every conductor size, and a table shows what each step adds.

### Resistance on the card

With the [integration](#circuit-impedance-integration-early-version), select the grid, an appliance, a smart plug or a sub-board in any view to see the estimated line and neutral (L-N) resistance of its wiring. It is not Zs, which uses the earth conductor (L-E). The estimate cannot check the earth.

- It names both ends of the wiring measured, and shows the status, the load steps used and when the last one was. Select the value for its history.
- **±** covers scatter only, not the accuracy of the sensors or temperature.
- There is no value until there are 20 load steps, unless you [chose fewer](#your-installation) for a trial, or while the status says it cannot be relied on. If an appliance or board has no estimate, the reason is shown.

### Load view

The card opens on this view when it has live sensors. Use the buttons at the top to switch. Without sensors, this view and the Voltage view say so and stay empty.

- Circles show the power each circuit uses, or what a source supplies.
- Links show the current in the cable above the line, and the power the cable loses as heat below it. The colour and the arc show that current as a share of the breaker rating.
- Dots move the way power flows. They go faster, and links get thicker, as current rises.
- **≈** marks a total added up from other circuits. **≥** means some of those have no reading, so the real figure is higher.
- "–" means there is no reading. It is never shown as zero.
- "Updating" means the readings do not agree, usually because they were taken at different moments.
- Select a circuit to highlight the way back to every source supplying at that moment.

### Voltage view

- Circles show the voltage at each point. **M** marks a sensor and **≈** an estimate from the current and the cable.
- The percentage is the change in voltage from the consumer unit, or from the supply if the consumer unit has a `cable`, and the arc shows how much of the drop limit is used. The limit is 3% for lighting and 5% for other circuits.
- Links show the volts lost or gained along them, and get thicker as that rises. "+" is a rise, as happens towards solar panels or a battery that is supplying. A rise does not count against the limit.
- Select a circuit to compare the measured and estimated voltage and see the change at each step.
- A drop worked out from a guessed cable has no status or arc.
- Without a `voltage` sensor at the consumer unit, the nominal voltage is assumed at the supply and a notice says so. The drops are still worked out.

## Board card

A second card in the same file draws your boards as a schematic, from the supplies on the left to the circuits on the right. Each board is a bar, with a wire for each circuit through its breaker, and its Zs (line-earth), current, voltage drop and voltage side by side. It takes the same options as the tree, or none if the circuits come from the integration.

```yaml
type: custom:circuit-impedance-board-card
title: Consumer unit
```

- Circuits are in the order you entered them. A double wire is a ring final.
- Boards follow each other in the order they are fed, such as gateway, consumer unit and garage. The circuits of a sub-board come straight after the breaker that feeds it. A gateway is drawn as a board too, with the grid, solar and battery on its left.
- Breakers and fuses are shown where you entered them. For the one between the grid and the first item, enter it with that item in YAML, or with the grid in the integration.
- Spurs, plugs and appliances further along a circuit are not drawn, because this card shows the boards. If one is close to or over a limit, its name appears under the circuit and colours the wire. The tree shows them all.
- Select a bar, or anything that feeds it, for its details. With live sensors, a wire is thicker the more current it carries, and dots move the way it flows. Its colour is the most serious of the values on that circuit.
- Colours, **M**, **≈**, **≥**, **?**, **!** and **✕** mean the same as on the tree.
- Drop is the change in voltage from the consumer unit, or from the supply if the consumer unit has a `cable`.
- Select a value for its details, which open below the board. Power is in the details of the current.
- Without live sensors only Zs is shown. On a narrow screen the supplies move above the board and the values under the circuit's name.
- `default_view` has no effect on this card.

## Options

These are for listing circuits in the card itself.

| Option | Default | Description |
| --- | --- | --- |
| `title` | none | Card heading |
| `supply.ze` | required | External earth fault loop impedance, Ω |
| `supply.voltage` | `230` | Nominal voltage to earth |
| `temperature_factor` | `1.2` | Conductor resistance multiplier from 20 °C to operating temperature |
| `nodes` | required | List of nodes |
| `supply.name` | `Supply` | Label for the grid connection |
| `supply.power`, `supply.current` | none | Grid sensors. Positive is import |
| `supply.invert` | `false` | Set to `true` if your grid sensor is positive when exporting |
| `sources` | none | Solar, batteries and other sources |
| `grid_status` | none | Entity that is `off` when the grid is disconnected. Without it, the card never assumes a power cut |
| `default_view` | see above | `load`, `voltage` or `impedance` |
| `stale_after` | none | Seconds after which a reading is faded as old. Many meters report only when a value changes, so a steady load can look old |

### Nodes

| Option | Description |
| --- | --- |
| `id` | Required, unique |
| `name` | Label. Defaults to `id` |
| `parent` | `id` of the upstream node. Omit to connect directly to the supply |
| `cable` | `live` and `cpc` in mm², `length` in metres. Set `ring: true` for a ring final and give the full loop length. `neutral` in mm² is optional and defaults to `live` |
| `r1_r2` | R1+R2 of this link in Ω at 20 °C, used instead of `cable`. For a ring, use the value at the sockets |
| `protection` | `type` (B, C or D) and `rating` in amps, or `max_zs` in Ω for anything else. With only a `rating`, the Load view works but there is no Zs limit. Applies to this link and is inherited by child nodes |
| `measured` | Test result: `zs` in Ω, and optionally its `date` |
| `lighting` | Set to `true` for a lighting circuit, which has a lower voltage drop limit. Inherited by child nodes |
| `board` | Whether the Board card draws this node as a board. Without it, a node is a board if something connected to it has `protection`, so set `false` for a circuit with a fused spur |
| `power`, `current` | Sensor for this circuit, or a list to add up. If both are set, power gives the direction |
| `voltage` | Voltage sensor at this point, or a list to use the lowest |
| `voltage_offset` | Volts to add to the `voltage` reading, to correct a sensor that reads low (positive) or high (negative). See below |
| `invert` | Reverses the sign of `power` and `current` |

A meter covering several circuits goes on a node with those circuits below it.

#### Correcting voltage sensors

Two voltage sensors rarely agree exactly. With no current in a circuit there is no voltage drop, so any difference that remains comes from the sensors.

Start from one sensor you know is reliable, because comparing sensors does not show which one is wrong. These steps correct a circuit against the consumer unit, so make sure the consumer unit's sensor is right first. If a competent person has checked it with a calibrated tester, set its `voltage_offset` from that.

1. Switch off everything on the circuit but leave its breaker on, so that its current reads zero or close to it.
2. Select the circuit in the Voltage view and read "Measured vs estimated". Watch it for a few minutes and take a typical value, because sensors update at different times.
3. Set `voltage_offset` to the opposite: if it says −1.0 V, use `voltage_offset: 1`. If an offset is already set, add this to it.

This corrects the circuit's sensor to agree with the next one upstream, normally the consumer unit's. Never do this with the circuit loaded, because a poor connection would then be hidden as a sensor error. The details panel always shows a correction that is in use.

### Sources

| Option | Description |
| --- | --- |
| `id`, `name` | As for nodes. Ids must not repeat those of nodes |
| `type` | `solar`, `battery`, `generator` or `other` |
| `connects_to` | `id` of the node it joins. Defaults to the first node on the supply |
| `power`, `current`, `invert` | Positive is supplying, negative is charging |
| `voltage`, `voltage_offset` | As for nodes |
| `cable`, `r1_r2`, `protection` | As for nodes. Protection is not inherited |
| `ze` | Impedance of the source itself in Ω, when running without the grid. If it is missing, Zs from this source is marked ≥ |
| `backup` | What it feeds when the grid is off: `all`, or a list of node ids, each including the nodes below it. Default is nothing |

```yaml
supply: { ze: 0.35, power: sensor.grid_power }
grid_status: binary_sensor.grid_connected
sources:
  - id: battery
    name: Battery
    type: battery
    connects_to: cu
    power: sensor.battery_power
    backup: all
```

A hybrid inverter is one source. Use a list for `power` only if its sensors add up to the power in its AC cable.

## Calculation

- Zs = Ze + the sum of R1+R2 along the path, multiplied by `temperature_factor`.
- Ring finals use (r1+r2)/4.
- Maximum Zs = 0.95 × voltage ÷ (5, 10 or 20 × rating) for types B, C and D.
- A measured value replaces the calculated one on that node and is compared with 80% of the maximum. It does not change the nodes below it.
- Green is up to 80% of the applicable limit, amber is 80–100%, red is over.
- If a node has a `voltage` sensor that stops reporting, its Zs is not shown. If the sensor reads below 50 V, Zs is also hidden for the nodes below it, unless they have a working sensor of their own. The links leading only to that node are dashed and show no resistance, back to the last working voltage sensor or the point where another circuit or source joins. Points along those links have no working sensor either, so their Zs is hidden too.
- With the grid connected, Zs is worked out from the grid's `ze`.
- While `grid_status` is off, Zs is worked out from the source with `backup` that feeds the node: its `ze`, its cable, then the circuit. If several do, the highest Zs is shown. Test results are not used, because they were taken on the grid.
- That Zs has no percentage or status, because the usual limits assume a grid supply. An inverter supplies much less current into a fault, so a low Zs does not show that a breaker would trip.
- Load is grid plus all sources, with export and charging negative. Current is power ÷ measured voltage, or the nominal voltage without a sensor, and ignores power factor.
- Load turns amber above 80% of the breaker rating and red above 100%.
- Power lost in a cable is current² × line and neutral resistance, multiplied by `temperature_factor`. It is not shown for a link with only `r1_r2`.
- Voltage drop is current × line and neutral resistance, multiplied by `temperature_factor`. Cables are often cooler than that, so the real drop is usually a little smaller. It is not estimated for a link with only `r1_r2`, or when part of its current is unknown.
- Where both ends of a link have a voltage based on readings, the link shows the difference between them. Voltage sensors can be offset from each other, so a small drop or rise between two sensors may not be real until they are corrected with `voltage_offset`.
- Voltage is not estimated where a `voltage` sensor has failed or reads below 50 V, or along the links leading only to it.

The resistances, limits and factors come from free published sources, listed in [Reference figures](docs/reference.md). They do not replace BS 7671.

Only copper conductors are supported. Reactance is ignored, which matters mainly for conductors above 35 mm².

## Circuit Impedance integration (early version)

A separate integration in this repo lets you describe your installation on a page of its own, for the card to show. It also estimates the line-neutral resistance of your supply, and of the wiring to appliances and boards that have their own sensors, from how far the voltage moves when loads switch. A rising value over time can mean a deteriorating connection. It has no alerts yet. Select an item on the card to see its estimate: see [Resistance on the card](#resistance-on-the-card).

> The resistance is an estimate. It is not Zs or Ze, says nothing about the earth path, and does not replace inspection and testing.

**It needs** Home Assistant 2026.10 or later and a single-phase supply. The resistance estimate also needs a voltage sensor near the meter, and grid power or current that shows direction.

1. [Install it](#installation).
2. Under **Settings > Devices & services > Circuit Impedance**, press **Configure** (the cogwheel) to open [your installation](#your-installation). Choose **Start with a consumer unit and grid**, or **Import** a description.
3. Select the consumer unit and add the voltage sensor. Select the grid and add the power or current sensor. On the grid, also set **Slowest sensor** to how long the slowest of these takes to show a change. If you are not sure, leave it empty for 30 seconds.

The resistance entities of the supply appear once these sensors are set. Until then, **Resistance estimates** on the same page says what is missing. Each must be a single sensor, because several added together change at different moments.

| Entity | Shows |
| --- | --- |
| Line-neutral resistance | The estimate in Ω, from the latest 50 load steps. Unknown until there are 20, which can take several days |
| Resistance status | Whether to trust it. Attributes give the standard error, and how many load changes were rejected and why |
| Accepted steps | Load steps used since the start |
| Last accepted step | When the latest one happened |

| Status | What to do |
| --- | --- |
| Collecting | Wait for more load steps |
| OK | Nothing |
| Wrong direction | Voltage rises with import. Change **Reverse the sign** on the grid |
| Voltage changes too small | Raise **Smallest load change**, or use a voltage sensor with finer steps |
| Inconsistent | Small and large loads disagree. Check where the voltage is measured |
| Grid disconnected | Nothing. The last result stays, and collecting resumes with the grid |
| Sensor unavailable | Check the chosen sensors. One that is silent for 10 minutes counts as unavailable |

**Describing your installation:** use the diagram on [its page](#your-installation), or import it as text. Enter only what you know, because even a list of circuit names is enough to start:

```yaml
- circuit: Kitchen sockets
  breaker: 32
  cable: ring 2.5 mm², 60 m
- circuit: Cooker
- Lights
```

The overview shows calculated Zs and works out some of what is missing. Every guess is marked ≈ with its reason. It is not a recommendation, and does not show what is really fitted. If values you entered do not usually go together, the overview points it out. Leave decisions about the wiring to a qualified electrician. The figures come from free published sources, listed in [Reference figures](docs/reference.md), which do not replace BS 7671. The full format is in [Installation format](docs/schema.md). The card shows it, with every guess marked: see [Circuits from the integration](#circuits-from-the-integration).

### Your installation

The **Configure** button of the integration opens one page with everything about your installation, for administrators only:

- **The diagram,** to add, change, move and remove circuits. It is also below the options of either card when you edit it on a dashboard.
- **Overview:** every item in words, with calculated Zs (L-E) and what does not usually go together.
- **Resistance estimates:** what each one uses, or why there is none. **Start again** deletes the load steps of one estimate. **Load steps needed for a result** is normally 20. Choose fewer, down to 5, to see results sooner while trying it out. They are less reliable, and the card points that out.
- **Import** and **Export** the installation, or part of it, as text. An import shows what it changes before you save it. Exports say which version of the format they use, so that later versions can still read them: see [Format versions](docs/schema.md#format-versions).

If the page cannot open, the button says why and what to do. What you entered is kept.

On the diagram:

- Select a circle or cable to change its name, cable, breaker, sensors, tests or notes. Leave anything you do not know empty.
- **+** connects something new to an item. **Add, then another** is the quickest way to enter a whole consumer unit.
- **Move up** and **Move down** change the order, which the cards follow. To move something to another board or circuit, change **Connected to**.
- **Remove** asks what to do with anything connected to it.
- **?** marks an item with something missing or guessed. **!** marks one with values that do not usually go together.

Each change is saved as you make it, for every card that shows the installation. Cancelling the card's settings does not undo it. A card that lists its own `nodes` is edited as YAML instead.

**Batteries and solar:** connect each one to the board it is wired to. If you have a switching device for islanding (SDFI), often sold as a gateway, add it as an **Islanding switch** and put what it keeps running behind it. Without one, batteries and solar are taken to stop when the grid does. On the card, a switch that connects only supplies is drawn between them and the consumer unit. One that also feeds circuits is drawn with the circuits.

**Importing sensors:** exports leave sensors out unless you ask for them. If the text names sensors, the import lists each one so that you can choose the matching sensor in your Home Assistant. Those with the same name are already chosen. Any left empty is not imported.

**Resistance of the wiring:** the integration can also estimate the line and neutral resistance from a board to a point where voltage is measured. It needs a voltage sensor on the board, and on one of these:

| Item | Needs | Estimate |
| --- | --- | --- |
| **Hard-wired appliance**, such as a car charger or immersion heater | Voltage at the appliance, and its power or current. If only the circuit has a meter, mark the circuit as **Feeds only one appliance** | On |
| **Board** fed from another board | Voltage at that board, and the power or current through its cable | On |
| **Smart plug** | Voltage, and power or current | Off. Turn on **Estimate the resistance of the wiring to here** if it stays in its socket |

- Only loads that switch by about 460 W or more count, and 20 are needed unless you chose another number.
- **If you move a smart plug to another socket,** choose **Start again** under **Resistance estimates**. The integration cannot tell, and the result would shift as if the wiring had changed. A different appliance in the same plug and socket does not matter.
- A meter on the circuit, if there is one, is used to leave out moments when something else on the circuit switched too.

Changing a sensor or its direction, or what is between the two ends, clears the steps collected so far. You are asked first. The diagnostics download contains readings from your home, so do not post it publicly.

## Plans

See [Strategy and planned functionality](docs/strategy.md) for what is coming, including resistance for general circuits, and alerts. Those are not available yet.

## Development

```sh
npm start   # starts Home Assistant on port 8123 and rebuilds the card on change
```

This needs Node.js and Docker. The tests also need Python 3.11 or later, with PyYAML (`pip install pyyaml`). It also resumes work after a restart. The separate steps are `npm install`, `docker compose up -d` and `npm run dev`.

Create a throwaway user, then open **Impedance dev** in the sidebar. The example lives in `dev/dashboard.yaml`. Reload the page after each rebuild. The page for editing circuits uses the same build. After changing `compose.yaml` or `dev/configuration.yaml`, run `docker compose up -d --force-recreate`.

The dashboard has a simulated house below the card, defined in `dev/simulator.yaml`. Switch loads on and off, change the solar output and battery mode, disconnect the grid or take a meter offline, and the card responds as it would to real sensors.

Run `npm test` for the card's tests and the integration's tests that need no Home Assistant. The rest are in `test/ha` and need Python 3.14:

```sh
pip install -r test/ha/requirements.txt   # in a virtual environment outside the repo
python -m pytest test/ha --asyncio-mode=auto -n auto
```

The resistance estimator can also be tried on history exported from Home Assistant. See [Trial on exported history](docs/sensors.md#trial-on-exported-history).

## Releasing

The card and the integration share one number, such as `0.1.0`. Every build adds its commit, so different code never has the same full version. A release is a simpler name for one of those builds.

| Version | Use |
| --- | --- |
| `0.0.1-fa45a0c`, `0.0.9-4ab10c2`, `0.1.0-0ab32c1` | Builds for testing |
| `0.1.0` | A release: the same code as `0.1.0-0ab32c1` |
| `0.1.0-0ab32c1.changed-5d2e8f1` | A build with changes that are not committed, named after its content. Cannot be published |

Raise the last part of the number for fixes and test builds, and the middle one for new functions or a change to the installation format. The hash does not say which build is newer, so only the number does.

1. `python3 dev/version.py` shows the full version. To publish a build for testing, use it as the tag of a GitHub release, such as `v0.0.1-fa45a0c`, and tick **Set as a pre-release**.
2. To release a build to everybody, publish another GitHub release on the same commit with the number alone as its tag, such as `v0.1.0`.
3. With the first change after publishing either, set the next number: `python3 dev/version.py 0.0.2`. This sets it in `package.json`, `package-lock.json` and `manifest.json`. Until then, CI fails, because the code differs from what was published with that number.
4. Never move a tag or replace a release. Publish the next number instead.

The workflow stops if the tag, the code or the tick do not agree. It attaches `circuit_impedance.zip`, which HACS installs, and `circuit-impedance-card.js` for use without the integration. The full version of a release is still in its diagnostics, as `build`.

The installation format has [its own version](docs/schema.md#format-versions).

`npm run package` makes a build for testing in `dist/`. While `npm run dev` is running, use `python3 dev/package.py` instead, which packs its latest build.
