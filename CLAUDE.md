# circuit-impedance-card

Home Assistant dashboard card with a companion integration, to be published through the Home Assistant Marketplace, which was HACS before 2026.11. The card maps earth fault loop impedance (Zs) across a tree of household circuits. The intended look combines a Zigbee network map (nodes and links) with power-flow-card-plus (round nodes, animated links).

This repo is public. `README.md` is a short introduction (owner, 2026-12-31): keep details out of it. `docs/card.md` documents the options and calculations, `docs/integration.md` the integration, and `docs/development.md` development and releasing. Keep them in step with the code.

## Environment

- Development happens in a GitHub Codespace. There is no local clone.
- To start or resume work, run `npm start` (`dev/start.sh`). It installs packages if needed, starts Home Assistant, waits until it answers, then runs `npm run dev`. The Home Assistant user and settings are in the ignored `config/` directory, so they survive stopping the codespace but not deleting it.
- `npm run dev` rebuilds `dist/circuit-impedance-card.js` on change. It is normally already running in another terminal.
- `docker compose up -d` starts Home Assistant on port 8123. The test dashboard is **Impedance dev**, defined in `dev/dashboard.yaml`.
- `dist/` is mounted into the container twice, for the dashboard and for the integration's page, so a rebuild plus a page reload shows the change. `dev/loader.js` avoids the browser cache, because Home Assistant lets browsers keep `/local` files for 31 days.
- After changing `compose.yaml` or `dev/configuration.yaml`, run `docker compose up -d --force-recreate`.
- `dev/simulator.yaml` is a simulated house for the test dashboard: loads, solar, battery mode, grid connection and an offline meter. It has a gateway between the supplies and the consumer unit. Keep its sums balanced: house = grid + battery + solar, and consumer unit = house - solar.
- `npm test` runs the card's calculation and link route tests, then the Python tests in `test/python` (Python 3.11 or later, with PyYAML). `npm run build` type-checks and bundles.
- `test/ha` tests the integration in a test Home Assistant. It needs Python 3.14 and a virtual environment outside the repo: `pip install -r test/ha/requirements.txt`, then `python -m pytest test/ha --asyncio-mode=auto -n auto`. CI runs it, with `hassfest`.
- The integration is mounted read-only into the container. Restart Home Assistant after changing it.
- After an update, and here after every rebuild, the new card runs with the old integration until Home Assistant restarts. So the card must cope without anything newly added to the integration's messages.
- `npm run build` fails while `npm run dev` is running, because Vite allows one build at a time. Do not stop the watcher. Check with `npx tsc --noEmit && npx vite build --bypass-lock --outDir <folder outside the repo>`.

### Rebuilding the container

- Kept: everything in `/workspaces`, including unpushed commits and `config/`. Lost: the home folder, with any history export, sign-ins and agent memory. Deleting the codespace loses both.
- Afterwards, run `npm start`, and create the virtual environment for `test/ha` again.

### Checking the integration by hand

- Run `hassfest` as CI does: `docker run --rm -v "$PWD/custom_components:/github/workspace/custom_components:ro" ghcr.io/home-assistant/hassfest`.
- To try setup, upgrades or forms, start a separate Home Assistant container on another port, with a copy of `dev/` and the integration in a folder outside the repo. Remove it afterwards. Leave the one on port 8123 and its data alone, because the owner uses it.
- For an upgrade, first collect steps with the committed version (`git archive HEAD custom_components`), then swap in the new one and restart.
- Load steps in the simulator: set the battery to Idle and **Slowest sensor** to 5 s, then switch the oven and kettle at least 35 s apart. A step counts about 35 s after the load changes, and only if nothing else changed in the 35 s before it. Twenty take about 13 minutes.
- Home Assistant's forms use `probatio`, not `voluptuous`.

## Code

- `src/model.ts`: validation and all electrical calculations. No rendering.
- `src/live.ts`: load, flow direction and routes from live sensors. No rendering.
- `src/voltage.ts`: voltage and drop at each node, measured or estimated. No rendering.
- `src/installation.ts`: follows an installation in the integration, through its WebSocket command. No rendering.
- `src/power.ts`: the notice for a circuit without power. No rendering.
- `src/resistance.ts`: what to show about an estimated line-neutral resistance. No rendering.
- `src/layout.ts`: tree layout, left to right, one row per leaf, and the rounded link routes.
- `src/base-card.ts`: what both cards share: config, the installation, the values of each view and the details panels.
- `src/circuit-impedance-card.ts`: the tree, drawn as SVG. Also the entry point, which registers both cards.
- `src/board.ts` and `src/circuit-impedance-board-card.ts`: the place of each bar, supply and circuit of the Board card, and the schematic that shows them.
- `src/circuit-impedance-diagram.ts`: the diagram on which circuits are added, changed and removed. `src/edit.ts` has its fields and choices, without rendering. The integration decides which fields apply and checks every change.
- `src/circuit-impedance-tools.ts`: the overview, resistance estimates, import and export, below the diagram on the page. `src/form-styles.ts` is shared by both.
- `src/settings.ts`: where these are shown: the diagram in the card's settings on a dashboard, and everything on the integration's page.
- `src/version.ts`: the versions at the bottom of the page, and what to do when they differ. The card takes its number from `package.json`.
- `src/types.ts`: config and tree types.
- `custom_components/circuit_impedance/estimator.py`: line-neutral resistance from load steps. No Home Assistant imports.
- `custom_components/circuit_impedance/collector.py`: feeds live readings to the estimator, stores its steps and works out the status. There is one collector for the supply and one for each item with an estimate. The other files there are the commands behind the page, sensors and diagnostics.
- `custom_components/circuit_impedance/drift.py`: learning a baseline, the change from it and the warning of a lasting rise. No Home Assistant imports.
- `custom_components/circuit_impedance/calibration.py`: compares voltage sensors while almost no current flows, and suggests corrections. No Home Assistant imports. `voltages.py` feeds it, and keeps the idle periods.
- `custom_components/circuit_impedance/watch.py`: notices a circuit without power and a voltage far from nominal. No Home Assistant imports. `watching.py` feeds it. The cards show a notice for a circuit without power, from `src/power.ts`. Nothing may warn about the voltage until the owner asks (2027-01-01).
- `custom_components/circuit_impedance/installation.py`: reads, checks and writes the format in `docs/schema.md`. No Home Assistant imports. `editing.py` (import, connect, remove), `matching.py` (sensors named in an import), `estimates.py` (which resistances can be estimated, from which sensors, and why others cannot), `inference.py` (works out what is missing) and `overview.py` (describes it in words) build on it, also without Home Assistant.
- `custom_components/circuit_impedance/card.py`: turns an installation into the config the card draws, with guesses marked. No Home Assistant imports. `websocket.py` sends it.
- `custom_components/circuit_impedance/reference.json`: published figures with their sources, read through `reference.py`. Add or change figures there, then run `python3 dev/reference.py` to update `docs/reference.md`. A test keeps the constants in `src/model.ts` the same. BS 7671 itself has not been available, so use these until the owner has a copy.
- `custom_components/circuit_impedance/forms.py`: which fields an item has, and between an item and its form. No Home Assistant imports. The diagram shows them, so add a field there and in `src/edit.ts`. Tests compare them.
- `custom_components/circuit_impedance/editor.py`: the commands behind the diagram. `files.py` has those for import and export. `panel.py` gives browsers the card on every dashboard, and registers the page that the Configure button opens. Neither may ever stop the integration from starting. `saving.py` reads and saves an installation.
- `custom_components/circuit_impedance/options_flow.py`: only says what to do when the page cannot open. Sensors are entered on the page, never when the integration is added (owner, 2026-12-28). `migration.py` moves those of older entries.
- `test/formats/`: one example of each version of the installation format. Never change one that has been released. For any change to the format, follow [Format versions](docs/schema.md#format-versions).
- `test/installations/`: made-up examples of different homes, with the results every reader must give. Never add a real one. After changing one, or `card.py` or `inference.py`, run `python3 dev/card_examples.py` to update `card.json`, which keeps the card and the integration in agreement.
- `dev/package.py`: packs the integration with the built card inside, as HACS installs it. `npm run package` builds first.
- `dev/version.py`: shows the full version, sets its number everywhere, and checks that none is used for two different things. CI runs the check.
- `dev/trial.py`: runs the estimator on exported history. Never put exports in the repo.
- Lit with TypeScript, bundled by Vite. Reactive properties use `static properties` with `declare`, not decorators.
- Invalid config throws from `setConfig`, so Home Assistant shows the message in an error card.

## Rules

- Never store secrets in the repo. Double-check staged files and the diff before every commit.
- **Never push until the owner says so for that push, and do not ask about it** (owner, 2026-12-28). Passing checks is not permission. Say briefly that the work is not pushed.
- Keep plans, decisions and lessons in these docs, not only in an agent's own memory, which a container rebuild deletes. Leave out secrets and anything that identifies a home, such as its readings or sensor names.
- Never commit real house data. `dev/dashboard.yaml` contains made-up circuits only. Real circuits belong in a dashboard created in the Home Assistant UI, which is stored in the ignored `config/` directory.
- Commit only with a `users.noreply.github.com` address. Check `git config user.email` before committing.
- Run `npm test`, `npm run build` and, for changes to the integration, `test/ha` before committing. Commit locally once they pass (owner, 2026-12-28).
- Add or update tests for any change to `src/model.ts` or the integration.
- Do not change electrical constants or limits without saying so and giving the source.
- Mark every guess as one, and never infer a cable size from a breaker.
- Never lead people into decisions that belong to a qualified electrician (owner, 2026-12-28). Word guesses as guesses, not recommendations. Point out discrepancies only between entered values. Draw conclusions or recommend only what official documentation supports, and name the source wherever users see it. See [Wording](docs/schema.md#wording).
- Wherever Zs or Ze is shown, say it is line-earth (L-E). Label the live estimate line-neutral (L-N) (owner, 2026-12-28).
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
- Circuits, sensors and optional cable data are set up visually, on the diagram. The integration has one page for all of its setup and no dialogs for it (owner, 2026-12-29). `config_panel_domain` makes the Configure button open that page and hides the options dialog, so anything new in setup goes on the page. The card also accepts circuits in YAML, using the same field names, and must work without the integration.
- The card is mainly for live data, as current as the sensors allow (owner, 2026-12-26). Mark old readings.
- An installation can have several sources: grid, solar and battery, with separate inverters (owner, 2026-12-26). Grid and battery flow both ways, and what the battery feeds in a power cut is configurable. Never treat grid import as house load, and never apply grid Zs figures when running disconnected from the grid. Then Zs comes from the backup source and is shown without a percentage or status. Fault current checks do not belong in the Impedance view. They may get a view of their own later. The proposed design is in [docs/strategy.md](docs/strategy.md).
- Link width shows the cable size on the setup diagram and in the Impedance view, and the value of the current view in Load and Voltage (owner, 2027-01-01).
- Cable length and conductor size (CSA) are both optional. The rules for inferring them are in [docs/strategy.md](docs/strategy.md).
- Impedance, Load and Voltage are views of the same tree in one pane, switched with a selector (decided 2026-12-26).
- The Board card (consumer unit schematic) is a separate card type in the same bundle, sharing the model, circuit config format and details panels. It takes its values from the views, never from calculations of its own.
- Sensors depend on each installation, so the card assumes none. Each node takes optional `power`, `current` and `voltage` entities. Missing readings are estimated where possible, otherwise shown as unknown, never as zero.

## Plans

Read these before starting any feature, and update them in the same change when something is decided or built:

- [docs/strategy.md](docs/strategy.md): purpose, principles, planned functionality with status, and order of work. This is the only place for the plan.
- [docs/schema.md](docs/schema.md): format for describing an installation, for the diagram, import and export, and the rules for guesses. Built in the integration, which converts it for the card. The card keeps its own options for use without the integration.
- [docs/sensors.md](docs/sensors.md): deriving resistance from live readings, expected accuracy, estimator and the companion integration.
- [docs/mockups/](docs/mockups/README.md): proposed views, using made-up data.

## Drift monitoring

Monitoring resistance over time and alerting when it drifts is a core purpose, because a rising value can mean a deteriorating connection. See [docs/sensors.md](docs/sensors.md).

- The calculation and monitoring logic lives in this repo (decided 2026-12-26). It goes in a companion integration that also ships the card (approved 2026-12-26). Its specification may still be refined, so confirm details with the owner before building it.
- A card runs only while a dashboard is open, so it must not be relied on to collect data or send alerts.
- Voltage probes may be offset, so never work out resistance by comparing two probes directly. Use only voltage changes seen when the circuit is loaded (owner decision, 2026-12-26).
- Live readings give line and neutral resistance, not Zs. Never present them as Zs or as proof that the earth path is sound.
- Real history exports are house data. Never store them in the repo.

## Status

The latest pre-release is 0.0.5, an incomplete test build (2027-01-01). There is no release for general use yet. The Impedance, Load and Voltage views and the Board card are built, with sources and live sensors. The integration describes the installation, which the card shows. It also estimates the resistance of the supply and of the wiring to appliances, sub-boards and chosen plugs, also plugs that measure only voltage (shown as "≥"), which the card shows in its details panel. A baseline can be set for each, the change from it is shown, and a binary sensor warns of a lasting rise. Missing cable lengths and sizes are guessed from tests or from the live resistance. Corrections of voltage sensors are suggested against a trusted one. Entities show a circuit without power, with a notice on the cards, and a voltage out of range (0.0.6, not released). Circuits can be edited on a diagram. Releases contain the card inside the integration.

## Next

See [Where things stand](docs/strategy.md#where-things-stand), then "Order of work", in the strategy.

## Publishing

- HACS is built into Home Assistant as the Marketplace since 2026.11. It reads the same `hacs.json`, and `hacs/default` is still the catalogue. Check its [documentation](https://www.home-assistant.io/integrations/marketplace/) before describing its interface.
- The type is Integration. The release has the built card inside it, as a zip (`hacs.json`).
- Every build is `number-commit`, such as `0.1.0-0ab32c1`, and a release is its alias, `0.1.0` (owner, 2026-12-30). Set the number with `dev/version.py`, never by hand. The scheme and steps are under Releasing in `docs/development.md`. After publishing, the first change to the shipped code also sets the next number, not changes to documentation (owner, 2026-12-31).
- The first ones published are builds for the owner's own testing, not for the public or the HACS list (owner, 2026-12-30).
- Brand images are in the integration's `brand/`: `icon.png` (256 px) and `icon@2x.png` (512 px), drawn from `docs/brand/icon.svg`. Accepted by the owner for now (2026-12-29). After changing the SVG, export both again with a transparent background.
- HACS needs a public repo with a description, topics and a published GitHub release. The `hacs` CI job is switched off with `if: false` until then (owner decision, 2026-12-26).
- Publishing a release triggers `.github/workflows/release.yml`, which attaches the zip and the built JS. `dist/` output is not committed.
- Work on the `dev` branch. `main` is an empty placeholder, published as `v0.0.0`, and only pre-releases work (owner, 2026-12-31). See [Branches](docs/development.md#branches). Keep `v0.0.0` a full release: without one, the Marketplace offers the latest commit on `main` as an update (`display_available_version` in core's `marketplace/repositories/base.py`) and ignores `hide_default_branch`.
- After changing `README.md` or `release.yml`, copy them to `main` too. Links in `README.md` are absolute, so that it is the same on both.
- Test the release as a custom repository before submitting it to `hacs/default`.
