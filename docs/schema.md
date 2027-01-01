# Installation format

How an electrical installation is described: what is connected to what, the cables and breakers, and which Home Assistant sensors belong where. The same description is written by hand, edited on a diagram, imported and exported.

**Status: proposal, discussed with the owner on 2026-12-28.** The integration can read, check, import, export and edit it, and works out what is missing. The card shows the result, including the sensors entered in it. The card's own YAML options are separate: see [The cards](card.md#options). All examples are made up.

Agreed with the owner so far:

- It has to be easy for a person to write, with or without a tool.
- The layout shows what is connected to what. There is one list, with no separate list of sources.
- `load` and `supply` say what an item can do.
- An islanding switch is a kind of board. It was first called `gateway`, and is named after the IET's term since 2026-12-28.
- Home Assistant stores one document per installation.
- Solar behind an islanding switch can keep running in a power cut.
- The first version has one form per item, with import and export for larger changes.
- A `circuit` described up to its furthest point is enough detail. Sockets around a ring are not listed.

Everything else here is a recommendation until the owner confirms it.

## Example

```yaml
islanding_switch: Backup gateway
connected:
  - grid: Grid
    ze: 0.35
    earthing: TN-C-S
    cable: 25/16, 3 m
  - solar: Roof panels
    breaker: B32
    cable: 6/2.5, 12 m
  - battery: Battery
    breaker: B32
    cable: 6/2.5, 8 m
    ze: 0.05
  - board: Consumer unit
    cable: 25/16, 5 m
    connected:
      - circuit: Ground floor sockets
        breaker: B32
        cable: ring 2.5/1.5, 60 m
        connected:
          - spur: Utility room
            cable: 2.5/1.5, 12 m
          - plug: Freezer plug
      - circuit: Kitchen radial
        breaker: B20
        cable: 2.5/1.5, 25 m
        tests:
          - { date: 2026-05-01, zs: 0.86 }
      - circuit: Lights
        breaker: B6
        cable: 1.5/1, 35 m
        lighting: yes
      - board: Garage
        breaker: C40
        cable: 6/6, 20 m
        connected:
          - circuit: Garage sockets
            breaker: B16
            cable: 2.5/1.5, 10 m
```

A first draft can be names only. Details can be added later, and anything missing is shown as unknown:

```yaml
board: Consumer unit
connected:
  - grid: Grid
  - circuit: Sockets
  - circuit: Lights
```

## How it works

- Each entry is an **item**. Its first line gives its kind and name.
- **`connected`** lists what is wired to an item. It says nothing about which way power flows.
- An item's **`cable` and `breaker`** belong to the wiring between it and the item it is listed under. The breaker is at the end nearer the root for circuits and boards.
- The outermost item is the **root**: a board, islanding switch or junction. It has no cable or breaker of its own.
- List order is display order. Follow the order of the breakers in the real board.

In code and documentation, an item is a *node*, and its cable and breaker are its *link*. Say "cable" and not "wire", because one cable contains several wires.

## Kinds

| Kind | Use it for | Can have `connected` | `load` | `supply` |
| --- | --- | --- | --- | --- |
| `board` | Consumer unit or distribution board | Yes | – | – |
| `islanding_switch` | A switching device for islanding (SDFI): it separates the house, or part of it, from the grid. Often sold as a gateway. `gateway` and `sdfi` are read as the same | Yes | – | – |
| `junction` | A joint or split, such as meter tails feeding two boards | Yes | – | – |
| `circuit` | A circuit, up to its furthest point | Yes | yes | no |
| `spur` | A branch off a circuit | Yes | yes | no |
| `plug` | A smart plug or meter on a circuit, with no cable of its own | No | yes | no |
| `appliance` | A hard-wired appliance on a circuit, with sensors at the appliance and no cable of its own | No | yes | no |
| `grid` | The grid connection | No | yes | yes |
| `battery` | A battery and its inverter | No | yes | yes |
| `solar` | Panels and their inverter | No | no | yes |
| `generator` | A generator | No | no | yes |

- `load` and `supply` say what an item **can** do. What it is doing now comes from its sensors and is never written here.
- The table gives the defaults. Write them only for an exception, such as a car charger that can power the house: `supply: yes`. Boards, islanding switches and junctions do not take them.
- One AC connection is one item. A hybrid inverter with panels and a battery is one `battery` item.
- `load: no` does not make a small reverse reading an error, because inverters use a little power at night.
- A `plug` shows no Zs, because its position along the circuit is not known.
- An `appliance` is the same in this respect. Use it for something hard-wired that has sensors of its own, such as a car charger or immersion heater.

## Fields

All are optional unless stated.

| Field | Applies to | Meaning |
| --- | --- | --- |
| `cable` | All but the root, `plug` and `appliance` | See below |
| `r1_r2` | As `cable` | R1+R2 of the link in Ω at 20 °C, used instead of cable data. For a ring, the value at the sockets |
| `breaker` | As `cable` | See below. Items further along use it too, until one has its own. The breaker of an item that can supply is not passed on |
| `lighting` | `circuit`, `spur` | Uses the lower voltage drop limit. Passed on like `breaker` |
| `tests` | `circuit`, `spur`, `board`, `islanding_switch`, `junction` | List of `{ date, zs }`. The latest is used, and one without a date counts as the oldest. The rest are kept for comparison |
| `ze` | Items that can supply | Impedance of the supply itself, Ω. If it is missing on the grid, it may be guessed: see [Working out what is missing](#working-out-what-is-missing) |
| `earthing` | `grid` | `TN-S`, `TN-C-S` or `TT`. Used only to guess a missing `ze` |
| `backup` | Items that can supply | Whether it keeps running without the grid. See [Islanding switch](#islanding-switch) |
| `load`, `supply` | See **Kinds** | Overrides the default |
| `single_load` | `circuit` | `yes` if it feeds only one appliance. Meters on it are then not added up, because they measure the same load. The circuit's meter can then be used for the [resistance estimate](sensors.md#which-items-get-an-estimate) of an appliance that measures only voltage |
| `estimate` | `appliance`, `plug`, and any `board` but the root | Whether to estimate the resistance of the wiring to here. The default is `no` for a plug, because it can be moved, and `yes` for the others |
| `notes` | All | Free text |
| `id` | All | Written by the software. See **Ids** |

These go beside the root item and describe the whole installation:

| Field | Default | Meaning |
| --- | --- | --- |
| `format` | `2` | Version of this format, always written by exports. See [Format versions](#format-versions) |
| `voltage` | `230` | Nominal voltage to earth |
| `temperature_factor` | `1.2` | Conductor resistance multiplier from 20 °C to operating temperature |

### Cable

| Written as | Meaning |
| --- | --- |
| `2.5/1.5, 25 m` | Line size / earth (CPC) size in mm², then length |
| `ring 2.5/1.5, 60 m` | Ring final, with the full length of the loop |
| `radial 2.5/1.5, 25 m` | Known not to be a ring |
| `2.5 mm², 25 m`, `2.5/1.5`, `25 m` or `ring` | Only part of it is known |
| `{ live: 25, neutral: 16, cpc: 16, length: 3, ring: no }` | Long form, for anything the short form cannot say |

The neutral is the same size as the line unless the long form says otherwise. Without `ring` or `radial`, the shape counts as not known.

### Breaker

| Written as | Meaning |
| --- | --- |
| `B32` | Type and rating in amps |
| `32` or `32 A` | Only the rating is known |
| `{ type: B, rating: 32, device: rcbo, rcd_ma: 30 }` | Long form. `device` and `rcd_ma` are for reference only |
| `{ device: fuse, rating: 80, max_zs: 0.5 }` | Anything other than type B, C or D needs `max_zs` in Ω before its limit can be checked |

### Writing it by hand

- Leave out what you do not know, or write `?` or `unknown`.
- A plain list of circuit names can be imported. They are put under a board called Consumer unit.
- Software reads both forms and writes the short one wherever it can.
- `yes`/`no` and `true`/`false` both work. YAML readers disagree about `yes`, so it must also be accepted as text.
- Put a name in quotes if it contains a colon followed by a space, or `#`.

## Islanding switch

"Switching device for islanding" (SDFI) is the IET's term for the device that switches an installation to and from island mode, by separating its own sources from the distribution network ([Wiring Matters, July 2026](https://electrical.theiet.org/wiring-matters/years/2026/110-july-2026/automatic-disconnection-of-supply-for-island-mode-prosumer-electrical-installations/)). A product sold as a gateway can contain one.

From the owner, 2026-12-28:

- **It is optional.** A battery or solar inverter can be connected straight to the consumer unit. It then supplies the house only while the grid is up.
- **Without the grid, sources must not feed the network.** Those without an islanding switch between them and the grid are taken to stop when it drops.
- **Exporting while the grid is up is normal** and shown as such. In Great Britain, [regulation 22 of the Electricity Safety, Quality and Continuity Regulations 2002](https://www.legislation.gov.uk/uksi/2002/2665/regulation/22/made) covers sources that run in parallel with the network. For those up to 16 A per phase, disconnecting by themselves when the supply is lost is a condition for connecting by notifying the network operator only.

These rules decide what is drawn as supplied. They do not check whether an installation meets the regulations.

The switch cuts the path towards the grid. That is the grid's own cable if the grid is connected directly to the switch, or the switch's incoming cable if not.

Everything on the other side of the cut stays supplied, as long as something there other than solar has `backup`. This replaces the present lists of backed-up circuits.

- `backup` defaults to `yes` for a battery or solar on the backed-up side of an islanding switch, and `no` for everything else.
- For solar it means that it keeps running alongside a battery or generator. Solar alone does not count as keeping the house supplied, and is not used to work out Zs in a power cut. Set `backup: no` if it shuts down.
- Without an islanding switch, nothing is backed up, and `backup: yes` is refused because it would do nothing.
- With no grid at all, everything that can supply counts as running, unless it has `backup: no`.

A house with only some circuits backed up:

```yaml
board: Main board
connected:
  - grid: Grid
  - circuit: Car charger
  - islanding_switch: Backup gateway
    connected:
      - battery: Battery
      - board: Backed-up circuits
```

Existing rules still apply: with the grid disconnected, Zs comes from the backup supply and is shown without a percentage or status. Without a grid status sensor, a power cut is never assumed.

## Sensors

Sensors are kept apart from the design, because they belong to one Home Assistant and not to the wiring. They are linked to items by `id`.

| Field | Applies to | Meaning |
| --- | --- | --- |
| `power`, `current` | All but the root | What flows through the item's own cable, or through the plug. One entity, or a list to add up |
| `voltage` | All | Measured at the item. One entity, or a list to use the lowest |
| `voltage_offset` | With `voltage` | Volts to add, to correct a sensor that reads low |
| `voltage_trusted` | With `voltage` | The sensor is known to be right, so others are [compared with it](sensors.md#specification-calibrating-voltage-sensors). Since format 2 |
| `invert` | With `power` or `current` | Reverses the sign |
| `grid_status` | `islanding_switch`, `grid` | Entity that is off while the grid is disconnected |
| `update_interval` | With any sensor | How long the slowest sensor takes to show a change. 5 to 60 s, default 30 |
| `min_step` | Items with a resistance estimate | Smallest load change used. 2 to 20 A, default 4 for the grid and 2 for anything else |

- **Sign:** for an item that can supply, positive means supplying the house. For everything else, positive means using power.
- **A meter at the breaker** goes on the circuit. **A smart plug** is a `plug` item on that circuit. Keeping them apart matters, because the resistance estimate needs the plug's own current. See [Impedance sensors](sensors.md).
- **A meter at an appliance** goes on an `appliance` item. A voltage from the meter at the breaker is the board's voltage, so it is not used as the far end of the circuit.
- **A house load meter** goes on the board it measures, such as a consumer unit behind an islanding switch.
- In a file, sensors go in a `sensors` block inside the item. Exports leave it out unless asked.
- **The supply estimate** uses the sensors of the grid and the first item. See [which ones](sensors.md#where-each-setting-goes).
- `voltage` on the grid is for a sensor at the meter, when the first item has a different one. The card does not show it.

```yaml
- circuit: Kitchen radial
  cable: 2.5/1.5, 25 m
  sensors: { power: sensor.kitchen_power, voltage: sensor.kitchen_voltage }
```

**Results** are a third layer, held only by the integration: load steps, resistance, baselines and alerts, linked by the same `id`. Home Assistant keeps the history of the sensors themselves, so nothing is copied here.

## Working out what is missing

People often do not know a breaker, a cable size, or whether a circuit is a ring. The software shows what it can from what was entered (owner, 2026-12-28). The rules are in `custom_components/circuit_impedance/inference.py`.

- Every guess is marked `≈`, says what it is based on, and marks everything calculated from it.
- Guesses are never saved or exported, and never used as the basis for a length or cable size.
- If there are two likely answers, both are given instead of choosing.

| Missing | Worked out from | Otherwise |
| --- | --- | --- |
| Length | Cable size, and R1+R2 or a tested Zs. Without those, the [live resistance](#from-the-live-resistance) | Unknown. If it may be a ring, the radial and ring lengths are both given |
| Cable size | Length, ring or radial, and R1+R2 or a tested Zs. Only when one standard twin and earth size clearly fits. Without those, the [live resistance](#from-the-live-resistance) | Unknown |
| Earth size | Line size, taking the cable to be twin and earth | Unknown |
| Ring or radial | Never guessed, whatever the breaker or cable size | Calculated as a radial, which gives the higher Zs, and marked |
| Breaker | Cable size and shape, on socket circuits: 20 A for a 2.5 mm² radial, 32 A for a 2.5 mm² ring or a 4 mm² radial. Shown as common, never as what is fitted or should be, and gives no Zs limit | Unknown. For 2.5 mm² that may be a ring, both are given |
| Main cables, such as meter tails | Never guessed. Described as often 16 or 25 mm², but as small as 10 mm² | Left out of Zs, and said so |
| `ze` | The earthing type: 0.8 Ω for TN-S, 0.35 Ω for TN-C-S. If the type is not known, 0.64 Ω, which most existing supplies are below | For TT, the resistance added by the cables is shown without a Zs |

- A cable size is **never** worked out from the breaker, because an undersized cable is exactly the fault that would hide.
- A tested Zs is used only if it is at least 0.1 Ω above the point before it. A smaller difference says little about the cable.

### From the live resistance

A [resistance estimate](sensors.md#specification-circuit-resistance) gives the line and neutral (L-N) resistance of a cable, from which its length or size can be guessed (owner, 2027-01-01). It is used only where R1+R2 and tests do not already give the answer.

- **Length** = resistance ÷ (line + neutral resistance per metre at 20 °C). A warm cable, joints and plug contacts add resistance, so it comes out too long, and every such guess says so.
- **Size** needs an entered length. It is given only if exactly one standard size of copper cable fits, allowing for a cable anywhere between 20 °C and its operating temperature. The earth size then follows from twin and earth.
- **Whole cable:** the estimate must cover all of it. It does for the cable to a board, and for a circuit marked `single_load`. Any other appliance or plug may be part way along, so there is only a note that the cable is "about 20 m long up to" it. Nothing is calculated from that note. For a ring it says "a loop of 80 m or more", because current flows both ways round.
- **Other cables on the way** are subtracted, but only if they were fully entered. Otherwise nothing is guessed.
- **A set baseline is used instead of the latest result,** so that a rising resistance does not look like a longer cable. Without one, the guess changes only when the result moves by more than 5%.
- **It cannot check itself:** the card does not compare the live resistance with a cable guessed from it.
- **Limits chosen here,** not published: three standard errors may be at most 20% of the cable's resistance, and a size may fit up to 7% below its value at 20 °C.

### Wording

People must not be led into decisions that belong to a qualified electrician (owner, 2026-12-28).

- **A guess** is worded as a guess ("perhaps", "is common"), never as a recommendation or a limit.
- **A discrepancy** is pointed out only between values the user entered, never against a guess. It states both values and what is common, and leaves the judgement to a qualified electrician.
- A Zs or voltage drop that rests on a guess is never compared with a limit.
- Built: an entered breaker larger than is common for the entered cable. Planned: loads seen by sensors against the breaker and cable. Comparing a load with a cable needs its current rating, which depends on how it is installed.

### Sources

Every published figure is in `custom_components/circuit_impedance/reference.json`, with its source and how well supported it is. [Reference figures](reference.md) shows the same list for people. The sources do not replace BS 7671 (owner, 2026-12-28).

- Wherever a guess or discrepancy relies on a figure, its source is named and linked.
- The 0.1 Ω minimum, and how closely a cable size must fit, are our own choices to avoid weak guesses.

## Ids

- The software creates an `id` from the name when an item is first saved. It never changes, so renaming or moving an item keeps its sensors and results.
- Exports include ids. People writing by hand leave them out.
- Importing an item without an id matches it only if its kind, name and place are all the same, and nothing else there shares them. Otherwise it is a new item, because a wrong match would join one circuit's history to another. The review before saving lists what would be added and removed.
- Replacing a cable or moving a plug keeps the id but makes the resistance baseline out of date. What happens to the collected steps is in [Impedance sensors](sensors.md#changes-that-clear-the-steps). **Start again**, under **Resistance estimates** on the integration's page, clears them by hand.

## Import and export

- **Small spelling mistakes** in the names of fields are put right, such as `braeker`, and listed for the user to confirm. Values are never corrected.
- **Whole installation:** shows what will be added, changed and removed, and applies nothing until confirmed. Matching items keep their sensors and results.
- **Fragment:** an item and everything under it, in the same format. The user chooses what to connect it to. Ids already in use are replaced with new ones.
- A breaker or lighting setting that came from above is written into the fragment, so its meaning does not change.
- **Privacy:** exports contain no entity names or readings by default. They still contain room names, notes and test results.

### Matching sensors

Decided by the owner and built, 2026-12-28.

If a file has sensor references, the import has a step to match them to the sensors in this Home Assistant, because the file may come from another one.

- Each sensor in the file is listed once, with the items that use it and a list to choose from, limited to the right type.
- A sensor with the same name here is already chosen, so importing your own export only needs confirming.
- One that is not matched is left out, and the item is imported without it. The review lists these.
- Items without sensors in the file keep the ones they have here.
- `voltage_offset` and `voltage_trusted` belong to one particular sensor, so they are dropped if a different one is chosen. `invert` is kept and pointed out, because another meter may have the opposite sign.

## Format versions

`format` is the version of this format. It is a whole number, apart from the version of the integration, and goes up only when the format changes. It is `2` now (from 0.0.5), which added `voltage_trusted`. 0.0.1 to 0.0.4 use 1, and cannot read 2.

- **Exports** always start with it. The installation stored in Home Assistant has it too.
- **An older format** is converted step by step to the current one when it is read, whether it is a file, part of an installation or what is stored. Exports and saves always use the current one.
- **A newer format** is refused, with a message to update the integration first.
- **Without a number,** as in most files written by hand, it is read as format 1. That stays so when there are newer formats, so a file never changes its meaning. A file that uses a newer format has to say so.

Raise the number for any change after which an older version would refuse a new file or misread it. That includes a new field, kind or permitted value, because unknown ones are refused. Changes between two releases can share one new number. To raise it:

1. Raise `FORMAT` in `installation.py`, and add the step from the previous format to `UPGRADES`.
2. Add `test/formats/<number>.yaml`, an example with every field. Leave the older examples as they are. `dev/version.py check`, which CI runs, refuses changes to one that is in a release.
3. Describe the change here.

Two other stored things have versions of their own, which Home Assistant keeps: the config entry (`VERSION` in `config_flow.py`, now 2) and the collected load steps (`store` in `collector.py`, now 1). Exports contain neither.

## Checks

List every problem at once, naming the item and the field. Refuse:

- an unknown kind or field, so that a spelling mistake is not silently ignored
- more than one grid or islanding switch, or a grid that is not connected to the root
- `connected` under a kind that cannot have it
- `load: no` with `supply: no`
- cable sizes that are not in the resistance table, and sizes, lengths or ratings that are not above zero
- the same `id` twice, or the same field twice in one item
- `backup: yes` on the grid, or on something with no islanding switch between it and the grid
- a `format` newer than the software knows

Accept, and show as incomplete: a missing cable, breaker, `ze`, test or sensor, and an installation with no grid.

## Forms

A new item is added when its details are accepted, not before, so closing the form part way leaves nothing behind (owner, 2026-12-28).

One item is one form. Its sections match the layers, so a form never mixes design and sensors in one section.

| Section | Fields | Layer |
| --- | --- | --- |
| Item | Kind, name, connected to, notes | Design |
| Cable | Sizes, length, ring, or R1+R2 | Design |
| Breaker | Type, rating, device, RCD | Design |
| Supply | `ze`, earthing, `backup`, `load`, `supply` | Design |
| Tests | Date and Zs | Design |
| Sensors | Power, current, voltage, offset, trusted, sign, timing | Sensors |

- Only the sections that apply to the kind are shown.
- The timing (`update_interval`, `min_step`) of anything without a resistance estimate is not on the forms yet. Importing it works, and the forms keep it. Choosing another voltage sensor removes `voltage_offset` and `voltage_trusted`, unless they are entered for the new one.
- The forms are on the [diagram](strategy.md#setting-up-circuits), with import and export below it for larger changes. `form_fields` in `forms.py` says which fields apply, and a test checks that the diagram has them all.

## Storage in Home Assistant

**One document per installation,** not one config sub-entry per item (owner decision, 2026-12-28). Tested on Home Assistant 2026.12.3 on 2026-12-28, with a throwaway integration and made-up installations of 12 to 150 items.

| | One sub-entry per item | One document |
| --- | --- | --- |
| Importing 40 items | 40 reloads | 1 reload |
| Importing 150 items | 150 reloads, about 4 s | 1 reload, under 0.1 s |
| Deleting a board | Home Assistant does not ask the integration, so its circuits are left connected to nothing | The form can ask what to do with them |
| An import that fails part way | Can leave half an installation | Nothing changes |
| What the user sees | A flat list in alphabetical order | A diagram that shows what is connected to what |
| Opening one item | Directly from the integration page | One step more: open the page, then select the item |

- The Configure button opens the page with the diagram, import and export.
- Design and sensors are saved together but in separate parts, so an export can leave sensors out.
- A reload loses any load step in progress, so changes that do not affect sensors should not cause one.

## Different installations

The format must suit homes other than the owner's (owner, 2026-12-28). There are made-up examples in [test/installations/](../test/installations/). `expected.json` there gives what each one must be read as, so that any other reader can be checked against the same results. They cover:

- one board with only a grid supply, no sensors, and names only
- an islanding switch with the grid, battery and solar connected to it, and one board behind it
- an islanding switch that backs up only some circuits
- meter tails split between two boards
- boards fed from other boards, several levels deep
- solar connected to a board in an outbuilding
- no grid, with a battery and a generator
- rings, spurs and smart plugs, and a circuit that can supply the house
- hard-wired appliances with sensors, and which wiring gets a resistance estimate

Anything that cannot be described is listed here as unsupported, not approximated. At present that is three-phase supplies, more than one grid connection or islanding switch, and sockets at known positions around a ring. Describing where a spur joins a ring is [noted for later](sensors.md#later).

## How it differs from the card's own options

| Card options | This format |
| --- | --- |
| `nodes` with `parent` | Nesting under `connected` |
| `supply` | A `grid` item |
| `sources` with `type` and `connects_to` | `solar`, `battery` or `generator` items, listed where they are wired |
| `backup: all` or a list | An `islanding_switch`, and `backup: yes` or `no` |
| `protection` | `breaker` |
| `measured.zs` | `tests` |
| Sensor options beside the others | A `sensors` block |
| `cable: { live, cpc, length }` | The same, or the short form |

- The integration turns the nested form into the flat list that `src/model.ts` uses, so the calculations are the same. The code is in `card.py`, and the card gets it through a WebSocket command: see [Impedance sensors](sensors.md#card-config-exactly-one-of).
- The cable from the grid moves from the first board to the grid item. Zs is the same, because the path is the same.
- The card keeps its own options for people without the integration.
- `test/installations/card.json` holds what the card gets for each example and the Zs that the integration calculates. A test checks that the card gives the same.

## Open questions

1. Whether to support three-phase supplies later. The format is single-phase only.
