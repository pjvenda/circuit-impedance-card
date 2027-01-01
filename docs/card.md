# The cards

How to read the tree card and the Board card, their options, and how the values are calculated. To install them, see the [README](../README.md#installation).

> Values are estimates from the data you enter. They are not a substitute for inspection and testing by a competent person.

## Circuits from the integration

If you described your home in the [Circuit Impedance integration](integration.md), the card can show it without listing anything:

```yaml
type: custom:circuit-impedance-card
title: House circuits
```

The card follows changes made there. To change the circuits, edit the card on its dashboard: see [Your installation](integration.md#your-installation). Its only other options are `default_view`, `stale_after` and `entry`, which is needed only if there is more than one installation. The card then lists the values to choose from. Do not combine it with `nodes`.

## Circuits in the card's own options

The cards also work without the integration, or with circuits listed in their options:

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

See [Options](#options). To use the cards without the integration, copy `circuit-impedance-card.js` from a [release](https://github.com/pjvenda/circuit-impedance-card/releases) to `config/www/` and add `/local/circuit-impedance-card.js` as a JavaScript module under **Settings > Dashboards > Resources**.

## Reading the card

- The Impedance (Zs) view shows Zs, the loop impedance through the line and earth conductors (L-E). At the supply it is Ze.
- Each circle shows Zs in Ω. The arc and percentage show how much of the limit is used.
- **M** marks a measured value, which is compared with 80% of the maximum. Values without it are estimates.
- **!** means close to the limit and **✕** means over it.
- Each link shows the R1+R2 it adds at operating temperature. Their thickness follows the size of the line conductor, in proportion to its diameter. A cable of unknown size gets the thinnest line. A double line is a ring final, whose cable goes out and back as two legs. With the integration, that is also shown when the ring's size or length is not known.
- **≈** marks a value that rests on a guess made by the integration, and **≥** one that leaves out a cable that is not known. Neither is compared with a limit, except that a Zs already over the limit without the missing cable is still shown as over it. **?**, in this view only, marks the item where a guess was made. Point at it to see what the guess was based on, or select the circle for the details and sources. In the other views, the details name the items whose guessed cable a voltage drop or cable loss rests on.
- "no cable data" means neither `cable` nor `r1_r2` is set for that link, so what it adds or loses is unknown and its Zs is not shown. If a link really adds nothing, set `r1_r2: 0`. "no cable size" and "no earth size" mean that the integration has the rest of that cable, and only this is missing. A cable without its length has no such label, because lengths are often not known. Select its circuit to see why there is no Zs. With the integration, a length can also be guessed from the live resistance, and then shows beside the size, such as "2.5 mm² · ≈20 m". See [Cable lengths and sizes](integration.md#cable-lengths-and-sizes-from-the-resistance). A Zs marked "minimum" leaves out such a cable on the way, so the real one is higher. For the link from the supply, set `cable` on the consumer unit, but only if your `ze` does not already include that cable.
- Select a circle, or the link feeding it, for details. The links back to the supply are highlighted and labelled with their breaker and cable, by line conductor size. The details give every conductor size, and a table shows what each step adds.

**Zooming:** on a phone, pinch the tree to make it larger or smaller, and drag it to move around. The buttons below it do the same. At its smallest, the whole tree fits in the card. Select the percentage to go back to the usual size.

### Resistance on the card

With the [integration](integration.md), select the grid, an appliance, a smart plug or a sub-board in any view to see the estimated line and neutral (L-N) resistance of its wiring. It is not Zs, which uses the earth conductor (L-E). The estimate cannot check the earth.

- It names both ends of the wiring measured, and shows the status, the load steps used and when the last one was. Select the value for its history.
- **±** covers scatter only, not the accuracy of the sensors or temperature.
- **≥** means the least that the resistance can be. This is for a plug that measures only voltage, using [the meter of its circuit](integration.md#your-installation). It can be far too low.
- **Baseline** and **Change** compare it with an earlier result, once you [set a baseline](integration.md#baseline-and-change). "No clear change" means that the difference is no more than scatter.
- An amber **!** at the lower left of a circle, in every view, means that the resistance [stays higher](integration.md#warning-of-a-lasting-rise) than its baseline. The Board card says "resistance higher" beside the circuit's name.
- The same **!**, or "no power" on the Board card, marks a circuit that [seems to have no power](integration.md#circuit-without-power-and-unusual-voltage). A notice above the circuits then lists the possible reasons. This needs the integration.
- There is no value until there are 20 load steps, unless you [chose fewer](integration.md#your-installation) for a trial, or while the status says it cannot be relied on. If an appliance or board has no estimate, the reason is shown.

### Load view

The card opens on this view when it has live sensors. Use the buttons at the top to switch. Without sensors, this view and the Voltage view say so and stay empty.

- Circles show the power each circuit uses, or what a source supplies.
- Links show the current in the cable above the line, and the power the cable loses as heat below it. The colour and the arc show that current as a share of the breaker rating.
- Dots move the way power flows. They go faster, and links get thicker, as current rises.
- A circuit without a meter of its own shows the sum of everything on it. With the integration, a circuit marked as **Feeds only one appliance** shows the highest reading instead, because a smart plug and the appliance behind it measure the same load.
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

With the integration, its page can [suggest the correction](integration.md#correcting-voltage-sensors). To work it out yourself:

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

The resistances, limits and factors come from free published sources, listed in [Reference figures](reference.md). They do not replace BS 7671.

Only copper conductors are supported. Reactance is ignored, which matters mainly for conductors above 35 mm².
