"""Runs the resistance estimator on history exported from Home Assistant.

    python3 dev/trial.py ~/history.csv \\
        --current sensor.plug_power:W --voltage sensor.plug_voltage \\
        --upstream sensor.incomer_voltage --report-within 10

The CSV comes from History > Download data. See docs/sensors.md. Exports are
real house data, so files inside this public repo are refused.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "custom_components/circuit_impedance"))

from estimator import (  # noqa: E402
    BREAKER, CURRENT, GRID, UPSTREAM, VOLTAGE, Estimator, Settings,
)

UNITS = {"A": (1, False), "mA": (0.001, False), "W": (1, True), "kW": (1000, True)}
STATES = {"on": 1.0, "off": 0.0}
COLUMNS = {"entity_id", "state", "last_changed"}


def parse_flow(text: str) -> tuple[str, float, bool]:
    """Reads ENTITY:UNIT as the entity, its scale and whether it is power."""
    entity, _, unit = text.partition(":")
    sign = -1 if unit.startswith("-") else 1
    if unit.removeprefix("-") not in UNITS:
        raise argparse.ArgumentTypeError(
            f"{text}: add the unit, such as {entity}:W. Use A, mA, W or kW, or -W to reverse the sign"
        )
    scale, watts = UNITS[unit.removeprefix("-")]
    return entity, sign * scale, watts


def read_history(paths: list[Path]) -> dict[str, list[tuple[float, float | None]]]:
    """Readings by entity, in time order. None where a state is not a number."""
    found: dict[str, dict[float, float | None]] = defaultdict(dict)
    for path in paths:
        if path.resolve().is_relative_to(ROOT):
            raise ValueError(f"{path} is inside the repo. Move it out: exports are real house data")
        with path.open(newline="", encoding="utf-8-sig") as file:
            rows = csv.DictReader(file)
            if not COLUMNS <= set(rows.fieldnames or ()):
                raise ValueError(f"{path} needs the columns {', '.join(sorted(COLUMNS))}")
            for row in rows:
                time = datetime.fromisoformat(row["last_changed"]).timestamp()
                found[row["entity_id"]][time] = _number(row["state"])
    return {entity: sorted(readings.items()) for entity, readings in found.items()}


def _number(state: str) -> float | None:
    if state in STATES:
        return STATES[state]
    try:
        return float(state)
    except ValueError:
        return None


def run(history, signals, settings: Settings) -> Estimator:
    """Feeds the estimator. `signals` maps each name to (entity, scale, watts)."""
    missing = [entity for entity, _, _ in signals.values() if entity not in history]
    if missing:
        raise ValueError(f"not in the export: {', '.join(missing)}")
    builtin = {CURRENT, VOLTAGE, UPSTREAM, BREAKER, GRID}
    estimator = Estimator(
        settings,
        upstream=UPSTREAM in signals,
        breaker=BREAKER in signals,
        grid=GRID in signals,
        sources=[name for name in signals if name not in builtin],
        watts=[name for name, (_, _, watts) in signals.items() if watts],
    )
    merged = [
        (time, name, None if value is None else value * scale)
        for name, (entity, scale, _) in signals.items()
        for time, value in history[entity]
    ]
    for time, name, value in sorted(merged, key=lambda reading: reading[0]):
        estimator.add(name, time, value)
    return estimator


def describe(readings: list[tuple[float, float | None]]) -> str:
    """How often a sensor reports and the smallest change it shows."""
    gaps = [b[0] - a[0] for a, b in zip(readings, readings[1:])]
    changes = [
        abs(b[1] - a[1]) for a, b in zip(readings, readings[1:])
        if a[1] is not None and b[1] is not None and abs(b[1] - a[1]) > 1e-6
    ]
    text = f"{len(readings)} readings"
    if gaps:
        text += f", typically {median(gaps):.1f} s apart"
    if changes:
        text += f", smallest change {min(changes):.3g}"
    unusable = sum(value is None for _, value in readings)
    return text + (f", {unusable} unavailable" if unusable else "")


def report(history, signals, estimator: Estimator) -> str:
    result = estimator.estimate()
    lines = ["Sensors"]
    lines += [f"  {name}: {describe(history[entity])}" for name, (entity, _, _) in signals.items()]
    lines += ["", f"Accepted steps: {result.steps}"]
    lines += [
        f"  rejected, {reason}: {count}"
        for reason, count in sorted(result.rejected.items(), key=lambda item: -item[1])
    ]
    days = defaultdict(list)
    for step in estimator.steps:
        days[datetime.fromtimestamp(step.time).date()].append(step.resistance)
    if days:
        lines += ["", "Median by day, ohms"]
        lines += [f"  {day}: {median(v):.3f} from {len(v)}" for day, v in sorted(days.items())]
    lines.append("")
    if result.resistance is not None:
        lines.append(f"Line-neutral resistance: {result.resistance:.3f} ohms, "
                     f"standard error about {result.error:.3f}, from all accepted steps")
        if result.proportional is False:
            lines.append("Small and large steps disagree, so something besides resistance is involved.")
    elif result.reversed:
        lines.append("Resistance unknown: voltage rises with current. Check the sign, such as :-W.")
    elif result.too_coarse:
        lines.append("Resistance unknown: the voltage changes are too small for this meter.")
    elif result.steps < estimator.settings.min_steps:
        lines.append(f"Resistance unknown: at least {estimator.settings.min_steps} steps are needed.")
    else:
        lines.append("Resistance unknown: a voltage sensor ended unavailable.")
    lines.append("This is an estimate. It is not Zs and does not replace inspection and testing.")
    return "\n".join(lines)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Estimate line-neutral resistance from exported history.",
        epilog="Write currents as ENTITY:UNIT, with A, mA, W or kW. Put - before the unit to reverse the sign.",
    )
    parser.add_argument("files", nargs="+", type=Path, help="CSV files from History > Download data")
    parser.add_argument("--current", required=True, type=parse_flow, metavar="ENTITY:UNIT",
                        help="the plug's own current, or grid current with import positive")
    parser.add_argument("--voltage", required=True, metavar="ENTITY",
                        help="voltage at the plug, or at the incomer")
    parser.add_argument("--upstream", metavar="ENTITY",
                        help="voltage at the consumer unit. Leave out when measuring the incomer")
    parser.add_argument("--breaker", type=parse_flow, metavar="ENTITY:UNIT", help="current at the breaker")
    parser.add_argument("--grid", metavar="ENTITY", help="on while the grid is connected")
    parser.add_argument("--source", type=parse_flow, action="append", default=[], metavar="ENTITY:UNIT",
                        help="battery or inverter current, positive into the house. Can be repeated")
    parser.add_argument("--report-within", type=float, metavar="SECONDS",
                        help="longest the voltage sensors take to report a change. History leaves out "
                             "repeated values, so steps are rejected as not_aligned without this")
    parser.add_argument("--min-step", type=float, default=Settings.min_step, metavar="AMPS",
                        help="smallest step to use (default: %(default)s)")
    parser.add_argument("--guard", type=float, default=Settings.guard, metavar="SECONDS",
                        help="time ignored on each side of a step, for late readings (default: %(default)s)")
    parser.add_argument("--window", type=float, default=Settings.window, metavar="SECONDS",
                        help="time measured before and after a step (default: %(default)s)")
    options = parser.parse_args(arguments)

    signals = {CURRENT: options.current, VOLTAGE: (options.voltage, 1, False)}
    if options.upstream:
        signals[UPSTREAM] = (options.upstream, 1, False)
    if options.breaker:
        signals[BREAKER] = options.breaker
    if options.grid:
        signals[GRID] = (options.grid, 1, False)
    for number, source in enumerate(options.source, 1):
        signals[f"source {number}"] = source
    try:
        # Keep every step, so that the spread over the whole export can be seen
        settings = Settings(min_step=options.min_step, report_within=options.report_within,
                            guard=options.guard, window=options.window,
                            use_steps=1_000_000, keep_steps=1_000_000)
        history = read_history(options.files)
        print(report(history, signals, run(history, signals, settings)))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
