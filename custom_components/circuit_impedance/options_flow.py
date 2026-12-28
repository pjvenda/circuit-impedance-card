"""Describes the installation in Home Assistant's own forms.

Each change is saved when its form is submitted, then the menu is shown again.
"""

from __future__ import annotations

from dataclasses import fields, replace
from typing import Any

import probatio

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er, selector

from . import editing, matching
from .collector import (
    async_clear,
    async_with_steps,
    async_would_clear,
    async_would_resume,
)
from .const import (
    CONF_CURRENT,
    CONF_GRID_STATUS,
    CONF_INSTALLATION,
    CONF_MIN_STEP,
    CONF_POWER,
    CONF_UPDATE_INTERVAL,
    CONF_VOLTAGE,
    DOMAIN,
)
from .estimates import single, supply
from .inference import infer
from .installation import (
    EARTHING,
    KINDS,
    SENSOR_LIMITS,
    SIZES,
    Breaker,
    Cable,
    Installation,
    InvalidInstallation,
    Item,
    Test,
    load_yaml,
    read,
    to_yaml,
    write,
)
from .overview import details, escape, overview

WHOLE = "*"  # Never an item id
SUPPLY = "*"
MAX_TEXT = 200_000
MAX_LISTED = 20
MAX_NAMES = 3

SAME_FORM = (("board", "islanding_switch", "junction"), ("circuit", "spur"), ("plug", "appliance"))
LINE = "\u2003"


def _select(options: list[str], key: str | None = None, custom: bool = False) -> Any:
    config = selector.SelectSelectorConfig(
        options=options, mode=selector.SelectSelectorMode.DROPDOWN, custom_value=custom
    )
    if key:
        config["translation_key"] = key
    return selector.SelectSelector(config)


def _number(unit: str | None = None, limits: tuple[float, float] | None = None) -> Any:
    config = selector.NumberSelectorConfig(min=0, step="any", mode=selector.NumberSelectorMode.BOX)
    if limits:
        config["min"], config["max"] = limits
    if unit:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(config)


# Some systems say whether the grid is connected in words, or with a switch
STATUS_DOMAINS = ["binary_sensor", "sensor", "input_boolean", "switch"]
DEVICE_CLASSES = {
    CONF_POWER: SensorDeviceClass.POWER,
    CONF_CURRENT: SensorDeviceClass.CURRENT,
    CONF_VOLTAGE: SensorDeviceClass.VOLTAGE,
}


def _entity(field: str, multiple: bool = False) -> Any:
    if field == CONF_GRID_STATUS:
        return selector.EntitySelector(selector.EntitySelectorConfig(domain=STATUS_DOMAINS))
    return selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain="sensor", device_class=DEVICE_CLASSES[field], multiple=multiple
        )
    )


SIZE = _select([f"{size:g}" for size in SIZES])
YES_NO = _select(["usual", "yes", "no"], "yes_no")
TEXT = selector.TextSelector(selector.TextSelectorConfig(multiline=True))


def _choice(value: bool | None) -> str:
    return {None: "usual", True: "yes", False: "no"}[value]


class InstallationFlow(OptionsFlow):
    """Add, change, import and export."""

    _item: Item
    _draft: Installation | None = None
    """With an item that is being added. Saved once its details are accepted."""
    _new: Installation
    _fixes: list[str]
    _from_file: set[str]
    """Ids of the items whose sensors came from the file."""
    _notes: list[str]
    _resumed: dict[str, str]
    """Estimates being turned on that have earlier steps."""
    _restart: str

    @property
    def _home(self) -> Installation | None:
        stored = self.config_entry.options.get(CONF_INSTALLATION)
        return read(stored) if stored else None

    def _save(self, installation: Installation) -> None:
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options={
                **self.config_entry.options,
                CONF_INSTALLATION: write(installation, sensors=True),
            },
        )

    def _refuse_shared_voltage(self, new: Installation) -> None:
        """Two estimates from one voltage sensor would describe the same supply."""
        found, now = supply(new), supply(self._home)
        if isinstance(found, str) or (not isinstance(now, str) and now.voltage == found.voltage):
            return
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            stored = entry.options.get(CONF_INSTALLATION)
            if entry.entry_id == self.config_entry.entry_id or not stored:
                continue
            other = supply(read(stored))
            if not isinstance(other, str) and other.voltage == found.voltage:
                raise InvalidInstallation(
                    [f"{found.voltage} is already the supply voltage of {entry.title}"]
                )

    def _items(self, *leave_out: str, connects: bool = False) -> selector.SelectSelector:
        """A list indented to show what is connected to what."""
        depth: dict[str | None, int] = {None: -1}
        options = []
        for item in (self._draft or self._home).items:
            depth[item.id] = depth[item.parent] + 1
            if item.id not in leave_out and (KINDS[item.kind].connects or not connects):
                label = LINE * depth[item.id] + item.name
                options.append(selector.SelectOptionDict(value=item.id, label=label))
        return selector.SelectSelector(
            selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
        )

    def _form(
        self,
        step: str,
        schema: dict[Any, Any],
        values: dict[str, Any] | None = None,
        problems: list[str] | None = None,
        **placeholders: str,
    ) -> ConfigFlowResult:
        shown = ""
        if problems:
            shown = "\n".join(f"- {escape(problem)}" for problem in problems[:MAX_LISTED])
            if len(problems) > MAX_LISTED:
                shown += f"\n- and {len(problems) - MAX_LISTED} more"
            shown = f"**To put right:**\n\n{shown}\n\n"
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(probatio.Schema(schema), values or {}),
            errors={"base": "invalid"} if problems else None,
            description_placeholders={"problems": shown, **placeholders},
        )

    # Menu

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._draft = None
        if self._home is None:
            return self.async_show_menu(step_id="init", menu_options=["start", "import"])
        options = ["overview", "add", "edit", "remove", "import", "export"]
        if await async_with_steps(self.hass, self.config_entry, self._home):
            options.append("restart")
        return self.async_show_menu(step_id="init", menu_options=options)

    async def async_step_start(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._save(editing.starter())
        return await self.async_step_init()

    async def async_step_overview(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self.async_step_init()
        return self._form("overview", {}, overview=overview(self._home))

    # One item

    async def async_step_add(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        problems: list[str] = []
        home = self._home
        if user_input is not None:
            before = {item.id for item in home.items}
            try:
                added = editing.insert(
                    home, user_input["connected_to"], {user_input["kind"]: user_input[CONF_NAME]}
                )
            except InvalidInstallation as error:
                problems = error.problems
            else:
                self._draft = added
                self._item = next(item for item in added.items if item.id not in before)
                return await self.async_step_details()
        schema = {
            probatio.Required("kind", default="circuit"): _select(list(KINDS), "kind"),
            probatio.Required(CONF_NAME): selector.TextSelector(),
            probatio.Required("connected_to", default=home.root.id): self._items(connects=True),
        }
        return self._form("add", schema, user_input, problems)

    async def async_step_edit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._item = self._home.item(user_input["item"])
            return await self.async_step_details()
        return self._form("edit", {probatio.Required("item"): self._items()})

    async def async_step_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        problems: list[str] = []
        home, item = self._draft or self._home, self._item
        if user_input is not None:
            try:
                new = editing.put(home, _changed(item, user_input))
                self._refuse_shared_voltage(new)
            except InvalidInstallation as error:
                problems = error.problems
            else:
                return await self._ask_or_save(new)
        worked_out = details(item, infer(home)[item.id])
        return self._form(
            "details",
            self._details_schema(home, item),
            user_input if user_input is not None else _shown(item),
            problems,
            name=escape(item.name),
            worked_out=f"**Worked out so far** (≈ is a guess)\n\n{worked_out}" if worked_out else "",
        )

    async def _ask_or_save(self, new: Installation) -> ConfigFlowResult:
        self._new = new
        if await async_would_clear(self.hass, self.config_entry, self._home, new):
            return await self.async_step_confirm()
        return await self._resume_or_save()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Warns that steps collected so far will be deleted."""
        if user_input is None:
            lost = await async_would_clear(self.hass, self.config_entry, self._home, self._new)
            return self._form("confirm", {}, names=escape(", ".join(lost)))
        return await self._resume_or_save()

    async def _resume_or_save(self) -> ConfigFlowResult:
        self._resumed = await async_would_resume(
            self.hass, self.config_entry, self._home, self._new
        )
        if self._resumed:
            return await self.async_step_resume()
        self._save(self._new)
        return await self.async_step_init()

    async def async_step_resume(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Something may have been moved while its estimate was off."""
        if user_input is None:
            return self._form(
                "resume",
                {probatio.Required("steps"): _select(["keep", "clear"], "steps")},
                names=escape(", ".join(self._resumed.values())),
            )
        if user_input["steps"] == "clear":
            for id in self._resumed:
                await async_clear(self.hass, self.config_entry, id)
        self._save(self._new)
        return await self.async_step_init()

    async def async_step_restart(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Chooses an estimate to start again."""
        if user_input is not None:
            self._restart = user_input["estimate"]
            return await self.async_step_restart_confirm()
        found = await async_with_steps(self.hass, self.config_entry, self._home)
        options = [selector.SelectOptionDict(value=id or SUPPLY, label=n) for id, n in found.items()]
        return self._form("restart", {
            probatio.Required("estimate"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
            )
        })

    async def async_step_restart_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        item = None if self._restart == SUPPLY else self._restart
        if user_input is None:
            name = self._home.item(item).name if item else "Supply"
            return self._form("restart_confirm", {}, name=escape(name))
        await async_clear(self.hass, self.config_entry, item)
        return await self.async_step_init()

    def _details_schema(self, home: Installation, item: Item) -> dict[Any, Any]:
        optional = probatio.Optional
        schema: dict[Any, Any] = {probatio.Required(CONF_NAME): selector.TextSelector()}

        def add(name: str, content: dict[Any, Any], collapsed: bool = False) -> None:
            schema[probatio.Required(name)] = section(
                probatio.Schema(content), {"collapsed": collapsed}
            )

        if same := next((kinds for kinds in SAME_FORM if item.kind in kinds), None):
            schema[probatio.Required("kind")] = _select(list(same), "kind")
        if item.parent is not None:
            below = [i.id for i in home.below(item.id)]
            schema[probatio.Required("connected_to")] = self._items(*below, connects=True)
        if item.kind in ("circuit", "spur"):
            schema[probatio.Required("lighting", default=False)] = selector.BooleanSelector()
        if item.kind == "circuit":
            schema[probatio.Required("single_load", default=False)] = selector.BooleanSelector()
        if item.can_estimate:
            schema[probatio.Required("estimate", default=item.wants_estimate)] = (
                selector.BooleanSelector()
            )

        if item.parent is not None and KINDS[item.kind].has_cable:
            cable: dict[Any, Any] = {}
            if item.kind == "circuit":
                cable[probatio.Required("shape", default="unknown")] = _select(
                    ["unknown", "radial", "ring"], "shape"
                )
            add("cable", cable | {
                optional("live"): SIZE,
                optional("cpc"): SIZE,
                optional("length"): _number("m"),
                optional("neutral"): SIZE,
                optional("r1_r2"): _number("Ω"),
            })
            add("breaker", {
                optional("type"): _select(["B", "C", "D"]),
                optional("rating"): _number("A"),
                optional("device"): _select(["mcb", "rcbo", "fuse"], "device", custom=True),
                optional("rcd_ma"): _number("mA"),
                optional("max_zs"): _number("Ω"),
            })
        if KINDS[item.kind].supply or item.kind == "circuit":
            supply: dict[Any, Any] = {optional("ze"): _number("Ω")}
            if item.kind == "grid":
                supply[optional("earthing")] = _select(list(EARTHING))
            else:
                supply[probatio.Required("backup", default="usual")] = YES_NO
                supply[probatio.Required("supply", default="usual")] = YES_NO
                supply[probatio.Required("load", default="usual")] = YES_NO
            add("supply", supply, collapsed=item.kind == "circuit")
        if KINDS[item.kind].passes or item.kind in ("circuit", "spur"):
            add("test", {
                optional("date"): selector.DateSelector(),
                optional("zs"): _number("Ω"),
            }, collapsed=not item.tests)
        sensors: dict[Any, Any] = {}
        if item.parent is not None:
            sensors = {
                optional("power"): _entity("power", multiple=True),
                optional("current"): _entity("current", multiple=True),
                optional("invert"): selector.BooleanSelector(),
            }
        sensors[optional("voltage")] = _entity("voltage", multiple=True)
        if item.kind in ("grid", "islanding_switch"):
            sensors[optional("grid_status")] = _entity("grid_status")
        if _has_timing(item):
            for key, unit in ((CONF_UPDATE_INTERVAL, "s"), (CONF_MIN_STEP, "A")):
                sensors[optional(key)] = _number(unit, SENSOR_LIMITS[key])
        needed = _has_timing(item) or item.parent is None
        add("sensors", sensors, collapsed=not needed)
        schema[optional("notes")] = TEXT
        return schema

    async def async_step_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._item = self._home.item(user_input["item"])
            return await self.async_step_remove_confirm()
        return self._form("remove", {probatio.Required("item"): self._items(self._home.root.id)})

    async def async_step_remove_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        home, item, problems = self._home, self._item, []
        connected = home.connected(item.id)
        if user_input is not None:
            try:
                left = editing.remove(
                    home, item.id, with_connected=user_input.get("connected") == "remove"
                )
            except InvalidInstallation as error:
                problems = error.problems
            else:
                return await self._ask_or_save(left)
        schema = {}
        if connected:
            schema[probatio.Required("connected", default="keep")] = _select(
                ["keep", "remove"], "connected"
            )
        below = [i.name for i in home.below(item.id)[1:]]
        return self._form(
            "remove_confirm",
            schema,
            user_input,
            problems,
            name=escape(item.name),
            connected=f"Connected to it: {escape(', '.join(below))}." if below else "",
        )

    # Files

    async def async_step_import(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        home, problems = self._home, []
        if user_input is not None:
            self._fixes, self._notes, self._from_file = [], [], set()
            target = user_input.get("connected_to", WHOLE)
            try:
                if len(user_input["text"]) > MAX_TEXT:
                    raise InvalidInstallation(["The text is too long"])
                data = load_yaml(user_input["text"])
                if home is None or target == WHOLE:
                    new = read(data, self._fixes)
                    self._new = editing.merge(home, new) if home else new
                    self._from_file = editing.with_own_sensors(self._new, new)
                else:
                    self._new = editing.insert(home, target, data, self._fixes)
                    here = {item.id for item in home.items}
                    self._from_file = {i.id for i in self._new.items if i.sensors} - here
                found = matching.references(self._new, self._from_file)
                if not found:
                    self._refuse_shared_voltage(self._new)
            except InvalidInstallation as error:
                problems = error.problems
            else:
                return await (self.async_step_match() if found else self.async_step_review())
        schema: dict[Any, Any] = {probatio.Required("text"): TEXT}
        if home is not None:
            places = self._items(connects=True)
            options = [
                selector.SelectOptionDict(value=WHOLE, label="Replace the whole installation"),
                *(
                    selector.SelectOptionDict(value=o["value"], label=f"Connect to {o['label'].strip()}")
                    for o in places.config["options"]
                ),
            ]
            schema[probatio.Required("connected_to", default=WHOLE)] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
            )
        return self._form("import", schema, user_input, problems)

    async def async_step_match(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Matches the sensors in the file to the ones here."""
        problems: list[str] = []
        found = {_label(ref): ref for ref in matching.references(self._new, self._from_file)}
        if user_input is not None:
            chosen = {
                (ref.field, ref.entity): user_input[label]
                for label, ref in found.items()
                if user_input.get(label)
            }
            try:
                new, check_sign = matching.match(self._new, self._from_file, chosen)
                self._refuse_shared_voltage(new)
            except InvalidInstallation as error:
                problems = error.problems
            else:
                left_out = [
                    ref.entity for ref in found.values() if (ref.field, ref.entity) not in chosen
                ]
                if left_out:
                    names = ", ".join(dict.fromkeys(left_out))
                    self._notes.append(f"**Sensors left out:** {escape(names)}\n")
                if check_sign:
                    self._notes.append(
                        f"**Check the direction of:** {escape(', '.join(check_sign))}. The file "
                        "reverses the sign, but you chose another sensor.\n"
                    )
                self._new = new
                return await self.async_step_review()
        here = {
            label: ref.entity for label, ref in found.items() if self._exists(ref)
        }
        return self._form(
            "match",
            {probatio.Optional(label): _entity(ref.field) for label, ref in found.items()},
            here if user_input is None else user_input,
            problems,
            found=str(len(here)),
            total=str(len(found)),
        )

    def _exists(self, ref: matching.Reference) -> bool:
        domains = STATUS_DOMAINS if ref.field == CONF_GRID_STATUS else ["sensor"]
        if ref.entity.partition(".")[0] not in domains:
            return False
        return bool(
            self.hass.states.get(ref.entity) or er.async_get(self.hass).async_get(ref.entity)
        )

    async def async_step_review(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Shows what an import does. Nothing is saved before this."""
        if user_input is not None:
            self._save(self._new)
            return await self.async_step_init()
        found = editing.changes(self._home, self._new)
        lines = []
        for title, names in (
            ("Added", found.added), ("Changed", found.changed), ("Removed", found.removed)
        ):
            if names:
                lines.append(f"**{title} ({len(names)}):** {escape(', '.join(names))}\n")
        if not lines:
            lines.append("Nothing changes.\n")
        if self._home and found.removed and found.added:
            lines.append(
                "If something was only renamed or moved, change it with the form instead. "
                "Otherwise its sensors and history are lost.\n"
            )
        if lost := await async_would_clear(self.hass, self.config_entry, self._home, self._new):
            lines.append(
                f"**This clears the load steps collected so far for {escape(', '.join(lost))},** "
                "because they no longer apply. A resistance is unknown until there are enough new "
                "ones.\n"
            )
        if on := await async_would_resume(self.hass, self.config_entry, self._home, self._new):
            lines.append(
                f"**Continues with earlier load steps:** {escape(', '.join(on.values()))}. If one "
                "was moved meanwhile, start its estimate again afterwards.\n"
            )
        lines += self._notes
        if self._fixes:
            lines += ["**Put right while reading**\n", *(f"- {escape(fix)}" for fix in self._fixes), ""]
        lines += ["**Result**\n", overview(self._new)]
        return self._form("review", {}, review="\n".join(lines))

    async def async_step_export(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            data = editing.extract(self._home, user_input["item"], sensors=user_input["sensors"])
            return self._form("export_text", {probatio.Optional("text"): TEXT}, {"text": to_yaml(data)})
        return self._form(
            "export",
            {
                probatio.Required("item", default=self._home.root.id): self._items(),
                probatio.Required("sensors", default=False): selector.BooleanSelector(),
            },
        )

    async def async_step_export_text(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_init()


def _label(ref: matching.Reference) -> str:
    """Home Assistant shows this as it is, because it has no translation."""
    kind = {
        CONF_POWER: "power",
        CONF_CURRENT: "current",
        CONF_VOLTAGE: "voltage",
        CONF_GRID_STATUS: "grid connected",
    }[ref.field]
    more = len(ref.items) - MAX_NAMES
    names = ", ".join(ref.items[:MAX_NAMES]) + (f" and {more} more" if more > 0 else "")
    return f"{ref.entity} ({kind}): {names}"


# Between an item and its form


def _has_timing(item: Item) -> bool:
    return item.kind == "grid" or item.can_estimate


def _shown(item: Item) -> dict[str, Any]:
    cable, breaker = item.cable or Cable(), item.breaker or Breaker()
    test = item.latest_test

    def size(value: float | None) -> str | None:
        return None if value is None else f"{value:g}"

    values: dict[str, Any] = {
        CONF_NAME: item.name,
        "kind": item.kind,
        "connected_to": item.parent,
        "lighting": bool(item.lighting),
        "single_load": bool(item.single_load),
        "estimate": item.wants_estimate,
        "notes": item.notes,
        "cable": {
            "shape": {None: "unknown", True: "ring", False: "radial"}[cable.ring],
            "live": size(cable.live),
            "cpc": size(cable.cpc),
            "neutral": size(cable.neutral),
            "length": cable.length,
            "r1_r2": item.r1_r2,
        },
        "breaker": {f.name: getattr(breaker, f.name) for f in fields(Breaker)},
        "supply": {
            "ze": item.ze,
            "earthing": item.earthing,
            **{key: _choice(getattr(item, key)) for key in ("backup", "supply", "load")},
        },
        "test": {"date": test.date, "zs": test.zs} if test else {},
        "sensors": {
            key: [value] if key in ("power", "current", "voltage") and isinstance(value, str) else value
            for key, value in item.sensors.items()
        },
    }
    return {
        key: {k: v for k, v in value.items() if v is not None} if isinstance(value, dict) else value
        for key, value in values.items()
        if value is not None
    }


def _changed(item: Item, form: dict[str, Any]) -> Item:
    """The item with what was entered. Anything not on the form stays."""
    new: dict[str, Any] = {CONF_NAME: form[CONF_NAME], "notes": form.get("notes")}
    new["kind"] = form.get("kind", item.kind)
    new["parent"] = form.get("connected_to", item.parent)
    if form.get("lighting", bool(item.lighting)) != bool(item.lighting):
        new["lighting"] = form["lighting"]
    single_load = form.get("single_load", bool(item.single_load))
    if new["kind"] != "circuit":
        new["single_load"] = None
    elif single_load != bool(item.single_load):
        new["single_load"] = single_load
    plain = replace(item, kind=new["kind"], estimate=None)
    if not plain.can_estimate:
        new["estimate"] = None
    elif new["kind"] != item.kind or form.get("estimate", item.wants_estimate) != item.wants_estimate:
        wanted = form.get("estimate", item.wants_estimate)
        new["estimate"] = None if wanted == plain.wants_estimate else wanted
    if (entered := form.get("cable")) is not None:
        before = item.cable or Cable()
        shape = {"ring": True, "radial": False, "unknown": None}
        cable = Cable(
            **{
                key: _tidy(entered.get(key)) for key in ("live", "cpc", "neutral", "length")
            },
            ring=shape[entered["shape"]] if "shape" in entered else before.ring,
        )
        new["cable"] = None if cable == Cable() else cable
        new["r1_r2"] = _tidy(entered.get("r1_r2"))
    if (entered := form.get("breaker")) is not None:
        breaker = Breaker(
            type=entered.get("type"),
            device=entered.get("device") or None,
            **{key: _tidy(entered.get(key)) for key in ("rating", "rcd_ma", "max_zs")},
        )
        new["breaker"] = None if breaker == Breaker() else breaker
    if (entered := form.get("supply")) is not None:
        new["ze"] = _tidy(entered.get("ze"))
        if item.kind == "grid":
            new["earthing"] = entered.get("earthing")
        for key in ("backup", "supply", "load"):
            if key in entered:
                new[key] = {"usual": None, "yes": True, "no": False}[entered[key]]
    entered = form.get("test") or {}
    if entered.get("zs") is not None:
        test = Test(_tidy(entered["zs"]), entered.get("date"))
        if test != item.latest_test:
            others = tuple(t for t in item.tests if t.date != test.date)
            new["tests"] = (*others, test)
    if (entered := form.get("sensors")) is not None:
        shown = ("power", "current", "invert", "voltage", "grid_status")
        if _has_timing(item):
            shown += (CONF_UPDATE_INTERVAL, CONF_MIN_STEP)
        sensors = {k: v for k, v in item.sensors.items() if k not in shown}
        for key in shown:
            value = entered.get(key)
            if isinstance(value, list):
                value = value[0] if len(value) == 1 else value or None
            elif isinstance(value, float):
                value = _tidy(value)
            if value is not None and value is not False:
                sensors[key] = value
        before = item.sensors.get("voltage")
        if sensors.get("voltage") != (single(before) or before):
            sensors.pop("voltage_offset", None)  # It corrects one particular sensor
        new["sensors"] = sensors
    return replace(item, **new)


def _tidy(value: Any) -> float | None:
    """A number from a form: 25 rather than 25.0, and sizes from text."""
    if value is None:
        return None
    number = float(value)
    return int(number) if number == int(number) else number
