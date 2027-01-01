"""Compares an estimated resistance with a baseline from earlier load steps.

See "Specification: baseline and drift" in docs/sensors.md. A baseline says
what was normal when it was set, not that the wiring was sound.

No Home Assistant code belongs here. Times are in seconds.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import sqrt

from .estimator import Estimate, Step, summary

DAY = 86400
# Every build has the same default, so that a period for testing cannot end up
# in a release. People can choose another one for their own installation
DEFAULT_LEARNING_DAYS = 28
LEARNING_DAYS_LIMITS = (1, 90)

BASELINE_STEPS = 50
# The two halves of the steps may differ by this share, plus the margin
HALVES_AGREE = 0.06
# Standard errors that are taken as noise
MARGIN = 3
# A change needs this many of the steps behind the estimate to be this new
RECENT_STEPS = 20
RECENT_DAYS = 28

# A rise beyond this share, plus the margin, is more than temperature explains.
# 0.4% per °C, the IET's figure for copper, and a cable 30 °C warmer than while
# learning. The 30 °C is a choice of ours, not a published limit
ALLOWANCE = 0.12
# A rise must last this share of the learning period, and for this many steps
SUSTAINED = 0.1
SUSTAINED_STEPS = 20


class LearningState(StrEnum):
    LEARNING = "learning"
    """Too few days or load steps so far."""
    NOT_OK = "not_ok"
    """Enough of both, but the estimate has a problem."""
    UNSTEADY = "unsteady"
    """The first and second half of the steps disagree."""
    READY = "ready"


@dataclass(frozen=True)
class Baseline:
    resistance: float
    error: float
    """Standard error, ohms. Covers scatter only."""
    steps: int
    first: float
    last: float
    """Times of the first and last step it is from."""
    days: int
    """The learning period it was set with."""
    time: float
    """When it was set."""
    update_interval: float
    min_step: float
    """Settings of the estimate, because other ones can shift the result."""


@dataclass(frozen=True)
class Learning:
    state: LearningState
    day: int
    days: int
    steps: int
    resistance: float | None = None
    """What the baseline would be. Only when it is ready."""
    error: float | None = None
    first: float | None = None
    last: float | None = None


@dataclass(frozen=True)
class Change:
    share: float
    """Relative to the baseline. Positive when the resistance is higher."""
    margin: float
    """Smaller changes either way are no more than noise."""


def learn(
    steps: Sequence[Step], since: float | None, now: float, days: int, is_ok: bool
) -> Learning:
    """How far learning is. Without `since` it started at the first step."""
    used = [step for step in steps if since is None or step.time >= since]
    start = since if since is not None else used[0].time if used else now
    elapsed = max(0.0, now - start) / DAY
    day = min(int(elapsed) + 1, days)
    if elapsed < days or len(used) < BASELINE_STEPS:
        return Learning(LearningState.LEARNING, day, days, len(used))
    if not is_ok:
        return Learning(LearningState.NOT_OK, day, days, len(used))
    middle, error = summary(used)
    half = len(used) // 2
    (early, early_error), (late, late_error) = summary(used[:half]), summary(used[half:])
    allowed = HALVES_AGREE * middle + MARGIN * sqrt(early_error**2 + late_error**2)
    if middle <= 0 or abs(late - early) > allowed:
        return Learning(LearningState.UNSTEADY, day, days, len(used))
    return Learning(
        LearningState.READY, day, days, len(used), middle, error, used[0].time, used[-1].time
    )


def change(
    baseline: Baseline | None, estimate: Estimate, latest: Sequence[Step], now: float
) -> Change | None:
    """How far the estimate is from the baseline. None when that is not known.

    `latest` are the steps behind the estimate. Old ones say nothing about today.
    """
    if baseline is None or estimate.resistance is None or estimate.error is None:
        return None
    if sum(step.time > now - RECENT_DAYS * DAY for step in latest) < RECENT_STEPS:
        return None
    return Change(
        (estimate.resistance - baseline.resistance) / baseline.resistance,
        MARGIN * sqrt(estimate.error**2 + baseline.error**2) / baseline.resistance,
    )


@dataclass(frozen=True)
class Watch:
    """Whether a resistance has risen and stayed higher. Kept over restarts."""

    is_high: bool = False
    above: float | None = None
    """When it was first above the limit, without falling below it since."""
    below: float | None = None
    """When it came back below the allowance, while it still counts as high."""


def watch(
    before: Watch, found: Change | None, latest: Sequence[Step], now: float, days: int
) -> Watch:
    """Follows the change. `days` is the learning period of the baseline.

    While the change is not known, nothing is decided, and the time goes on.
    """
    if found is None:
        return before
    lasting = SUSTAINED * days * DAY
    if before.is_high:
        if found.share >= ALLOWANCE:
            return Watch(True, before.above)
        below = now if before.below is None else before.below
        return Watch() if now - below >= lasting else Watch(True, before.above, below)
    if found.share <= ALLOWANCE + found.margin:
        return Watch()
    above = now if before.above is None else before.above
    newer = sum(step.time > above for step in latest)
    return Watch(now - above >= lasting and newer >= SUSTAINED_STEPS, above)
