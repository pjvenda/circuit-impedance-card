# Circuit Impedance

A Home Assistant integration with two dashboard cards. They map your home's electrical circuits as a tree or as boards, with:

- **Earth fault loop impedance (Zs, line-earth)** of each circuit, worked out from cable data or test results
- **Live load, voltage and voltage drop,** including solar and batteries
- **Resistance of the wiring (line-neutral),** estimated from how far the voltage moves when loads switch

> [!WARNING]
> **Early and incomplete, for testing only.** There is no full release yet, and there are no usable builds on the `main` branch. Install a numbered version, such as `v0.0.1`.

Values are estimates. They are not a substitute for inspection and testing by a competent person.

## Installation

You need Home Assistant 2026.10 or later. From 2026.11, HACS is built in as the [Marketplace](https://www.home-assistant.io/integrations/marketplace/):

1. Go to **Settings > Marketplace** and select **Add from link**. Enter `pjvenda/circuit-impedance-card`. You are asked to connect a GitHub account if you have not done so.
2. Open **Circuit Impedance** in the list. **Do not select Install:** until there is a full release, that offers a commit from `main`, such as `e788804`, which does not contain the cards.
3. Instead, open the **⋮** menu in the upper-right corner, select **Install another version** and choose the highest number.
4. In the same **⋮** menu, select **Include pre-releases**. Otherwise you are offered an "update" to a commit from `main`. Do not install it.
5. Restart Home Assistant if a repair asks for it. Then add **Circuit Impedance** under **Settings > Devices & services**, and reload the browser page.

On Home Assistant 2026.10, add the repository to HACS as a custom repository of the type **Integration**, and choose the version in the same way.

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

- [The integration](docs/integration.md): describing your home, sensors, resistance estimates, import and export
- [The cards](docs/card.md): reading them, options and calculations
- [Installation format](docs/schema.md) and [reference figures](docs/reference.md) with their sources
- [Plans](docs/strategy.md): what is coming, such as alerts
- [Development and releasing](docs/development.md)
