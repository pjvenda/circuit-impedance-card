"""Describes an installation in words, with every guess marked ≈.

The page shows these as plain text. Only links are written as Markdown.
"""

from __future__ import annotations

from typing import Any

from .estimates import Source, Wiring, estimates
from .inference import MOST_ZE, QUOTED_ZE, Findings, Live, Value, infer
from .installation import KINDS, Installation, Item, _write_breaker, _write_cable
from .reference import LIST_URL, cite


def _ohms(value: Value, incomplete: bool) -> str:
    if value.guess:
        # A guess can be too high, so this is not the least it can be
        return f"≈ {value.value:.2f} Ω{' plus unknown cables' if incomplete else ''}"
    return f"{'at least ' if incomplete else ''}{value.value:.2f} Ω"


def summary(item: Item, findings: Findings) -> str:
    """One line for an item, without its name."""
    parts = []
    if item.breaker:
        breaker = _write_breaker(item.breaker)
        if isinstance(breaker, dict):
            breaker = " ".join(
                str(breaker[key]) + unit
                for key, unit in (("device", ""), ("type", ""), ("rating", " A"))
                if key in breaker
            )
        if breaker:
            parts.append(breaker)
    elif breaker := findings.inferred.get("breaker"):
        parts.append(f"breaker unknown, perhaps ≈ {breaker.value:g} A")
    if item.cable:
        cable = _write_cable(item.cable)
        if isinstance(cable, dict):
            cable = f"{cable.get('live', '?')}/{cable.get('cpc', '?')}" + (
                f", {cable['length']} m" if "length" in cable else ""
            )
        parts.append(cable)
    live, cpc, length = (findings.inferred.get(key) for key in ("live", "cpc", "length"))
    if live and cpc:
        parts.append(f"≈ {live.value:g}/{cpc.value:g} mm²")
    elif cpc:
        parts.append(f"≈ {cpc.value:g} mm² earth")
    if length:
        parts.append(f"≈ {length.value:.0f} m")
    if item.kind == "grid":
        if item.ze is not None:
            parts.append(f"Ze (L-E) {item.ze:g} Ω")
        elif ze := findings.inferred.get("ze"):
            parts.append(f"Ze (L-E) ≈ {ze.value:g} Ω")
    if item.parent and KINDS[item.kind].has_cable and findings.r1_r2 is None:
        parts.append("cable resistance unknown")
    elif findings.zs and item.kind != "grid":
        parts.append(f"Zs (L-E) {_ohms(findings.zs, bool(findings.missing))}")
    elif findings.added and item.parent and item.kind != "grid" and KINDS[item.kind].has_cable:
        parts.append(f"cables add {_ohms(findings.added, bool(findings.missing))}")
    if findings.tested:
        parts.append(f"tested Zs (L-E) {findings.tested.value:.2f} Ω")
    return " · ".join(parts)


def overview(installation: Installation, live: Live | None = None) -> dict[str, Any]:
    """The whole tree, the discrepancies in what was entered, and the estimates."""
    found = infer(installation, live)
    depth: dict[str | None, int] = {None: -1}
    items, discrepancies = [], []
    for item in installation.items:
        depth[item.id] = depth[item.parent] + 1
        items.append(
            {"name": item.name, "depth": depth[item.id], "text": summary(item, found[item.id])}
        )
        discrepancies += [{"name": item.name, "text": d} for d in found[item.id].discrepancies]
    return {
        "items": items,
        "discrepancies": discrepancies,
        "estimates": [
            {
                "id": id,
                "name": installation.item(id).name if id else "Supply",
                "text": _estimate(estimate),
            }
            for id, estimate in estimates(installation).items()
        ],
        "source": f"The figures behind this come from [published sources]({LIST_URL}), "
        "which do not replace BS 7671.",
    }


def _estimate(found: Source | str) -> str:
    if isinstance(found, str):
        return f"Not estimated, because {found}."
    text = f"Estimated from {found.voltage} and {found.flow}"
    if isinstance(found, Wiring):
        text += f", compared with {found.upstream} at {found.upstream_name}"
        if found.check:
            text += f". Checked against {found.check.entity}"
        if found.at_least:
            text += (
                ". The meter shows when a load switches, but not where, so the result is the least that the "
                "resistance can be. It can be far too low if few loads are at or beyond this plug"
            )
    return f"{text}."


def explain(findings: Findings) -> list[str]:
    """What was guessed about one item and why, then what is not known."""
    topics = {
        "live": "twin_and_earth",
        "cpc": "twin_and_earth",
        "length": "copper_resistance",
        "breaker": "common_socket_breakers",
        "ze": "ze_by_earthing",
    }

    def topic_of(key: str, value: Value) -> str:
        if key == "live" and value.live:
            return "copper_resistance"
        special = {MOST_ZE: "ze_existing_supplies", QUOTED_ZE["TN-C-S"]: "ze_tn_c_s"}
        return special.get(value.value, topics[key]) if key == "ze" else topics[key]

    labels = {
        "live": ("Line size", "{:g} mm²"),
        "cpc": ("Earth size", "{:g} mm²"),
        "length": ("Length", "{:.0f} m"),
        "breaker": ("Breaker", "{:g} A"),
        "ze": ("Ze", "{:g} Ω"),
    }
    return [
        f"{labels[key][0]} ≈ {labels[key][1].format(value.value)}: {value.basis}. Source: {cite(topic_of(key, value))}"
        for key, value in findings.inferred.items()
    ] + findings.notes


def calculated(item: Item, findings: Findings) -> list[str]:
    """What the calculated Zs of an item is, and what it leaves out or rests on."""
    if not findings.zs or item.kind == "grid":
        return []
    text = f"Calculated Zs (line-earth): {_ohms(findings.zs, bool(findings.missing))}"
    if findings.missing:
        text += f". Cable not known for {', '.join(findings.missing)}"
    return [text, *([f"That rests on a guess: {findings.zs.basis}"] if findings.zs.guess else [])]
