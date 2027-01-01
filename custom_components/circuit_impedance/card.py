"""Turns an installation into what the card draws, with every guess marked.

The card builds its tree from the grid outwards, and shares its field names
with the card's own options. No Home Assistant code belongs here.
"""

from __future__ import annotations

from typing import Any

from .estimates import grid_of, grid_status
from .inference import Findings, Live, infer, might_be_ring
from .installation import KINDS, Breaker, Cable, Installation, Item, _plain, _write_cable
from .overview import explain

_SENSORS = ("power", "current", "voltage", "voltage_offset", "invert")
_SOURCES = ("battery", "solar", "generator")


def card_config(home: Installation, live: Live | None = None) -> dict[str, Any]:
    return _Card(home, live).config()


class _Card:
    def __init__(self, home: Installation, live: Live | None) -> None:
        self.home = home
        self.found = infer(home, live)
        self.grid = grid_of(home)
        self.switch = next((i for i in home.items if i.kind == "islanding_switch"), None)

    def config(self) -> dict[str, Any]:
        items = [item for item in self.home.items if item is not self.grid]
        config: dict[str, Any] = {
            "temperature_factor": self.home.temperature_factor,
            "supply": self._supply(),
            "nodes": [self._node(item) for item in items if not self._is_source(item)],
            "sources": [self._source(item) for item in items if self._is_source(item)],
        }
        if self.grid and (status := grid_status(self.home)):
            config["grid_status"] = status
        return config

    def _is_source(self, item: Item) -> bool:
        """The card draws these beside the circuits, with nothing beyond them."""
        return item.kind in _SOURCES or (item.can_supply and not self.home.connected(item.id))

    def _supply(self) -> dict[str, Any]:
        supply: dict[str, Any] = {"voltage": self.home.voltage}
        if self.grid is None:
            return {**supply, "name": "No grid", "off_grid": True}
        supply["name"] = self.grid.name
        findings = self.found[self.grid.id]
        if self.grid.ze is not None:
            supply["ze"] = self.grid.ze
        elif ze := findings.inferred.get("ze"):
            supply |= {"ze": ze.value, "guess": ze.basis}
        supply |= {
            key: self.grid.sensors[key]
            for key in ("power", "current", "invert")
            if self.grid.sensors.get(key)
        }
        return supply | self._words(self.grid)

    def _node(self, item: Item) -> dict[str, Any]:
        node: dict[str, Any] = {"id": item.id, "name": item.name}
        sensors = {key: item.sensors[key] for key in _SENSORS if key in item.sensors}
        # The cable from the grid leads to the first item
        link = item
        if item.parent is None:
            link = self.grid
        else:
            node["parent"] = item.parent
        if item.can_supply and ("power" in sensors or "current" in sensors):
            # Positive is supplying, but the card expects using
            sensors["invert"] = not sensors.get("invert", False)
        node |= sensors
        if link:
            node |= self._link(link)
        # Without this, the card would pass on the breaker of the item before it
        node["protection"] = _protection(link.breaker) if link and link.breaker else None
        if item.parent and not item.breaker and (above := self.home.breaker(item.id)):
            if self.home.item(item.parent).can_supply:
                # The card would pass on that item's breaker, but this one applies
                node["protection"] = _protection(above)
            else:
                del node["protection"]
        if item.lighting is not None:
            node["lighting"] = item.lighting
        if item.kind in ("circuit", "spur"):
            node["own_load"] = True
            if any(i.single_load for i in self.home.items if item in self.home.below(i.id)):
                node["single_load"] = True
        elif item.kind in ("board", "islanding_switch", "junction"):
            node["board"] = item.kind != "junction"
        if item is self.switch:
            node["islanding_switch"] = True
        return node | _place(item) | _test(item) | self._words(item)

    def _source(self, item: Item) -> dict[str, Any]:
        source: dict[str, Any] = {
            "id": item.id,
            "name": item.name,
            "type": item.kind if item.kind in _SOURCES else "other",
            "connects_to": item.parent,
            **{key: item.sensors[key] for key in _SENSORS if key in item.sensors},
        }
        source |= self._link(item) if KINDS[item.kind].has_cable else _place(item)
        if item.breaker and (protection := _protection(item.breaker)):
            source["protection"] = protection
        # Solar cannot keep a house supplied alone, so Zs never comes from it
        if item.kind != "solar" and self.home.runs_without_grid(item.id):
            whole = self.grid is None or self.switch is self.home.root
            source["backup"] = "all" if whole else [self.switch.id]
            if item.ze is None:
                source["ze_unknown"] = True
        if item.ze is not None:
            source["ze"] = item.ze
        return source | _test(item) | self._words(item)

    def _link(self, item: Item) -> dict[str, Any]:
        """The cable of an item, completed with guesses where there are any."""
        findings, cable = self.found[item.id], item.cable or Cable()
        if not KINDS[item.kind].has_cable:
            return {}
        inferred = [key for key in ("live", "cpc", "length") if key in findings.inferred]
        full = {
            key: findings.inferred[key].value if key in inferred else getattr(cable, key)
            for key in ("live", "cpc", "length")
        }
        link: dict[str, Any] = {}
        if None not in full.values():
            link["cable"] = {key: _plain(value) for key, value in full.items()}
            if cable.neutral is not None:
                link["cable"]["neutral"] = _plain(cable.neutral)
            if cable.ring:
                link["cable"]["ring"] = True
            if might_be_ring(item):
                inferred.append("ring")
            if inferred:
                link["inferred"] = inferred
            if any(findings.inferred[key].live for key in inferred if key != "ring"):
                link["from_live"] = True
        else:
            if item.cable and isinstance(known := _write_cable(cable), str):
                link["known"] = known
            if cable.ring:
                link["ring"] = True
            if cable.live is not None:
                link["size"] = _plain(cable.live)
        own = findings.r1_r2
        if own is None:
            return {**link, "missing": True}
        if "cable" not in link or item.r1_r2 is not None or {"live", "cpc"} <= set(inferred):
            link["r1_r2"] = own.value
        if own.guess:
            link["guess"] = own.basis
        return link

    def _words(self, item: Item) -> dict[str, Any]:
        findings: Findings = self.found[item.id]
        words = {"notes": explain(findings), "discrepancies": findings.discrepancies}
        return {key: value for key, value in words.items() if value}


def _protection(breaker: Breaker) -> dict[str, Any] | None:
    if breaker.rating is None and breaker.max_zs is None:
        return None
    return {
        key: _plain(value) if key == "rating" else value
        for key in ("type", "rating", "max_zs")
        if (value := getattr(breaker, key)) is not None
    }


def _place(item: Item) -> dict[str, Any]:
    """Marks something whose place along its circuit is not known."""
    if KINDS[item.kind].has_cable:
        return {}
    return {"plug": True, **({"appliance": True} if item.kind == "appliance" else {})}


def _test(item: Item) -> dict[str, Any]:
    if not (test := item.latest_test):
        return {}
    return {"measured": {"zs": test.zs, **({"date": test.date} if test.date else {})}}
