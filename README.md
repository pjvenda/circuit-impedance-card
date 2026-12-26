# Circuit Impedance Card

A Home Assistant dashboard card that maps earth fault loop impedance (Zs) across a tree of electrical circuits.

> Values are estimates from the data you enter. They are not a substitute for inspection and testing by a competent person.

## Installation

Add this repository to HACS as a custom repository with the type **Dashboard**, then install **Circuit Impedance Card**.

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

## Reading the card

- Each circle shows Zs in Ω. The arc and percentage show how much of the limit is used.
- **M** marks a measured value, which is compared with 80% of the maximum. Values without it are estimates.
- **!** means close to the limit and **✕** means over it.
- Each link shows the R1+R2 it adds at operating temperature, then its protection and cable. Links get thicker as the resistance they add rises, compared with the largest in the tree. A double line is a ring final, whose cable goes out and back as two legs.
- Select a circle, or the link feeding it, for details. The links back to the supply are highlighted, and a table shows what each step adds.

## Options

| Option | Default | Description |
| --- | --- | --- |
| `title` | none | Card heading |
| `supply.ze` | required | External earth fault loop impedance, Ω |
| `supply.voltage` | `230` | Nominal voltage to earth |
| `temperature_factor` | `1.2` | Conductor resistance multiplier from 20 °C to operating temperature |
| `nodes` | required | List of nodes |

### Nodes

| Option | Description |
| --- | --- |
| `id` | Required, unique |
| `name` | Label. Defaults to `id` |
| `parent` | `id` of the upstream node. Omit to connect directly to the supply |
| `cable` | `live` and `cpc` in mm², `length` in metres. Set `ring: true` for a ring final and give the full loop length |
| `r1_r2` | R1+R2 of this link in Ω at 20 °C, used instead of `cable`. For a ring, use the value at the sockets |
| `protection` | `type` (B, C or D) and `rating` in amps, or `max_zs` in Ω for anything else. Applies to this link and is inherited by child nodes |
| `measured.zs` | Test result in Ω |

## Calculation

- Zs = Ze + the sum of R1+R2 along the path, multiplied by `temperature_factor`.
- Ring finals use (r1+r2)/4.
- Maximum Zs = 0.95 × voltage ÷ (5, 10 or 20 × rating) for types B, C and D.
- A measured value replaces the calculated one on that node and is compared with 80% of the maximum. It does not change the nodes below it.
- Green is up to 80% of the applicable limit, amber is 80–100%, red is over.

Only copper conductors are supported. Reactance is ignored, which matters mainly for conductors above 35 mm².

## Plans

See [Strategy and planned functionality](docs/strategy.md) for what is coming, including live load and voltage views and resistance monitoring. None of that is available yet.

## Development

```sh
npm install
npm run build          # creates the bundle
docker compose up -d   # Home Assistant at http://localhost:8123
npm run dev            # rebuilds on change
```

Create a throwaway user, then open **Impedance dev** in the sidebar. The example lives in `dev/dashboard.yaml`. Reload the page after each rebuild. After changing `compose.yaml` or `dev/configuration.yaml`, run `docker compose up -d --force-recreate`.

Run `npm test` for the calculation tests.

## Releasing

Set the version in `package.json`, then publish a GitHub release. The workflow builds the card and attaches `circuit-impedance-card.js`.
