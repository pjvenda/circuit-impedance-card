# Development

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

The resistance estimator can also be tried on history exported from Home Assistant. See [Trial on exported history](sensors.md#trial-on-exported-history).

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
3. With the first change to the shipped code after publishing either, set the next number: `python3 dev/version.py 0.0.2`. This sets it in `package.json`, `package-lock.json` and `manifest.json`. Until then, CI fails, because the code differs from what was published with that number.
4. Never move a tag or replace a release. Publish the next number instead.

The workflow stops if the tag, the code or the tick do not agree. It attaches `circuit_impedance.zip`, which the Marketplace installs, and `circuit-impedance-card.js` for use without the integration. The full version of a release is still in its diagnostics, as `build`.

The installation format has [its own version](schema.md#format-versions).

`npm run package` makes a build for testing in `dist/`. While `npm run dev` is running, use `python3 dev/package.py` instead, which packs its latest build.
