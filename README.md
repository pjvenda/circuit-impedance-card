# Circuit Impedance

A Home Assistant integration with two dashboard cards. They map your home's electrical circuits as a tree or as boards, with:

- **Earth fault loop impedance (Zs, line-earth)** of each circuit, worked out from cable data or test results
- **Live load, voltage and voltage drop,** including solar and batteries
- **Resistance of the wiring (line-neutral),** estimated from how far the voltage moves when loads switch

> [!WARNING]
> **Early and incomplete, for testing only.** Only the pre-releases work, such as `v0.0.1`. The `main` branch and release `v0.0.0` are an empty placeholder until there is a version for general use.

Values are estimates. They are not a substitute for inspection and testing by a competent person.

## Installation

You need Home Assistant 2026.10 or later. From 2026.11, HACS is built in as the [Marketplace](https://www.home-assistant.io/integrations/marketplace/):

1. Go to **Settings > Marketplace** and select **Add from link**. Enter `pjvenda/circuit-impedance-card`. You are asked to connect a GitHub account if you have not done so.
2. Open **Circuit Impedance** in the list. In the **⋮** menu in the upper-right corner, select **Include pre-releases**.
3. In the same menu, select **Install another version** and choose the highest number. `v0.0.0` is the placeholder, which does nothing.
4. Restart Home Assistant if a repair asks for it. Then add **Circuit Impedance** under **Settings > Devices & services**, and reload the browser page.

On Home Assistant 2026.10, add the repository to HACS as a custom repository of the type **Integration**, turn on its pre-releases and choose the version in the same way.

<details>
<summary>Updates, and installing by hand</summary>

- **Before updating,** export your installation with its sensors, and make a Home Assistant backup. An older version may be unable to read what a newer one has saved.
- **By hand:** unpack `circuit_impedance.zip` from a [release](https://github.com/pjvenda/circuit-impedance-card/releases) into `custom_components/circuit_impedance` in your configuration folder, then restart Home Assistant.
- **Old copies:** if you added `circuit-impedance-card.js` under **Settings > Dashboards > Resources** before, remove it there.

</details>

## Getting started

1. Under **Settings > Devices & services > Circuit Impedance**, press **Configure**. Start with a consumer unit and grid, or import a list of circuits.
2. Add cables, breakers and sensors on the diagram. Enter only what you know.
3. Edit a dashboard and add the **Circuit Impedance** card or its Board card. They need no options.

## Documentation

- [The integration](https://github.com/pjvenda/circuit-impedance-card/blob/dev/docs/integration.md): describing your home, sensors, resistance estimates, import and export
- [The cards](https://github.com/pjvenda/circuit-impedance-card/blob/dev/docs/card.md): reading them, options and calculations
- [Installation format](https://github.com/pjvenda/circuit-impedance-card/blob/dev/docs/schema.md) and [reference figures](https://github.com/pjvenda/circuit-impedance-card/blob/dev/docs/reference.md) with their sources
- [Plans](https://github.com/pjvenda/circuit-impedance-card/blob/dev/docs/strategy.md): what is coming, such as alerts
- Development is on the [`dev` branch](https://github.com/pjvenda/circuit-impedance-card/tree/dev). See [Development and releasing](https://github.com/pjvenda/circuit-impedance-card/blob/dev/docs/development.md)
