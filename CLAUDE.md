# circuit-impedance-card

Home Assistant dashboard card, to be published through HACS. It maps earth fault loop impedance (Zs) across a tree of household circuits. The intended look combines a Zigbee network map (nodes and links) with power-flow-card-plus (round nodes, animated links).

This repo is public. `README.md` documents the options and calculations; keep it in step with the code.

## Environment

- Development happens in a GitHub Codespace. There is no local clone.
- `npm run dev` rebuilds `dist/circuit-impedance-card.js` on change. It is normally already running in another terminal.
- `docker compose up -d` starts Home Assistant on port 8123. The test dashboard is **Impedance dev**, defined in `dev/dashboard.yaml`.
- `dist/` is mounted into the container, so a rebuild plus a page reload with the browser cache disabled shows the change.
- `npm test` runs the calculation tests. `npm run build` type-checks and bundles.

## Code

- `src/model.ts`: validation and all electrical calculations. No rendering.
- `src/layout.ts`: tree layout, left to right, one row per leaf.
- `src/circuit-impedance-card.ts`: Lit element, SVG rendering and details panel.
- `src/types.ts`: config and tree types.
- Lit with TypeScript, bundled by Vite. Reactive properties use `static properties` with `declare`, not decorators.
- Invalid config throws from `setConfig`, so Home Assistant shows the message in an error card.

## Rules

- Never store secrets in the repo. Double-check staged files and the diff before every commit.
- Never commit real house data. `dev/dashboard.yaml` contains made-up circuits only. Real circuits belong in a dashboard created in the Home Assistant UI, which is stored in the ignored `config/` directory.
- Commit only with a `users.noreply.github.com` address. Check `git config user.email` before committing.
- Run `npm test` and `npm run build` before committing. Show the diff and wait for approval before committing or pushing.
- Add or update tests for any change to `src/model.ts`.
- Do not change electrical constants or limits without saying so and giving the source.
- Label calculated values as estimates. The card does not replace inspection and testing.
- Use Home Assistant theme variables for colours, and check both light and dark themes.
- Use British English in text and documentation.
- Keep changes small and avoid new runtime dependencies.

## Design decisions

- Impedances are entered in the config, from cable data or test results. Estimating them from live sensors is out of scope for the card itself; see "Drift monitoring" for showing values calculated elsewhere.
- A ring final is a single node using (r1+r2)/4, with spurs as child nodes.
- Protection applies to the link feeding a node and is inherited by its children until overridden.
- A measured Zs replaces the calculated value on its own node only and is compared with 80% of the limit.
- The layout is a fixed tree, not force-directed, so nodes stay in the same place between loads.
- The card must have a visual editor, for circuits, sensors and optional cable data. YAML keeps working, and both use the same config. This replaces the earlier "YAML only" decision.
- Cable length and conductor size (CSA) are both optional. See "Inferring cable data".
- Impedance, Load and Voltage are views of the same tree in one pane, switched with a selector (decided 2026-12-26).
- The Board view (consumer unit schematic) is a separate card type in the same bundle, sharing the model and circuit config format.
- Sensors depend on each installation, so the card assumes none. Each node takes optional `power`, `current` and `voltage` entities. Missing readings are estimated where possible, otherwise shown as unknown, never as zero.

## Editor (planned)

- `getConfigElement` returns a small Lit element that wraps Home Assistant's own `ha-form` and fires `config-changed`. No new dependencies.
- The circuit list uses the object selector with `fields` and `multiple: true`; sensors use the entity selector filtered by device class. The simpler `getConfigForm` is static, so it cannot offer the current circuits as a `parent` list.
- `ha-form` is not a documented API for custom elements. Check it in the dev container first.
- `power` and `current` accept one entity or a list, which is summed. For a `voltage` list, use the lowest reading.
- One meter covering several circuits is set on a parent node with those circuits below it.
- The editor must cope with incomplete circuits while they are being entered, and must never drop config keys it does not know.

## Inferring cable data (planned)

- Inputs are `r1_r2`, or `measured.zs` minus the Zs of the parent. Prefer `r1_r2`. Both are cold readings, so compare with 20 °C values.
- CSA known, length missing: length = resistance ÷ (r1 + r2 per metre), times 4 for a ring.
- Length known, CSA missing: choose the nearest standard line/CPC pair, only when the match is close and clearly better than the next. Otherwise leave it unknown.
- Both missing: do not guess. A known R1+R2 is still enough for Zs, but not for voltage drop.
- Never infer CSA from the breaker rating. An undersized cable is exactly the fault that would hide.
- Never infer from live sensors.
- Mark inferred values "≈" and do not write them to the config. Values inferred from a measured Zs cannot be used to check that same reading, so do not show a measured vs calculated comparison there.

## Drift monitoring (requirement, design open)

Monitoring impedance over time and alerting when it drifts is a core purpose, because a rising value can mean a deteriorating connection.

- The owner will share notes on a separate calculator project. Read them before designing this or starting the Impedance view.
- A card only runs while a dashboard is open, so it cannot send alerts reliably. Expected split: something in Home Assistant provides an impedance entity per circuit and an automation or alert acts on it; the card shows baseline, current value, change and status.
- Voltage drop divided by current gives line and neutral resistance, not Zs. It says nothing about the CPC, so never present it as Zs or as proof that the earth path is sound.
- Conductor temperature changes resistance by about 0.4% per °C, so drift thresholds must allow for load and ambient temperature.
- Open: source of the values, baseline, thresholds, and minimum load for a usable reading.

## Mockups

`docs/mockups/` holds proposed views (Impedance, Load, Voltage, Board), a review of similar cards, the build order and the assumptions to confirm. None is implemented yet.

## Status

v0.1.0 scaffold, not yet released. It renders correctly in Home Assistant.

## Next

Wait for the owner's calculator project notes before starting the Impedance view.

1. Dark theme: neutral lines are too faint. Use `--secondary-text-color` instead of `--disabled-color` for `.none`.
2. Links with no cable data should be a constant 2px wide, so the supply link does not change thickness partway along.
3. Mark nodes showing a measured Zs with a small "M", and include it in the accessible label.
4. Check the copper resistances and the B/C/D trip multiples in `src/model.ts` against BS 7671. They have not been verified against the published tables. The repository owner will do this.
5. Load and Voltage views (live current and voltage drop):
   - Optional `power`, `current` and `voltage` sensors per node. A node's own reading takes priority; otherwise load accumulates up the tree from its children.
   - Uses line and neutral resistance, not R1+R2, so add an optional neutral size that defaults to the line size.
   - Separate views because the limits and colours differ from Zs.
   - Mark sensor voltages "M" and estimates "≈"; show both in the details panel where both exist.
   - The 3% lighting and 5% other drop limits need checking against BS 7671 by the owner.
   - Animated links when a sensor reports load.
   - `hass` is currently not reactive. Re-render only when a configured entity changes.
6. Visual editor, then inferred cable data.
7. Board card, as a second card type.
8. Pan and zoom, if real trees prove too large to read.

## Publishing

- HACS needs a public repo with a description, topics and a published GitHub release. The `hacs` CI job fails until those exist.
- Publishing a release triggers `.github/workflows/release.yml`, which attaches the built JS. `dist/` output is not committed.
- Test the release as a HACS custom repository before submitting it to `hacs/default`.
