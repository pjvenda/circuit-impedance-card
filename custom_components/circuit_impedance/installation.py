"""Reads and writes the description of an electrical installation.

The format is described in docs/schema.md. People write it nested, and the
rest of the code uses a flat list of items, each naming its parent.

No Home Assistant code belongs here.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from copy import deepcopy
from dataclasses import dataclass, field, fields
from datetime import date
from difflib import get_close_matches
from math import isfinite
from typing import Any

# The version of the format, apart from that of the integration. When to raise it
# is in docs/schema.md, under "Format versions".
FORMAT = 2
# From each older format to the next one. Each changes the data it is given
UPGRADES: dict[int, Callable[[dict[str, Any]], None]] = {
    1: lambda data: None,  # 2 only added voltage_trusted
}
MAX_DEPTH = 20
MAX_ITEMS = 1000

# Conductor sizes in mm². The same as the resistance table in src/model.ts.
SIZES = (1, 1.5, 2.5, 4, 6, 10, 16, 25, 35)
EARTHING = ("TN-S", "TN-C-S", "TT")
# What the resistance estimates can work with: seconds, then amps
SENSOR_LIMITS = {"update_interval": (5, 60), "min_step": (2, 20)}


@dataclass(frozen=True)
class Kind:
    connects: bool
    """Can have other items connected to it."""
    load: bool = False
    supply: bool = False
    passes: bool = False
    """Only passes power on, so load and supply do not apply."""
    has_cable: bool = True
    """False for something on a circuit, whose place along it is not known."""


KINDS = {
    "board": Kind(connects=True, passes=True),
    "islanding_switch": Kind(connects=True, passes=True),
    "junction": Kind(connects=True, passes=True),
    "circuit": Kind(connects=True, load=True),
    "spur": Kind(connects=True, load=True),
    "plug": Kind(connects=False, load=True, has_cable=False),
    "appliance": Kind(connects=False, load=True, has_cable=False),
    "grid": Kind(connects=False, load=True, supply=True),
    "battery": Kind(connects=False, load=True, supply=True),
    "solar": Kind(connects=False, supply=True),
    "generator": Kind(connects=False, supply=True),
}
# Other names for a kind, which are read but never written. The IET's term is
# "switching device for islanding" (SDFI). It is often sold as a gateway.
ALIASES = {"gateway": "islanding_switch", "sdfi": "islanding_switch"}


def a_kind(kind: str) -> str:
    """A kind in words, such as "an islanding switch"."""
    return f"{'an' if kind[0] in 'aeiou' else 'a'} {kind.replace('_', ' ')}"


class InvalidInstallation(ValueError):
    """Everything that is wrong, so that it can be put right in one go."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Cable:
    live: float | None = None
    cpc: float | None = None
    neutral: float | None = None
    """None means the same as the line conductor."""
    length: float | None = None
    """Metres. For a ring, the full length of the loop."""
    ring: bool | None = None
    """True for a ring, False for a radial, None when it is not known."""


@dataclass(frozen=True)
class Breaker:
    type: str | None = None
    rating: float | None = None
    device: str | None = None
    rcd_ma: float | None = None
    max_zs: float | None = None


@dataclass(frozen=True)
class Test:
    zs: float
    date: str | None = None


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    name: str
    parent: str | None = None
    new_id: bool = field(default=False, compare=False)
    """The id was made from the name, so it was not in the file."""
    cable: Cable | None = None
    r1_r2: float | None = None
    breaker: Breaker | None = None
    lighting: bool | None = None
    tests: tuple[Test, ...] = ()
    ze: float | None = None
    earthing: str | None = None
    backup: bool | None = None
    load: bool | None = None
    supply: bool | None = None
    single_load: bool | None = None
    """A circuit that feeds only one appliance."""
    estimate: bool | None = None
    """Whether to estimate the resistance of the wiring to here."""
    notes: str | None = None
    sensors: dict[str, Any] = field(default_factory=dict)

    @property
    def can_load(self) -> bool:
        return KINDS[self.kind].load if self.load is None else self.load

    @property
    def can_supply(self) -> bool:
        return KINDS[self.kind].supply if self.supply is None else self.supply

    @property
    def can_estimate(self) -> bool:
        """Whether the resistance of the wiring to here can be estimated."""
        return self.kind in ("plug", "appliance") or (
            self.kind == "board" and self.parent is not None
        )

    @property
    def wants_estimate(self) -> bool:
        """A plug can be moved, so its estimate has to be asked for."""
        if self.estimate is None:
            return self.can_estimate and self.kind != "plug"
        return self.estimate

    @property
    def latest_test(self) -> Test | None:
        """One without a date counts as the oldest."""
        return max(self.tests, key=lambda test: test.date or "", default=None)


@dataclass(frozen=True)
class Installation:
    items: tuple[Item, ...]
    """The root first, and each item after the one it is connected to."""
    voltage: float = 230
    temperature_factor: float = 1.2

    @property
    def root(self) -> Item:
        return self.items[0]

    def item(self, id: str) -> Item:
        return next(item for item in self.items if item.id == id)

    def connected(self, id: str) -> list[Item]:
        return [item for item in self.items if item.parent == id]

    def below(self, id: str) -> list[Item]:
        """The item and everything connected through it."""
        found = {id}
        for item in self.items:
            if item.parent in found:
                found.add(item.id)
        return [item for item in self.items if item.id in found]

    def _path(self, item: Item) -> Iterator[Item]:
        """The item, then what it is connected to, up to the root."""
        while True:
            yield item
            if item.parent is None:
                return
            item = self.item(item.parent)

    def breaker(self, id: str) -> Breaker | None:
        """The breaker protecting an item: its own, or the nearest above."""
        item = self.item(id)
        if item.breaker or item.can_supply:
            return item.breaker
        return next(
            (i.breaker for i in self._path(item) if i.breaker and not i.can_supply), None
        )

    def lighting(self, id: str) -> bool:
        path = self._path(self.item(id))
        return next((i.lighting for i in path if i.lighting is not None), False)

    def without_grid(self) -> list[Item]:
        """What is on the house side when the grid is disconnected.

        All of it if there is no grid, and nothing if there is no islanding switch.
        """
        grid = next((i for i in self.items if i.kind == "grid"), None)
        if grid is None:
            return list(self.items)
        switch = next((i for i in self.items if i.kind == "islanding_switch"), None)
        if switch is None:
            return []
        if grid.parent == switch.id:
            return [i for i in self.items if i is not grid]
        return self.below(switch.id)

    def runs_without_grid(self, id: str) -> bool:
        """Whether a supply keeps running when the grid is disconnected."""
        item = self.item(id)
        if not item.can_supply or item not in self.without_grid():
            return False
        if item.backup is not None:
            return item.backup
        off_grid = all(i.kind != "grid" for i in self.items)
        return item.kind in ("battery", "solar") or off_grid

    def backed_up(self) -> set[str]:
        """Ids of everything that stays supplied without the grid.

        Solar needs another supply to follow, so it does not count alone.
        """
        side = self.without_grid()
        if any(i.kind != "solar" and self.runs_without_grid(i.id) for i in side):
            return {i.id for i in side if not i.can_supply or self.runs_without_grid(i.id)}
        return set()


# Reading

_NUMBER = r"\d+(?:\.\d+)?"
_CABLE = re.compile(
    rf"(?P<shape>(?:ring|radial)\b)?\s*"
    rf"(?:(?P<live>{_NUMBER})\s*(?:/\s*(?P<cpc>{_NUMBER})(?:\s*mm(?:²|2)?)?|mm(?:²|2)?))?"
    rf"\s*,?\s*(?:(?P<length>{_NUMBER})\s*m)?",
    re.IGNORECASE,
)
_BREAKER = re.compile(rf"(?P<type>[BCD])?\s*(?P<rating>{_NUMBER})\s*A?", re.IGNORECASE)
_UNKNOWN = ("?", "", "unknown")
_ENTITY = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_ID = re.compile(r"[a-z0-9_]+")

_TOP = ("format", "voltage", "temperature_factor")
_LINK = ("cable", "r1_r2", "breaker")
_FIELDS = (
    *(f.name for f in fields(Item) if f.name not in ("kind", "name", "parent", "new_id")),
    "connected",
)
_FLOWS = ("power", "current")
_SENSOR_LISTS = (*_FLOWS, "voltage")
_SENSOR_NUMBERS = ("voltage_offset", "update_interval", "min_step")
_SENSORS = (*_SENSOR_LISTS, *_SENSOR_NUMBERS, "invert", "grid_status", "voltage_trusted")


def load_yaml(text: str) -> Any:
    """Parses YAML. A repeated field is an error, because one would be lost."""
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def mapping(loader: yaml.SafeLoader, node: yaml.MappingNode) -> dict[Any, Any]:
        keys = [loader.construct_object(key) for key, _ in node.value]
        twice = [str(key) for key, count in Counter(map(str, keys)).items() if count > 1]
        if twice:
            raise InvalidInstallation(
                [f"Line {node.start_mark.line + 1}: {', '.join(twice)} is written twice"]
            )
        return loader.construct_mapping(node, deep=True)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    try:
        return yaml.load(text, Loader)  # noqa: S506 - based on SafeLoader
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f"Line {mark.line + 1}: " if mark else ""
        reason = getattr(error, "problem", None) or "it could not be read"
        raise InvalidInstallation([f"{where}this is not valid YAML: {reason}"]) from None


def up_to_date(data: dict[str, Any]) -> dict[str, Any]:
    """The same description in the current format. Leaves the original as it was."""
    # Without a number it is format 1 for good, so that a newer version of the
    # software never gives an old file another meaning
    version = data.get("format", 1)
    if type(version) is not int or version < 1:
        raise InvalidInstallation(["format must be a whole number, such as 1"])
    if version > FORMAT:
        raise InvalidInstallation(
            [
                f"This file uses format {version}, but only {FORMAT} is known. "
                "Update the integration first"
            ]
        )
    if version < FORMAT:
        data = deepcopy(data)
        for older in range(version, FORMAT):
            UPGRADES[older](data)
        data["format"] = FORMAT
    return data


def read(data: Any, fixes: list[str] | None = None) -> Installation:
    """Reads the nested form. Raises InvalidInstallation with every problem.

    With a list for `fixes`, small mistakes are put right and described there,
    for the user to confirm. Without one they are problems like any other.
    """
    return _Reader(fixes).read(data)


def check(installation: Installation) -> Installation:
    """Checks an installation that was changed in code."""
    return read(write(installation, sensors=True))


class _Reader:
    def __init__(self, fixes: list[str] | None) -> None:
        self.fixes = fixes
        self.problems: list[str] = []
        self.items: list[Item] = []
        self.ids: set[str] = set()
        self.scanned = 0

    def read(self, data: Any) -> Installation:
        if isinstance(data, list) and data and self.fixes is not None:
            self.fixes.append("Put everything under a board called Consumer unit")
            data = {"board": "Consumer unit", "connected": data}
        if not isinstance(data, dict):
            raise InvalidInstallation(["Start with a board, islanding_switch or junction"])
        data = up_to_date(data)
        whole = {
            key: self._number(data[key], key) for key in _TOP[1:] if data.get(key) is not None
        }
        self._collect_ids(data, 0)
        self._item({k: v for k, v in data.items() if k not in _TOP}, None, 0)
        if self.items:
            self._check_whole()
        if self.problems:
            raise InvalidInstallation(self.problems)
        return Installation(tuple(self.items), **whole)

    # Ids

    def _collect_ids(self, data: Any, depth: int) -> None:
        """Ids in the file come first, so that made-up ones avoid them."""
        # The full check comes later. This stops a file that refers to itself.
        self.scanned += 1
        if not isinstance(data, dict) or depth > MAX_DEPTH or self.scanned > MAX_ITEMS:
            return
        if data.get("id") is not None:
            self.ids.add(str(data["id"]))
        children = data.get("connected")
        for child in children if isinstance(children, list) else ():
            if self.scanned > MAX_ITEMS:
                return
            self._collect_ids(child, depth + 1)

    def _new_id(self, name: str, kind: str) -> str:
        plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        base = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_") or kind
        id, number = base, 2
        while id in self.ids:
            id, number = f"{base}_{number}", number + 1
        self.ids.add(id)
        return id

    # Items

    def _item(self, data: Any, parent: Item | None, depth: int) -> None:
        if len(self.items) >= MAX_ITEMS or depth > MAX_DEPTH:
            problem = f"More than {MAX_ITEMS} items, or more than {MAX_DEPTH} levels"
            if problem not in self.problems:
                self.problems.append(problem)
            return
        under = f" under {parent.name}" if parent else ""
        if isinstance(data, str) and data.strip() and self.fixes is not None:
            self.fixes.append(f"{data.strip()}: taken as a circuit")
            data = {"circuit": data}
        if not isinstance(data, dict):
            self.problems.append(
                f"An item{under} must start with its kind and name, such as circuit: Lights"
            )
            return
        data = {
            ALIASES[key] if key in ALIASES and ALIASES[key] not in data else key: value
            for key, value in data.items()
        }
        data = self._spelling(data, (*KINDS, *_FIELDS), f"An item{under}")
        kinds = [key for key in data if key in KINDS]
        if len(kinds) != 1:
            found = f"{' and '.join(kinds)} together" if kinds else ", ".join(map(str, data)) or "nothing"
            self.problems.append(
                f"An item{under} needs one kind ({', '.join(KINDS)}), but has {found}"
            )
            return
        kind = kinds[0]
        name = data[kind]
        if isinstance(name, bool) or not isinstance(name, (str, int, float)) or not str(name).strip():
            self.problems.append(f"{a_kind(kind).capitalize()}{under} needs a name")
            return
        name = str(name).strip()
        values = {
            k: v for k, v in data.items() if k not in (kind, "connected", "id") and not _unknown(v)
        }
        for key in [key for key in values if key not in _FIELDS]:
            self.problems.append(f"{name}: unknown field {key}{_suggest(key, _FIELDS)}")
            del values[key]

        id = data.get("id")
        if id is None:
            id = self._new_id(name, kind)
        elif not isinstance(id, str) or not _ID.fullmatch(id):
            self.problems.append(f"{name}: id can only have a to z, 0 to 9 and _")
            id = str(id)
        elif any(item.id == id for item in self.items):
            self.problems.append(f"{name}: id {id} is used twice")

        read = {key: self._field(name, key, value) for key, value in values.items()}
        item = Item(
            id=id,
            kind=kind,
            name=name,
            parent=parent.id if parent else None,
            new_id=data.get("id") is None,
            **{key: value for key, value in read.items() if value is not None},
        )
        self._check_item(item, set(values))
        self.items.append(item)

        children = data.get("connected")
        if children is None:
            return
        if not KINDS[kind].connects:
            self.problems.append(f"{name}: nothing can be connected to {a_kind(kind)}")
        elif not isinstance(children, list):
            self.problems.append(f"{name}: connected must be a list, with - before each item")
        else:
            for child in children:
                self._item(child, item, depth + 1)

    def _check_item(self, item: Item, given: set[str]) -> None:
        kind = KINDS[item.kind]

        def refuse(keys: tuple[str, ...], reason: str) -> None:
            for key in keys:
                if key in given:
                    self.problems.append(f"{item.name}: {key} {reason}")

        if item.parent is None:
            if not KINDS[item.kind].passes:
                self.problems.append(
                    f"{item.name}: start with a board, islanding switch or junction, not {a_kind(item.kind)}"
                )
            refuse(_LINK, "does not apply to the first item. Put it on what is connected to it")
            if any(key in item.sensors for key in _FLOWS):
                self.problems.append(
                    f"{item.name}: the first item has no cable of its own to measure power or current in"
                )
        elif not kind.has_cable:
            refuse(_LINK, f"does not apply to {a_kind(item.kind)}")
        if kind.passes:
            refuse(("load", "supply"), f"does not apply to {a_kind(item.kind)}")
        elif not item.can_load and not item.can_supply:
            self.problems.append(f"{item.name}: load and supply cannot both be no")
        if kind.passes or not item.can_supply:
            refuse(("ze", "backup"), "only applies to something that can supply the house")
        if item.kind not in ("circuit", "spur"):
            refuse(("lighting",), "only applies to a circuit or spur")
        if not (kind.passes or item.kind in ("circuit", "spur")):
            refuse(("tests",), f"does not apply to {a_kind(item.kind)}")
        if item.kind != "grid":
            refuse(("earthing",), "only applies to the grid")
        if item.kind != "circuit":
            refuse(("single_load",), "only applies to a circuit")
        if not item.can_estimate:
            refuse(("estimate",), "only applies to an appliance, a plug, or a board fed from another")
        if "grid_status" in item.sensors and item.kind not in ("grid", "islanding_switch"):
            self.problems.append(f"{item.name}: grid_status only applies to the grid or an islanding switch")

    def _check_whole(self) -> None:
        for kind in ("grid", "islanding_switch"):
            names = [item.name for item in self.items if item.kind == kind]
            if len(names) > 1:
                self.problems.append(f"Only one {kind.replace('_', ' ')} is supported, but there are: {', '.join(names)}")
        grid = [item for item in self.items if item.kind == "grid"]
        if any(item.parent != self.items[0].id for item in grid):
            self.problems.append(f"{grid[0].name}: the grid must be connected to the first item")
        whole = Installation(tuple(self.items))
        side = {item.id for item in whole.without_grid()}
        for item in self.items:
            if item.backup and item.kind == "grid":
                self.problems.append(f"{item.name}: backup does not apply to the grid")
            elif item.backup and item.id not in side:
                self.problems.append(
                    f"{item.name}: backup needs an islanding switch (gateway) between it and the grid. "
                    "Without one, it stops when the grid does, so choose no or leave this out"
                )

    def _spelling(self, data: dict[Any, Any], known: tuple[str, ...], where: str) -> dict[Any, Any]:
        """Corrects the names of fields that are nearly right."""
        if self.fixes is None:
            return data
        where = next((str(data[key]) for key in data if key in KINDS and data[key]), where)
        fixed: dict[Any, Any] = {}
        for key, value in data.items():
            match = _close(key, known)
            if key not in known and match and match not in data and match not in fixed:
                self.fixes.append(f"{where}: read {key} as {match}")
                key = match
            fixed[key] = value
        return fixed

    # Fields

    def _field(self, name: str, key: str, value: Any) -> Any:
        label = f"{name}: {key}"
        if key == "cable":
            return self._cable(value, label)
        if key == "breaker":
            return self._breaker(value, label)
        if key == "tests":
            return self._tests(value, label)
        if key == "sensors":
            return self._sensors(value, label)
        if key == "r1_r2":
            return self._number(value, label)
        if key == "ze":
            return self._number(value, label, zero=True)
        if key == "earthing":
            return self._choice(value, label, EARTHING)
        if key == "notes":
            return str(value)
        return self._flag(value, label)

    def _number(self, value: Any, label: str, zero: bool = False) -> float | None:
        good = isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)
        if not good or value < 0 or (value == 0 and not zero):
            self.problems.append(f"{label} must be a number {'of 0 or more' if zero else 'above 0'}")
            return None
        return value

    def _flag(self, value: Any, label: str) -> bool | None:
        # YAML readers disagree about whether yes is text
        flag = {"yes": True, "no": False, "true": True, "false": False}.get(str(value).lower())
        if flag is None:
            self.problems.append(f"{label} must be yes or no")
        return flag

    def _choice(self, value: Any, label: str, choices: tuple[str, ...]) -> str | None:
        found = next((c for c in choices if c.lower() == str(value).lower()), None)
        if found is None:
            self.problems.append(f"{label} must be one of: {', '.join(choices)}")
        return found

    def _parts(self, value: Any, label: str, allowed: tuple[str, ...]) -> dict[str, Any]:
        """The long form of a field."""
        value = self._spelling(value, allowed, label)
        for key in value:
            if key not in allowed:
                self.problems.append(f"{label}: unknown field {key}{_suggest(key, allowed)}")
        parts = {k: v for k, v in value.items() if k in allowed and not _unknown(v)}
        if not value:
            self.problems.append(f"{label} is empty")
        return parts

    def _cable(self, value: Any, label: str) -> Cable | None:
        if isinstance(value, dict):
            parts = self._parts(value, label, ("live", "cpc", "neutral", "length", "ring"))
        else:
            match = _CABLE.fullmatch(value.strip()) if isinstance(value, str) else None
            if not match or not any(match.groups()):
                self.problems.append(f"{label} should look like 2.5/1.5, 25 m, not {value}")
                return None
            parts = {k: _plain(float(v)) for k, v in match.groupdict().items() if v and k != "shape"}
            if match["shape"]:
                parts["ring"] = match["shape"].lower() == "ring"
        read: dict[str, Any] = {}
        for key, part in parts.items():
            if key == "ring":
                read[key] = self._flag(part, f"{label}.ring")
            elif (number := self._number(part, f"{label}.{key}")) is not None:
                if key != "length" and number not in SIZES:
                    sizes = ", ".join(map(str, SIZES))
                    self.problems.append(f"{label}: unknown size {number} mm² (use {sizes})")
                read[key] = number
        return Cable(**read)

    def _breaker(self, value: Any, label: str) -> Breaker | None:
        if not isinstance(value, dict):
            text = "" if isinstance(value, bool) else str(value).strip()
            match = _BREAKER.fullmatch(text)
            if not match:
                self.problems.append(f"{label} should look like B32, not {value}")
                return None
            value = {"type": match["type"] or None, "rating": _plain(float(match["rating"]))}
        parts = self._parts(value, label, ("type", "rating", "device", "rcd_ma", "max_zs"))
        read: dict[str, Any] = {}
        for key, part in parts.items():
            if key == "type":
                read[key] = self._choice(part, f"{label}.type", ("B", "C", "D"))
            elif key == "device":
                read[key] = str(part)
            else:
                read[key] = self._number(part, f"{label}.{key}")
        return Breaker(**read)

    def _tests(self, value: Any, label: str) -> tuple[Test, ...] | None:
        if not isinstance(value, list):
            self.problems.append(f"{label} must be a list, with - before each test")
            return None
        found = []
        for entry in value:
            if not isinstance(entry, dict) or "zs" not in entry:
                self.problems.append(f"{label}: each test needs zs, such as {{ date: 2026-05-01, zs: 0.86 }}")
                continue
            parts = self._parts(entry, label, ("date", "zs"))
            zs = self._number(parts.get("zs"), f"{label}.zs")
            when = parts.get("date")
            if when is not None:
                try:
                    when = date.fromisoformat(str(when)[:10] if isinstance(when, date) else str(when)).isoformat()
                except ValueError:
                    self.problems.append(f"{label}.date should look like 2026-05-01, not {when}")
                    continue
            if zs is not None:
                found.append(Test(zs, when))
        return tuple(found)

    def _sensors(self, value: Any, label: str) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            self.problems.append(f"{label} must have a name and entity on each line")
            return None
        parts = self._parts(value, label, _SENSORS)
        read: dict[str, Any] = {}
        for key, part in parts.items():
            if key in ("invert", "voltage_trusted"):
                read[key] = self._flag(part, f"{label}.{key}")
            elif key == "voltage_offset":
                if isinstance(part, bool) or not isinstance(part, (int, float)) or not isfinite(part):
                    self.problems.append(f"{label}.voltage_offset must be a number of volts")
                read[key] = part
            elif key in _SENSOR_NUMBERS:
                number = self._number(part, f"{label}.{key}")
                low, high = SENSOR_LIMITS[key]
                if number is not None and not low <= number <= high:
                    self.problems.append(f"{label}.{key} must be from {low} to {high}")
                read[key] = number
            else:
                entities = part if isinstance(part, list) and key in _SENSOR_LISTS else [part]
                if not entities or not all(isinstance(e, str) and _ENTITY.fullmatch(e) for e in entities):
                    self.problems.append(f"{label}.{key} must be an entity, such as sensor.kitchen_{key}")
                read[key] = part
        for key in ("voltage_offset", "voltage_trusted"):
            if read.get(key) is not None and "voltage" not in read:
                self.problems.append(f"{label}.{key} needs a voltage sensor")
        if "invert" in read and not any(key in read for key in _FLOWS):
            self.problems.append(f"{label}.invert needs a power or current sensor")
        return read


# Writing


def write(installation: Installation, *, sensors: bool = False) -> dict[str, Any]:
    """The nested form, using the short styles. Leaves sensors out unless asked."""
    children: dict[str | None, list[Item]] = {}
    for item in installation.items:
        children.setdefault(item.parent, []).append(item)

    def nested(item: Item) -> dict[str, Any]:
        written = _write_item(item, sensors)
        if item.id in children:
            written["connected"] = [nested(child) for child in children[item.id]]
        return written

    return {
        "format": FORMAT,
        "voltage": installation.voltage,
        "temperature_factor": installation.temperature_factor,
        **nested(installation.root),
    }


def _write_item(item: Item, sensors: bool) -> dict[str, Any]:
    out: dict[str, Any] = {item.kind: item.name, "id": item.id}
    if item.breaker:
        out["breaker"] = _write_breaker(item.breaker)
    if item.cable:
        out["cable"] = _write_cable(item.cable)
    for key in ("r1_r2", "ze", "earthing", "load", "supply", "backup", "lighting", "single_load", "estimate", "notes"):
        if (value := getattr(item, key)) is not None:
            out[key] = value
    if item.tests:
        out["tests"] = [_given(test, ("date", "zs")) for test in item.tests]
    if sensors and item.sensors:
        out["sensors"] = dict(item.sensors)
    return out


def _write_cable(cable: Cable) -> str | dict[str, Any]:
    sizes = cable.live is not None and cable.cpc is not None
    if cable.neutral is not None or (cable.live is None and cable.cpc is not None):
        return _given(cable, ("live", "neutral", "cpc", "length", "ring"))
    parts = [f"{_plain(cable.live)}/{_plain(cable.cpc)}"] if sizes else []
    parts += [f"{_plain(cable.live)} mm²"] if cable.live is not None and not sizes else []
    parts += [f"{_plain(cable.length)} m"] if cable.length else []
    return " ".join(({True: ["ring"], False: ["radial"]}.get(cable.ring, [])) + [", ".join(parts)]).strip()


def _write_breaker(breaker: Breaker) -> str | dict[str, Any]:
    keys = ("type", "rating", "device", "rcd_ma", "max_zs")
    given = _given(breaker, keys)
    if set(given) == {"type", "rating"}:
        return f"{breaker.type}{_plain(breaker.rating)}"
    if set(given) == {"rating"}:
        return f"{_plain(breaker.rating)} A"
    return given


def _given(value: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: found for key in keys if (found := getattr(value, key)) is not None}


def _unknown(value: Any) -> bool:
    """Nothing entered, or marked as not known."""
    return value is None or (isinstance(value, str) and value.strip().lower() in _UNKNOWN)


def _close(key: Any, known: tuple[str, ...]) -> str | None:
    plain = str(key).strip().lower().replace(" ", "_").replace("-", "_")
    return next(iter(get_close_matches(plain, known, n=1, cutoff=0.75)), None)


def _suggest(key: Any, known: tuple[str, ...]) -> str:
    match = _close(key, known)
    return f". Did you mean {match}?" if match else ""


def _plain(number: float | None) -> float | None:
    """25 rather than 25.0."""
    return int(number) if number is not None and number == int(number) else number


def to_yaml(data: dict[str, Any]) -> str:
    """Text for a person to read, keep or change."""
    import yaml

    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
