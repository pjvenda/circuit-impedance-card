# Mockups

Design proposals, kept for reference. All four views have since been built, with differences. All circuits, loads and voltage readings are made up, and the circuits of the views match `dev/dashboard.yaml`. Each view has a light and a dark version. The dots move when an SVG is opened in a browser.

Zs values come from `src/model.ts`. Current and voltage drop are rough illustrations.

## Decision (2026-12-26)

- Impedance, Load and Voltage share one pane, with a selector to switch between them.
- The Board view will be a separate card type in the same bundle, using the same circuit config format.
- Sensors are optional and set per node, because they differ between installations. The views work with whatever is configured.

## Views

### Impedance

![Impedance view](impedance-light.svg)

Round nodes show Zs, and the arc shows the share of the limit used. Links show the R1+R2 each one adds, with width following line conductor size. In the built view, width follows the R1+R2 instead. A ring final is drawn as a double line. Needs no sensors. [Dark](impedance-dark.svg).

### Load

![Load view](load-light.svg)

Nodes show current against the breaker rating. The built view shows power on the nodes and current on the links instead. Link width and dot speed follow current. Needs a power or current sensor per circuit. [Dark](load-dark.svg).

### Voltage

![Voltage view](voltage-light.svg)

Nodes show voltage: **M** for a sensor reading, **≈** for an estimate. Links show the drop along each one. Where both exist, the details panel compares them. [Dark](voltage-dark.svg).

### Board (separate card)

![Board view](board-light.svg)

A consumer unit schematic with one row per circuit, showing Zs, current, drop and voltage together. Denser than the tree, and probably easier to read on a phone if the columns are trimmed. [Dark](board-dark.svg).

## Editing on the diagram

![Editing on the diagram](editor-light.svg)

Drawn and built on 2026-12-29. The diagram has the same layout as the tree, without readings. The form of the selected item is below it. [Dark](editor-dark.svg). In the built version, the sections of the form can be folded, longer descriptions sit under the fields, and the overview, import and export are below the diagram. See [Setting up circuits](../strategy.md#setting-up-circuits).

## Ideas taken from other cards

| Card | What it does | Used here |
| --- | --- | --- |
| [power-flow-card-plus](https://github.com/flixlix/power-flow-card-plus) | Round nodes, dots on lines with speed set by power, click for more-info | Node shape, moving dots, details on click |
| [sunsynk-power-flow-card](https://github.com/slipx06/sunsynk-power-flow-card) | Inverter-style schematic, line width can follow power, compact, lite and full styles | Width by current, the Board layout |
| [wiser-zigbee-card](https://github.com/msp1974/wiser-zigbee-card) | `vis-network` graph with physics off, positions dragged and saved in the editor, colour by device type | Fixed node positions |

The Wiser card has no README, so its row comes from reading its source. No code or artwork is copied from any of the three.

Not taken: `vis-network` (a new runtime dependency for a tree the card can already lay out), and draggable positions (could come later with a UI editor).

## Order of work

See the [strategy](../strategy.md).

## Assumptions made for the mockups

- **Drop limits** of 3% for lighting and 5% for other circuits, from BS 7671 Appendix 4. Not checked against the publication. Lighting circuits are marked with `lighting: true`.
- **Drop calculation:** neutral the same size as line, ring load lumped at the midpoint, the same 1.2 temperature factor as Zs, and no drop between the supply and the consumer unit.
- **Current** is taken as power ÷ 236 V, ignoring power factor. A current sensor would be better.
- **Spurs** show the ring's breaker rating, which says nothing about what the spur cable can carry.
- **Voltage readings:** a smart plug reads voltage at its own socket, not at the far end of the circuit.
