"""Between an item and the values of its form.

The diagram shows these forms, and leaves the rules to this file. No Home
Assistant code belongs here.
"""

from __future__ import annotations

from dataclasses import fields, replace
from typing import Any

from .estimates import single
from .installation import (
    KINDS,
    Breaker,
    Cable,
    Installation,
    InvalidInstallation,
    Item,
    Test,
)

SAME_FORM = (("board", "islanding_switch", "junction"), ("circuit", "spur"), ("plug", "appliance"))
"""Kinds that can be changed into each other."""


def other_kinds(kind: str) -> tuple[str, ...]:
    """What an item of this kind can be changed into, itself included."""
    return next((kinds for kinds in SAME_FORM if kind in kinds), (kind,))


def _choice(value: bool | None) -> str:
    return {None: "usual", True: "yes", False: "no"}[value]


def has_timing(item: Item) -> bool:
    return item.kind == "grid" or item.can_estimate


def form_fields(item: Item) -> dict[str, list[str]]:
    """The fields that apply to an item, by section. Those in none are under ""."""
    kind, is_root = KINDS[item.kind], item.parent is None
    is_circuit = item.kind in ("circuit", "spur")
    found: dict[str, list[str]] = {"": ["name"]}
    if len(other_kinds(item.kind)) > 1:
        found[""].append("kind")
    if not is_root:
        found[""].append("connected_to")
    if is_circuit:
        found[""].append("lighting")
    if item.kind == "circuit":
        found[""].append("single_load")
    if item.can_estimate:
        found[""].append("estimate")
    found[""].append("notes")
    if not is_root and kind.has_cable:
        shape = ["shape"] if item.kind == "circuit" else []
        found["cable"] = [*shape, "live", "cpc", "length", "neutral", "r1_r2"]
        found["breaker"] = ["type", "rating", "device", "rcd_ma", "max_zs"]
    if kind.supply or item.kind == "circuit":
        own = ["earthing"] if item.kind == "grid" else ["backup", "supply", "load"]
        found["supply"] = ["ze", *own]
    if kind.passes or is_circuit:
        found["test"] = ["date", "zs"]
    found["sensors"] = [] if is_root else ["power", "current", "invert"]
    found["sensors"] += ["voltage", "voltage_offset", "voltage_trusted"]
    if item.kind in ("grid", "islanding_switch"):
        found["sensors"].append("grid_status")
    if has_timing(item):
        found["sensors"] += ["update_interval", "min_step"]
    return found


def shown_values(item: Item) -> dict[str, Any]:
    cable, breaker = item.cable or Cable(), item.breaker or Breaker()
    test = item.latest_test

    def size(value: float | None) -> str | None:
        return None if value is None else f"{value:g}"

    values: dict[str, Any] = {
        "name": item.name,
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


def changed(item: Item, form: dict[str, Any]) -> Item:
    """The item with what was entered. Anything not on the form stays."""
    new: dict[str, Any] = {"name": form["name"], "notes": form.get("notes")}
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
        shown = ("power", "current", "invert", "voltage", "voltage_offset", "voltage_trusted", "grid_status")
        if has_timing(item):
            shown += ("update_interval", "min_step")
        sensors = {k: v for k, v in item.sensors.items() if k not in shown}
        for key in shown:
            value = entered.get(key)
            if isinstance(value, list):
                value = value[0] if len(value) == 1 else value or None
            elif isinstance(value, float):
                value = _tidy(value)
            # A correction of 0 V is none
            if value is not None and value is not False and (key, value) != ("voltage_offset", 0):
                sensors[key] = value
        before = item.sensors.get("voltage")
        if sensors.get("voltage") != (single(before) or before):
            # They belong to one particular sensor, unless just entered for the new one
            for key in ("voltage_offset", "voltage_trusted"):
                if sensors.get(key) == item.sensors.get(key):
                    sensors.pop(key, None)
        new["sensors"] = sensors
    return replace(item, **new)


def _tidy(value: Any) -> float | None:
    """A number from a form: 25 rather than 25.0, and sizes from text."""
    if value is None:
        return None
    number = float(value)
    return int(number) if number == int(number) else number


def check_place(home: Installation, item: Item, form: dict[str, Any]) -> None:
    """Refuses a kind or place that the form does not offer.

    The diagram only offers valid ones, but the command accepts anything.
    """
    problems = []
    if form.get("kind", item.kind) not in other_kinds(item.kind):
        problems.append(f"{item.name}: it cannot become {form['kind']}")
    to = form.get("connected_to", item.parent)
    if to != item.parent:
        below = {i.id for i in home.below(item.id)}
        place = next((i for i in home.items if i.id == to and to not in below), None)
        if item.parent is None or place is None or not KINDS[place.kind].connects:
            problems.append(f"{item.name}: it cannot be connected there")
    if problems:
        raise InvalidInstallation(problems)
