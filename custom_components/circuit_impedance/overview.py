"""Describes an installation in words, with every guess marked ≈."""

from __future__ import annotations

import re

from .inference import Findings, Value, infer
from .installation import Installation, Item, _write_breaker, _write_cable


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
    if item.parent and item.kind != "plug" and findings.r1_r2 is None:
        parts.append("cable resistance unknown")
    elif findings.zs and item.kind != "grid":
        parts.append(f"Zs {_ohms(findings.zs, bool(findings.missing))}")
    elif findings.added and item.parent and item.kind not in ("plug", "grid"):
        parts.append(f"cables add {_ohms(findings.added, bool(findings.missing))}")
    if findings.tested:
        parts.append(f"tested {findings.tested.value:.2f} Ω")
    return " · ".join(parts)


def overview(installation: Installation) -> str:
    """The whole tree."""
    found = infer(installation)
    depth: dict[str | None, int] = {None: -1}
    lines = []
    for item in installation.items:
        depth[item.id] = depth[item.parent] + 1
        lines.append(f"{'  ' * depth[item.id]}- {summary(item, found[item.id])}")
    return "\n".join(lines)


def details(item: Item, findings: Findings) -> str:
    """Everything worked out about one item, and why."""
    labels = {
        "live": ("Line size", "{:g} mm²"),
        "cpc": ("Earth size", "{:g} mm²"),
        "length": ("Length", "{:.0f} m"),
    }
    lines = [
        f"- {labels[key][0]} ≈ {labels[key][1].format(value.value)}: {value.basis}"
        for key, value in findings.inferred.items()
    ]
    if findings.zs and item.kind != "grid":
        line = f"- Calculated Zs: {_ohms(findings.zs, bool(findings.missing))}"
        if findings.missing:
            line += f". Cable not known for {escape(', '.join(findings.missing))}"
        lines.append(line)
        if findings.zs.guess:
            lines.append(f"- That rests on a guess: {escape(findings.zs.basis)}")
    lines += [f"- {text}" for text in findings.notes]
    return "\n".join(lines)
