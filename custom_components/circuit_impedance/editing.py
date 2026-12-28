"""Changes to an installation: importing, connecting and removing items.

Each function returns a new, checked installation or raises
InvalidInstallation. No Home Assistant code belongs here.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any

from .installation import FORMAT, KINDS, Installation, InvalidInstallation, Item, check, read, write

_TOP = ("format", "voltage", "temperature_factor")


@dataclass
class Changes:
    """What an import would do, by name."""

    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


def starter() -> Installation:
    return read({"board": "Consumer unit", "connected": [{"grid": "Grid"}]})


def merge(current: Installation, new: Installation) -> Installation:
    """Replaces an installation, keeping ids and sensors of the same items.

    An item without an id is the same as an old one only if its kind, name and
    place all match, and nothing else there does. Otherwise it is a new item,
    so that it never takes over the history of another circuit.
    """
    given = {item.id for item in new.items if not item.new_id}
    taken = given | {item.id for item in current.items}
    ids: dict[str | None, str | None] = {None: None}
    old = {item.id: item for item in current.items}

    def place(item: Item, parent: str | None) -> tuple[str, str, str | None]:
        return item.kind, item.name.casefold(), parent

    for item in new.items:
        id = item.id
        if item.new_id:
            here = place(item, ids[item.parent])
            matches = [i.id for i in current.items if place(i, i.parent) == here]
            twins = [i for i in new.items if place(i, i.parent) == place(item, item.parent)]
            if len(matches) == 1 and len(twins) == 1 and matches[0] not in given:
                id = matches[0]
            else:
                base, number = id, 2
                while id in taken:
                    id, number = f"{base}_{number}", number + 1
        taken.add(id)
        ids[item.id] = id

    items = []
    for item in new.items:
        before = old.get(ids[item.id])
        sensors = item.sensors or (before.sensors if before and before.kind == item.kind else {})
        items.append(replace(item, id=ids[item.id], parent=ids[item.parent], sensors=sensors))
    return check(replace(new, items=tuple(items)))


def changes(current: Installation | None, new: Installation) -> Changes:
    old = {item.id: item for item in current.items} if current else {}
    result = Changes(removed=[i.name for i in old.values() if i.id not in {n.id for n in new.items}])
    for item in new.items:
        if item.id not in old:
            result.added.append(item.name)
        elif item != old[item.id]:
            result.changed.append(item.name)
    return result


def insert(
    current: Installation, target: str, data: Any, fixes: list[str] | None = None
) -> Installation:
    """Connects part of an installation, in the nested form, to an item."""
    whole = write(current, sensors=True)
    parts = deepcopy(data if isinstance(data, list) else [data])
    used = {item.id for item in current.items}
    seen: set[int] = set()

    def without_used_ids(part: Any) -> None:
        # Shared parts are visited once, so a file cannot make this run on
        if not isinstance(part, dict) or id(part) in seen:
            return
        seen.add(id(part))
        if part.get("id") in used:
            del part["id"]
        children = part.get("connected")
        for child in children if isinstance(children, list) else ():
            without_used_ids(child)

    for part in parts:
        without_used_ids(part)
        if isinstance(part, dict):
            version = part.get("format", FORMAT)
            if type(version) is not int or not 1 <= version <= FORMAT:
                raise InvalidInstallation([f"This file uses format {version}, but only {FORMAT} is known"])
            for key in _TOP:
                part.pop(key, None)

    def find(item: dict[str, Any]) -> dict[str, Any] | None:
        if item["id"] == target:
            return item
        return next((f for child in item.get("connected", ()) if (f := find(child))), None)

    place = find(whole)
    assert place is not None
    place["connected"] = [*place.get("connected", ()), *parts]
    return read(whole, fixes)


def extract(installation: Installation, id: str, *, sensors: bool = False) -> dict[str, Any]:
    """An item and everything connected through it, in the nested form."""
    if id == installation.root.id:
        return write(installation, sensors=sensors)
    top, *rest = installation.below(id)
    # Settings that came from above are written in, so the meaning stays
    top = replace(
        top,
        parent=None,
        breaker=installation.breaker(id) if KINDS[top.kind].has_cable else None,
        lighting=(installation.lighting(id) or None) if top.kind in ("circuit", "spur") else None,
    )
    nested = write(Installation((top, *rest)), sensors=sensors)
    return {key: value for key, value in nested.items() if key not in _TOP[1:]}


def with_own_sensors(whole: Installation, new: Installation) -> set[str]:
    """Ids in a merged installation of the items whose sensors came from the file."""
    # Merging can change ids, but not the order
    pairs = zip(whole.items, new.items, strict=True)
    return {merged.id for merged, item in pairs if item.sensors}


def put(installation: Installation, item: Item) -> Installation:
    """Adds an item, or replaces the one with the same id."""
    items = [item if i.id == item.id else i for i in installation.items]
    if item not in items:
        items.append(item)
    return check(replace(installation, items=tuple(items)))


def remove(installation: Installation, id: str, *, with_connected: bool) -> Installation:
    """Removes an item. What was connected to it moves up unless it goes too."""
    item = installation.item(id)
    if item.parent is None:
        raise InvalidInstallation([f"{item.name}: the first item cannot be removed"])
    gone = {i.id for i in installation.below(id)} if with_connected else {id}
    items = tuple(
        replace(i, parent=item.parent) if i.parent == id else i
        for i in installation.items
        if i.id not in gone
    )
    return check(replace(installation, items=items))
