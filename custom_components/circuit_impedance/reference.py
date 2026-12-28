"""The library of published figures in reference.json, and where each came from.

No Home Assistant code belongs here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LIBRARY: dict[str, Any] = json.loads(
    Path(__file__).with_name("reference.json").read_text(encoding="utf-8")
)
LIST_URL = "https://github.com/pjvenda/circuit-impedance-card/blob/main/docs/reference.md"

STATUSES = {
    "published": "Stated by the source",
    "derived": "Calculated from figures stated by the source",
    "superseded": "From a document that has been replaced, so only good enough for a marked guess",
    "partly_published": "Part of it has no published source, as the note says",
}


def values(topic: str) -> dict[str, Any]:
    return LIBRARY["topics"][topic]["values"]


def by_size(table: dict[str, float]) -> dict[float, float]:
    """JSON keys are text, but sizes are numbers."""
    return {float(size): value for size, value in table.items()}


def cite(topic: str) -> str:
    """The sources of a topic as Markdown links."""
    links = []
    for key in LIBRARY["topics"][topic]["sources"]:
        source = LIBRARY["sources"][key]
        year = f", {source['year']}" if "year" in source else ""
        links.append(f"[{source['publisher']}{year}]({source['url']})")
    return " and ".join(links)


def document() -> str:
    """docs/reference.md. Rewrite it with `python3 dev/reference.py`."""
    lines = [
        "# Reference figures",
        "",
        "<!-- Written by dev/reference.py from reference.json. Do not edit by hand. -->",
        "",
        "The published figures that the integration and the card use, and where each came from. "
        "They are kept in `custom_components/circuit_impedance/reference.json`, "
        f"and were collected on {LIBRARY['collected']}.",
        "",
        "> **These sources do not replace BS 7671.** None of the figures has been checked against the "
        "text of the standard. Leave decisions about wiring to a qualified electrician.",
        "",
        "| Status | Meaning |",
        "| --- | --- |",
        *(f"| {name.replace('_', ' ').capitalize()} | {text} |" for name, text in STATUSES.items()),
    ]
    for key, topic in LIBRARY["topics"].items():
        rows = []
        for name, value in topic["values"].items():
            if isinstance(value, dict):
                rows += [(f"{name}, {inner}", v) for inner, v in value.items()]
            else:
                rows.append((name.replace("_", " "), value))
        unit = f" ({topic['unit']})" if "unit" in topic else ""
        lines += [
            "",
            f"## {topic['title']}",
            "",
            f"`{key}` · **{topic['status'].replace('_', ' ').capitalize()}** · {cite(key)}",
            "",
            f"| | Value{unit} |",
            "| --- | --- |",
            *(f"| {n} | {' or '.join(map(str, v)) if isinstance(v, list) else v} |" for n, v in rows),
            "",
            topic["note"],
        ]
    lines += ["", "## Sources", ""]
    for source in LIBRARY["sources"].values():
        year = f", {source['year']}" if "year" in source else ""
        lines.append(f"- {source['publisher']}: [{source['title']}]({source['url']}){year}")
    return "\n".join(lines) + "\n"
