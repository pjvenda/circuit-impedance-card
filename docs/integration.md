# The integration

The integration lets you describe your installation on a page of its own, for the card to show. It also estimates the line-neutral resistance of your supply, and of the wiring to appliances and boards that have their own sensors, from how far the voltage moves when loads switch. A rising value over time can mean a deteriorating connection. You can set a baseline to compare later results with, and be warned when a result stays higher. Select an item on the card to see its estimate: see [Resistance on the card](card.md#resistance-on-the-card).

> The resistance is an estimate. It is not Zs or Ze, says nothing about the earth path, and does not replace inspection and testing.

**It needs** Home Assistant 2026.10 or later and a single-phase supply. The resistance estimate also needs a voltage sensor near the meter, and grid power or current that shows direction.

1. [Install it](../README.md#installation).
2. Under **Settings > Devices & services > Circuit Impedance**, press **Configure** (the cogwheel) to open [your installation](#your-installation). Choose **Start with a consumer unit and grid**, or **Import** a description.
3. Select the consumer unit and add the voltage sensor. Select the grid and add the power or current sensor. On the grid, also set **Slowest sensor** to how long the slowest of these takes to show a change. If you are not sure, leave it empty for 30 seconds.

The resistance entities of the supply appear once these sensors are set. Until then, **Resistance estimates** on the same page says what is missing. Each must be a single sensor, because several added together change at different moments.

| Entity | Shows |
| --- | --- |
| Line-neutral resistance | The estimate in Ω, from the latest 50 load steps. Unknown until there are 20, which can take several days |
| Resistance status | Whether to trust it. Attributes give the standard error, and how many load changes were rejected and why |
| Resistance change | How far the resistance is from its [baseline](#baseline-and-change), in %. Unknown without a baseline, a result or enough recent load steps |
| Resistance high | On while the resistance [stays higher](#warning-of-a-lasting-rise) than its baseline. Unknown, not off, without a baseline, a result or enough recent load steps |
| Accepted steps | Load steps used since the start |
| Last accepted step | When the latest one happened |

| Status | What to do |
| --- | --- |
| Collecting | Wait for more load steps |
| OK | Nothing |
| Wrong direction | Voltage rises with import. Change **Reverse the sign** on the grid |
| Voltage changes too small | Raise **Smallest load change**, or use a voltage sensor with finer steps |
| Too few steps agree | Only for a plug that measures only voltage. Use large loads there, or beyond it on the circuit |
| Inconsistent | Small and large loads disagree. Check where the voltage is measured |
| Grid disconnected | Nothing. The last result stays, and collecting resumes with the grid |
| Sensor unavailable | Check the chosen sensors. One that is silent for 10 minutes counts as unavailable |

**After an update,** restart Home Assistant. If the Android app still shows the old card, choose **Settings > Companion app > Troubleshooting > Reset frontend cache**, then close the app fully and open it again. On an iPhone, look under **Debugging** instead.

**Describing your installation:** use the diagram on [its page](#your-installation), or import it as text. Enter only what you know, because even a list of circuit names is enough to start:

```yaml
- circuit: Kitchen sockets
  breaker: 32
  cable: ring 2.5 mm², 60 m
- circuit: Cooker
- Lights
```

The overview shows calculated Zs and works out some of what is missing. Every guess is marked ≈ with its reason. It is not a recommendation, and does not show what is really fitted. If values you entered do not usually go together, the overview points it out. Leave decisions about the wiring to a qualified electrician. The figures come from free published sources, listed in [Reference figures](reference.md), which do not replace BS 7671. The full format is in [Installation format](schema.md). The card shows it, with every guess marked: see [Circuits from the integration](card.md#circuits-from-the-integration).

## Your installation

The **Configure** button of the integration opens one page with everything about your installation, for administrators only:

- **The diagram,** to add, change, move and remove circuits. It is also below the options of either card when you edit it on a dashboard.
- **Overview:** every item in words, with calculated Zs (L-E) and what does not usually go together.
- **Resistance estimates:** what each one uses, or why there is none. **Start again** deletes the load steps of one estimate. **Load steps needed for a result** is normally 20. Choose fewer, down to 5, to see results sooner while trying it out. They are less reliable, and the card points that out. This is also where a [baseline](#baseline-and-change) is set.
- **Voltage sensors:** how far each one is off against one you trust, and a button to [correct it](#correcting-voltage-sensors).
- **Import** and **Export** the installation, or part of it, as text. An import shows what it changes before you save it. Exports say which version of the format they use, so that later versions can still read them: see [Format versions](schema.md#format-versions).

The bottom of the page shows the versions of the card and the integration. They are installed together, so if they differ, it says whether to restart Home Assistant or to reset the cache on this device.

If the page cannot open, the button says why and what to do. What you entered is kept.

On the diagram:

- Select a circle or cable to change its name, cable, breaker, sensors, tests or notes. Leave anything you do not know empty. T&E is flat twin and earth cable. Its earth size follows from the size you choose: 1.5 mm² for T&E 2.5 mm². Choose **Other sizes** for any other cable, or older cable with a different earth.
- **+** connects something new to an item. **Add, then another** is the quickest way to enter a whole consumer unit.
- **Move up** and **Move down** change the order, which the cards follow. To move something to another board or circuit, change **Connected to**.
- **Remove** asks what to do with anything connected to it.
- Thicker lines are larger cables. The thinnest is also used when the size is not known. A double line is a ring.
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
| **Smart plug or socket sensor that measures only voltage** | Voltage there, and a power or current sensor on its circuit | Off. Turn it on in the same way |

- Only loads that switch by about 460 W or more count, and 20 are needed unless you chose another number.
- **With only voltage at the plug,** the circuit's meter shows that a load switched, but not where. Loads nearer the board give too little, so the result is shown as "≥", the least that the resistance can be. It needs 50 load steps, and about 1600 W or more for each if the voltage is in whole volts. Use a large load, such as a kettle, in that socket or beyond it now and then. It can be far too low otherwise, so a small value does not show that the wiring is good. It has no baseline or warning, and gives no cable length.
- **Voltage sensors do not have to agree.** Only how much each one changes when a load switches is used, never one reading against another.
- **If you move a smart plug to another socket,** choose **Start again** under **Resistance estimates**. The integration cannot tell, and the result would shift as if the wiring had changed. A different appliance in the same plug and socket does not matter.
- A meter on the circuit, if there is one, is used to leave out moments when something else on the circuit switched too.

### Cable lengths and sizes from the resistance

If a cable's size is known but not its length, or its length but not its size, the integration guesses the other from the live resistance. Guesses are marked "≈", are never saved, and give way to anything you enter.

- This works for the cable to a sub-board, and for a circuit marked as feeding only one appliance.
- For a smart plug, or an appliance that shares its circuit, the details only say how far the cable goes up to there.
- A length comes out too long if the cable is warm or has joints, or if there is a poor connection. So it does not show that a connection is good.

The [rules](schema.md#from-the-live-resistance) say when there is no guess.

### Baseline and change

A baseline is the resistance that later results are compared with. It says what was normal when it was set, **not that the wiring was sound.**

1. Wait for the learning period, normally 28 days, and at least 50 load steps. Those already collected count. **Resistance estimates** shows how far it is.
2. When it says **Ready to set**, check the value and choose **Set as the baseline**. Nothing is set by itself, and a baseline never changes by itself.
3. After a repair, or if something about the loads or sensors has changed for good, choose **Set a new baseline**. Learning starts again, and the old one stays in use until you set the next.

"No clear change" means that the difference is no more than the scatter of the load steps. A clear change can have several causes: a connection that has changed, a warmer or colder cable, or a change in the sensors or in how loads are used. Copper gains about 0.4% per °C ([source](reference.md)), so seasons alone can show as several percent.

**Learning period for a baseline** can be 1 to 90 days. A short one is for testing, and is pointed out wherever the baseline is shown.

### Warning of a lasting rise

**Resistance high** turns on when the resistance is more than 12% above its baseline, beyond the scatter, and stays there for a tenth of the learning period (about 3 days for 28) with at least 20 new load steps. It turns off after it has been back below 12% for as long. The cards mark the item with an amber **!**, and its details say what rose and what could explain it.

- **The 12%** allows for a cable 30 °C warmer than while learning, at 0.4% per °C ([source](reference.md)). It is a choice made for this integration, not a published limit.
- **It is not a safety device.** It cannot see a fault that develops within hours, a loose earth, or anything while no load switches. It misses small rises, and can take one to two weeks to notice a clear one.
- **It cannot tell why** a resistance rose. Besides a connection that has changed, a warmer cable, another sensor or different loads can explain it.
- **No message is sent.** For one, make an automation in Home Assistant that starts when **Resistance high** turns on. To hear of missing readings too, add a trigger for when it has been unknown for some days.

### Correcting voltage sensors

Voltage sensors rarely agree exactly, which the Voltage view shows as a drop or rise that is not there. While almost no current flows in a cable, its two ends have the same voltage, so what two sensors then differ by comes from the sensors.

1. On the diagram, tick **I trust this voltage sensor** for one that is known to be right, for example because a competent person checked it with a calibrated tester. Nobody can tell from the readings alone which sensor is wrong.
2. Wait for 24 idle periods over at least 3 days. Each is 5 minutes with at most 0.2 A in the cables between the two sensors, and at most one an hour counts. Every cable between them needs a power or current sensor of its own. **Voltage sensors** on the page shows how far it is, or what is missing.
3. Choose **Set correction to …** if you agree. Nothing is corrected by itself. To change or remove a correction, use **Voltage correction** on the item's form.

Switch off what you can meanwhile. A load that no meter shows causes a real drop, which would be taken for a sensor error and could hide a poor connection.

| Setting | Normally | Range |
| --- | --- | --- |
| No load | 0.2 A | 0.05 to 2 A |
| Idle periods needed | 24 | 5 to 100. They have to be spread over at least a day for every 8 |
| Smallest correction | 0.3 V | 0.1 to 2 V. Smaller differences count as agreeing |
| Largest correction | 5 V | 2 to 20 V. Nothing is suggested beyond this |

These are choices made for this integration, not published limits. Corrections do not affect resistance estimates, their load steps or baselines.

**Voltage noise** is shown with each resistance estimate after 50 measurements, which take two days or more. The "≥" results allow for it. Above 0.6 V they can still be too high or take many more load steps, and a sensor that reports more often or in finer steps would help.

### Circuit without power, and unusual voltage

The integration keeps two more kinds of on/off entity up to date. The cards show a notice while a circuit has **No power**. No message is sent for either, but you can use them in your own automations.

| Entity | On | Unknown |
| --- | --- | --- |
| **No power**, for a circuit or sub-board with sensors beyond its breaker | For a minute, nothing there has had power while the board still has voltage. Its breaker may have tripped, or someone switched it off | There is no way to tell. For example, the only plug there is offline, or devices elsewhere went at the same time |
| **Voltage out of range**, for every item with a voltage sensor | The voltage is more than 10% above or 6% below nominal: above 253 V or below 216.2 V for 230 V | The sensor does not report |

- **No power** needs a voltage sensor on the board or the grid to compare with. Smart plugs without power become unavailable, just as when they are unplugged or offline. So at least two devices on the circuit have to go together, or a sensor there has to report that it has no voltage.
- It only notices once Home Assistant shows the devices as unavailable, which can take many minutes.
- **The notice lists possible reasons,** because the readings cannot tell them apart: a breaker, RCD or fuse operated, somebody switched the circuit off, its devices are off, unplugged or offline, or a connection is loose or broken.
- **The voltage limits** are those for the supply in Great Britain, from [regulation 27 of the ESQCR 2002](https://www.legislation.gov.uk/uksi/2002/2665/regulation/27). Each can be set from 1 to 30%, under **Voltage out of range** on the page. They apply at the supply terminals. Further along a loaded circuit the voltage is lower, so allow more below if sensors there turn the entity on.
- **Neither is a safety device.** Never take a circuit to be dead, or safe to work on, because of them.

### When load steps are lost

Changing a sensor or its direction, or what is between the two ends, clears the steps collected so far, and the baseline. You are asked first. The diagnostics download contains readings from your home, so do not post it publicly.
