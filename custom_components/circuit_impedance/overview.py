"""Describes an installation in words, with every guess marked ≈."""

from __future__ import annotations

import re

from .estimates import Source, Wiring, estimates
from .inference import MOST_ZE, QUOTED_ZE, Findings, Value, infer
from .installation import KINDS, Installation, Item, _write_breaker, _write_cable
from .reference import LIST_URL, cite


def escape(text: str) -> str:
    """Keeps names from being read as Markdown or HTML."""
    return re.sub(r"([\\`*_\[\]<>#|~&])", r"\\\1", text)


def _ohms(value: Value, incomplete: bool) -> str:
    if value.guess:
        # A guess can be too high, so this is not the least it can be
        return f"≈ {value.value:.2f} Ω{' plus unknown cables' if incomplete else ''}"
    return f"{'at least ' if incomplete else ''}{value.value:.2f} Ω"


def summary(item: Item, findings: Findings) -> str:
    """One line for an item."""
    parts = [f"**{escape(item.name)}**"]
    if item.breaker:
        breaker = _write_breaker(item.breaker)
        if isinstance(breaker, dict):
            breaker = " ".join(
                str(breaker[key]) + unit
                for key, unit in (("device", ""), ("type", ""), ("rating", " A"))
                if key in breaker
            )
        if breaker:
            parts.append(escape(breaker))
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
            parts.append(f"Ze {item.ze:g} Ω")
        elif ze := findings.inferred.get("ze"):
            parts.append(f"Ze ≈ {ze.value:g} Ω")
    if item.parent and KINDS[item.kind].has_cable and findings.r1_r2 is None:
        parts.append("cable resistance unknown")
    elif findings.zs and item.kind != "grid":
        parts.append(f"Zs {_ohms(findings.zs, bool(findings.missing))}")
    elif findings.added and item.parent and item.kind != "grid" and KINDS[item.kind].has_cable:
        parts.append(f"cables add {_ohms(findings.added, bool(findings.missing))}")
    if findings.tested:
        parts.append(f"tested {findings.tested.value:.2f} Ω")
    return " · ".join(parts)


def overview(installation: Installation) -> str:
    """The whole tree, then any discrepancies in what was entered."""
    found = infer(installation)
    depth: dict[str | None, int] = {None: -1}
    lines, discrepancies = [], []
    for item in installation.items:
        depth[item.id] = depth[item.parent] + 1
        lines.append(f"{'  ' * depth[item.id]}- {summary(item, found[item.id])}")
        discrepancies += [f"- **{escape(item.name)}:** {d}" for d in found[item.id].discrepancies]
    if discrepancies:
        lines += ["", "**Discrepancies in what was entered**", "", *discrepancies]
    supply, *wiring = estimates(installation).items()
    lines += ["", f"**Supply resistance:** {_estimate(supply[1])}", ""]
    if wiring:
        lines += ["**Resistance of the wiring, line and neutral**", ""]
        lines += [f"- **{escape(installation.item(id).name)}:** {_estimate(found)}" for id, found in wiring]
        lines.append("")
    lines += [
        f"The figures behind this come from [published sources]({LIST_URL}), which do not replace BS 7671.",
    ]
    return "\n".join(lines)


def _estimate(found: Source | str) -> str:
    if isinstance(found, str):
        return f"not estimated, because {escape(found)}."
    text = f"estimated from {escape(found.voltage)} and {escape(found.flow)}"
    if isinstance(found, Wiring):
        text += f", compared with {escape(found.upstream)} at {escape(found.upstream_name)}"
        if found.check:
            text += f". Checked against {escape(found.check.entity)}"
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


def details(item: Item, findings: Findings) -> str:
    """Everything worked out about one item, and why."""
    lines = [f"- {text}" for text in explain(findings)]
    if findings.zs and item.kind != "grid":
        line = f"- Calculated Zs (line-earth): {_ohms(findings.zs, bool(findings.missing))}"
        if findings.missing:
            line += f". Cable not known for {escape(', '.join(findings.missing))}"
        lines.append(line)
        if findings.zs.guess:
            lines.append(f"- That rests on a guess: {escape(findings.zs.basis)}")
    lines += [f"- {text}" for text in findings.discrepancies]
    return "\n".join(lines)
