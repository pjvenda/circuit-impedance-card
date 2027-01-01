"""Works out what it can from an incomplete installation.

Nothing here changes the installation. Every value says how it was obtained,
so that a guess is never shown as a fact. Where a value could be one of
several, the choices are described instead of picking one. A guess is never
worded as advice. Discrepancies are pointed out only between entered values,
and what to do about them is left to a qualified electrician. The source of
each figure is in reference.json.

Results are estimates and do not replace inspection and testing.
No Home Assistant code belongs here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from math import log

from .estimates import Wiring, wiring
from .installation import KINDS, Cable, Installation, Item
from .reference import by_size, cite, values

# Published figures, by size in mm². reference.json says where each came from.
COPPER = by_size(values("copper_resistance"))
TWIN_AND_EARTH = by_size(values("twin_and_earth"))

# Standard socket circuits, by line size and whether it is a ring. For guesses
# and comparisons only: not a limit.
COMMON_BREAKER = {
    (size, shape == "ring"): rating
    for shape, table in values("common_socket_breakers").items()
    for size, rating in by_size(table).items()
}

# For guesses only: suppliers do not have to keep to it. TT depends on the earth rod.
QUOTED_ZE = values("ze_by_earthing")
# For when the earthing type is not known
MOST_ZE = values("ze_existing_supplies")["98%"]

# Our own choice: smaller differences between two tests are not used, ohms
MIN_DIFFERENCE = 0.1
# Our own choice: a size must fit this well, and the next one much worse
CLOSE_FIT = 0.07
# Our own choice: a live resistance less certain than this is not used. Three
# standard errors, as a share of what is left for the cable
LIVE_SPREAD = 0.2

Live = Mapping[str, tuple[float, float]]
"""Line-neutral resistance from load steps up to an item, by its id, and its
standard error, in ohms."""


class Source(StrEnum):
    ENTERED = "entered"
    TESTED = "tested"
    CALCULATED = "calculated"
    """From entered values only."""
    ESTIMATED = "estimated"
    """Rests on at least one guess."""


@dataclass(frozen=True)
class Value:
    value: float
    source: Source
    basis: str = ""
    """Why, for an estimate."""
    live: bool = False
    """From the line-neutral resistance that load steps gave."""

    @property
    def guess(self) -> bool:
        return self.source is Source.ESTIMATED


@dataclass
class Findings:
    """What is known about one item."""

    r1_r2: Value | None = None
    """Of its own cable, ohms at 20 °C."""
    added: Value | None = None
    """R1+R2 from the grid to here, ohms at operating temperature."""
    zs: Value | None = None
    """Calculated Zs, ohms at operating temperature. None without a Ze."""
    tested: Value | None = None
    missing: list[str] = field(default_factory=list)
    """Items on the way whose cable is not known. If there are any, `added`
    and `zs` leave them out, and are the least they can be unless guessed."""
    inferred: dict[str, Value] = field(default_factory=dict)
    """ze, length, live, cpc or breaker, when not entered."""
    notes: list[str] = field(default_factory=list)
    """What is not known, and possibilities that cannot be decided between."""
    discrepancies: list[str] = field(default_factory=list)
    """Entered values that do not usually go together."""


def might_be_ring(item: Item) -> bool:
    """Whether nobody has said if a circuit is a ring.

    The breaker and cable size do not settle it.
    """
    return item.kind == "circuit" and (item.cable is None or item.cable.ring is None)


def are_tails(installation: Installation, item: Item) -> bool:
    """The main cables before the first board with circuits."""
    root = installation.root
    return item.kind == "grid" or (
        item.parent == root.id
        and root.kind in ("islanding_switch", "junction")
        and KINDS[item.kind].passes
    )


@dataclass(frozen=True)
class _Measured:
    """What load steps say about one cable."""

    ohms: float
    """Line plus neutral."""
    whole: bool
    """It is measured at the end of the cable, and not part way along it."""
    between: str
    to: str
    """The two ends, in words."""


def _loop_per_metre(cable: Cable) -> float:
    """Line plus neutral at 20 °C, ohms."""
    return (COPPER[cable.live] + COPPER[cable.neutral or cable.live]) / 1000


def infer(installation: Installation, live: Live | None = None) -> dict[str, Findings]:
    """Findings for each item, by id."""
    return _Inference(installation, live or {}).run()


class _Inference:
    def __init__(self, installation: Installation, live: Live) -> None:
        self.home = installation
        self.found = {item.id: Findings() for item in installation.items}
        self.grid = next((i for i in installation.items if i.kind == "grid"), None)
        self.ze = self._supply_impedance()
        self.live = self._live_cables(live)

    def run(self) -> dict[str, Findings]:
        # The root comes first, and every item after what it is connected to
        for item in sorted(self.home.items, key=lambda i: i is not self.grid):
            findings = self.found[item.id]
            if test := item.latest_test:
                findings.tested = Value(test.zs, Source.TESTED, test.date or "")
            if item.parent is not None and KINDS[item.kind].has_cable:
                self._cable(item, findings)
            if self.grid:
                self._total(item, findings)
            if item.kind == "circuit":
                self._breaker(item, findings)
        return self.found

    def _supply_impedance(self) -> Value | None:
        if self.grid is None:
            return None
        if self.grid.ze is not None:
            return Value(self.grid.ze, Source.ENTERED)
        earthing = self.grid.earthing
        self.found[self.grid.id].notes.append(
            "The network operator has to state the maximum Ze and the type of earthing "
            f"in writing on a reasonable request ({cite('ze_statement')})."
        )
        if earthing == "TT":
            self.found[self.grid.id].notes.append(
                "Ze depends on the earth electrode here, so it is not guessed. "
                "Only the resistance added by the cables can be shown."
            )
            return None
        if earthing is None:
            quoted = MOST_ZE
            reason = f"98% of existing UK supplies up to 100 A are said to be below {quoted} Ω"
        else:
            quoted = QUOTED_ZE[earthing]
            reason = f"{quoted} Ω is often quoted as the maximum for {earthing}"
        basis = f"{reason}, but the real value can be lower or higher"
        self.found[self.grid.id].inferred["ze"] = value = Value(quoted, Source.ESTIMATED, basis)
        return value

    # One cable

    def _cable(self, item: Item, findings: Findings) -> None:
        cable = item.cable or Cable()
        measured = self._resistance(item)
        unsure = might_be_ring(item)
        ring = bool(cable.ring)
        live, cpc = cable.live, cable.cpc

        if are_tails(self.home, item) and live is None and measured is None:
            findings.notes.append(
                "The size of the main cables is not known. They are often 16 or 25 mm², "
                f"but can be as small as 10 mm², so no size is assumed. {cite('meter_tails')} "
                "mention the first two."
            )
            return
        if live is None and cpc is None and cable.length and measured:
            if unsure:
                findings.notes.append("Say whether this is a ring or a radial to work out the cable size.")
            elif match := self._size(measured.value, cable.length, ring):
                live, cpc = match
                basis = f"from {measured.basis} and {cable.length:g} m, if it is twin and earth"
                findings.inferred["live"] = Value(live, Source.ESTIMATED, basis)
                findings.inferred["cpc"] = Value(cpc, Source.ESTIMATED, basis)
        elif live is None and cable.length and (size := self._live_size(item, findings)):
            live = size
            if cpc is None:
                cpc = TWIN_AND_EARTH.get(live)
                if cpc is not None:
                    basis = f"the earth size in {live:g} mm² twin and earth, if that is the cable"
                    findings.inferred["cpc"] = Value(cpc, Source.ESTIMATED, basis, live=True)
        elif live is not None and cpc is None and not are_tails(self.home, item):
            if (cpc := TWIN_AND_EARTH.get(live)) is not None:
                basis = f"the earth size in {live:g} mm² twin and earth, if that is the cable"
                findings.inferred["cpc"] = Value(cpc, Source.ESTIMATED, basis)

        if live is not None and cpc is not None and cable.length is None and measured:
            length = measured.value * 1000 / (COPPER[live] + COPPER[cpc])
            sizes = f"{live:g}/{cpc:g} mm² and {measured.basis}"
            if unsure:
                findings.notes.append(
                    f"From {sizes}, the cable is about {length:.0f} m long if this is a radial, "
                    f"or a {length * 4:.0f} m loop if it is a ring."
                )
            else:
                findings.inferred["length"] = Value(
                    length * (4 if ring else 1), Source.ESTIMATED, f"from {sizes}"
                )

        length = cable.length
        if live is not None and length is None and not measured:
            length = self._live_length(item, live, findings)

        if measured:
            findings.r1_r2 = measured
        elif live is not None and cpc is not None and length:
            total = (COPPER[live] + COPPER[cpc]) * length / 1000
            guesses = [value.basis for value in findings.inferred.values()]
            if unsure:
                guesses.append("treating it as a radial, because ring or radial is not entered. A ring would be a quarter of this")
            source = Source.ESTIMATED if guesses else Source.CALCULATED
            findings.r1_r2 = Value(total / 4 if ring else total, source, "; ".join(guesses))

    # From the live line-neutral resistance

    def _live_cables(self, live: Live) -> dict[str, _Measured]:
        """What it says about single cables, by the id of the item each one feeds.

        Only if every other cable on the way was entered and is used up to its
        end. Of several points along one cable, the furthest counts.
        """
        found: dict[str, _Measured] = {}
        for item in self.home.items:
            if item.id not in live:
                continue
            ohms, error = live[item.id]
            source = wiring(self.home, item)
            if not isinstance(source, Wiring) or source.at_least:
                continue
            way = [item, *(self.home.item(each) for each in source.between)]
            cables = [each for each in way if KINDS[each.kind].has_cable]
            if not cables:
                continue
            cable, *others = cables
            known = [self._entered_loop(each) for each in others]
            if None in known:
                continue
            left = ohms - sum(known)
            if left <= 0 or 3 * error > LIVE_SPREAD * left:
                continue
            whole = cable is item or cable.single_load is True
            if cable.id not in found or left > found[cable.id].ohms:
                words = f"between {source.upstream_name} and {source.name}"
                found[cable.id] = _Measured(left, whole, words, source.name)
        return found

    @staticmethod
    def _entered_loop(item: Item) -> float | None:
        """Line plus neutral of a cable that is used up to its end, at 20 °C."""
        cable = item.cable
        if not KINDS[item.kind].passes or not cable or cable.live is None or not cable.length:
            return None
        return _loop_per_metre(cable) * cable.length

    def _live_length(self, item: Item, size: float, findings: Findings) -> float | None:
        if (found := self.live.get(item.id)) is None:
            return None
        cable = item.cable or Cable(live=size)
        length = found.ohms / _loop_per_metre(cable)
        basis = (
            f"from {size:g} mm² and the live line-neutral (L-N) resistance of {found.ohms:.3f} Ω {found.between}. "
            "A warm cable, joints and plug contacts make it come out too long"
        )
        if found.whole and not cable.ring and not might_be_ring(item):
            findings.inferred["length"] = Value(length, Source.ESTIMATED, basis, live=True)
            return length
        radial = f"about {length:.0f} m long"
        if not found.whole:
            radial += f" up to {found.to} and can go on beyond it"
        # Current flows both ways round, so halfway gives the most
        ring = f"a loop of {length * 4:.0f} m or more"
        said = (
            ring if cable.ring
            else radial if cable.ring is False
            else f"{radial} if this is a radial, or {ring} if it is a ring"
        )
        findings.notes.append(f"Perhaps the cable is {said}, {basis}.")
        return None

    def _live_size(self, item: Item, findings: Findings) -> float | None:
        """The size that fits between a cable at 20 °C and one at operating temperature."""
        found, cable = self.live.get(item.id), item.cable
        if found is None or not found.whole or cable is None or cable.ring or cable.neutral:
            return None
        if might_be_ring(item):
            findings.notes.append("Say whether this is a ring or a radial to work out the cable size.")
            return None
        per_metre = found.ohms * 1000 / cable.length / 2
        warmest = max(self.home.temperature_factor, 1 + CLOSE_FIT)
        fits = [
            size for size, cold in COPPER.items()
            if 1 - CLOSE_FIT <= per_metre / cold <= warmest
        ]
        if len(fits) != 1:
            return None
        basis = (
            f"from {cable.length:g} m and the live line-neutral (L-N) resistance of {found.ohms:.3f} Ω {found.between}, "
            "if it is copper and there is no poor connection on the way"
        )
        findings.inferred["live"] = Value(fits[0], Source.ESTIMATED, basis, live=True)
        return fits[0]

    def _resistance(self, item: Item) -> Value | None:
        """R1+R2 without using the cable: entered, or from test results."""
        if item.r1_r2 is not None:
            return Value(item.r1_r2, Source.ENTERED, "R1+R2")
        cable = item.cable or Cable()
        if None not in (cable.live, cable.cpc, cable.length) or not item.latest_test:
            return None
        before = self._cold(item.parent)
        if before is None:
            return None
        difference = item.latest_test.zs - before
        if difference < MIN_DIFFERENCE:
            return None
        return Value(difference, Source.ESTIMATED, "the tested Zs")

    def _cold(self, id: str) -> float | None:
        """Zs at 20 °C, from a test or entered values. Never from a guess."""
        item = self.home.item(id)
        if item.latest_test:
            return item.latest_test.zs
        if item.parent is None:
            if self.ze is None or self.ze.guess:
                return None
            tails = self.found[self.grid.id].r1_r2
            # Unknown tails add little next to MIN_DIFFERENCE
            return self.ze.value + (tails.value if tails and not tails.guess else 0)
        own, before = self.found[id].r1_r2, self._cold(item.parent)
        return None if own is None or own.guess or before is None else before + own.value

    @staticmethod
    def _size(resistance: float, length: float, ring: bool) -> tuple[float, float] | None:
        """The twin and earth size that fits, if only one does."""
        per_metre = resistance * 1000 / length * (4 if ring else 1)
        fits = sorted(
            (abs(log(per_metre / (COPPER[live] + COPPER[cpc]))), live, cpc)
            for live, cpc in TWIN_AND_EARTH.items()
        )
        best, second = fits[0], fits[1]
        if best[0] > CLOSE_FIT or second[0] < 3 * best[0]:
            return None
        return best[1], best[2]

    # The whole path

    def _total(self, item: Item, findings: Findings) -> None:
        own = findings.r1_r2
        if item is self.grid or item.parent is None:
            before = 0.0 if item is self.grid else self._hot(self.grid)
            missing = [] if item is self.grid else list(self.found[self.grid.id].missing)
            guesses = [] if item is self.grid else self._guesses(self.grid)
        else:
            above = self.home.item(item.parent)
            before, missing = self._hot(above), list(self.found[above.id].missing)
            guesses = self._guesses(above)
        if item.parent is not None and KINDS[item.kind].has_cable:
            if own is None:
                missing.append(item.name)
            else:
                before += own.value * self.home.temperature_factor
                if own.guess:
                    guesses.append(f"{item.name}: {own.basis}")
        findings.missing = missing
        source = Source.ESTIMATED if guesses else Source.CALCULATED
        findings.added = Value(before, source, "; ".join(guesses))
        # Where a plug or appliance sits along its circuit is not known
        if self.ze is None or not KINDS[item.kind].has_cable:
            return
        if self.ze.guess:
            guesses = [self.ze.basis, *guesses]
            source = Source.ESTIMATED
        findings.zs = Value(self.ze.value + before, source, "; ".join(guesses))

    def _hot(self, item: Item) -> float:
        added = self.found[item.id].added
        return added.value if added else 0.0

    def _guesses(self, item: Item) -> list[str]:
        added = self.found[item.id].added
        return [added.basis] if added and added.guess else []

    # Breakers

    def _breaker(self, item: Item, findings: Findings) -> None:
        cable = item.cable or Cable()
        entered = cable.live is not None
        live = cable.live if entered else getattr(findings.inferred.get("live"), "value", None)
        radial, ring = COMMON_BREAKER.get((live, False)), COMMON_BREAKER.get((live, True))
        if radial is None or self.home.lighting(item.id):
            return
        rating = item.breaker.rating if item.breaker else None
        size = f"{live:g} mm²"
        # For 4 mm², only the radial figure is known
        either = might_be_ring(item) and ring is not None
        common = ring if cable.ring else radial
        if rating is None:
            if either:
                findings.notes.append(
                    f"The breaker is not known. On a {size} socket circuit, {radial} A is common "
                    f"for a radial and {ring} A for a ring."
                )
            elif common and not might_be_ring(item):
                shape = "ring" if cable.ring else "radial"
                findings.inferred["breaker"] = Value(
                    common, Source.ESTIMATED,
                    f"a guess. {common} A is common on a {size} {shape} for sockets, "
                    "but what is fitted may differ",
                )
        elif not entered:
            return
        elif either and radial < rating <= ring:
            findings.notes.append(
                f"Ring or radial is not entered. {rating:g} A with {size} is common for a ring, "
                f"while {radial} A is common for a radial."
            )
        elif (common := ring if either else common) and rating > common:
            shape = "circuit" if might_be_ring(item) else "ring" if cable.ring else "radial"
            findings.discrepancies.append(
                f"The breaker is entered as {rating:g} A and the cable as {size}. "
                f"{common} A is common for sockets on a {size} {shape} ({cite('common_socket_breakers')}). Check that both are entered correctly. "
                "If they are, a qualified electrician can say whether they suit each other."
            )
