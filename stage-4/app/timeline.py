"""The fleet's totals at the end of any day (§11), kept as day-by-day differences.

Each exposure adds its share on the days its weight changes: when it opens, turns overdue, is
exploited, gets another criticality or severity, is accepted or no longer, and closes. The
totals of a day are the sum of the differences up to it, so any day costs the same to read.

What the service learns late changes earlier days. Those differences are kept once more by the
day it learned of them, so they can be taken off again to read what it knew before.
"""
from __future__ import annotations

from bisect import bisect_right, insort
from collections.abc import Iterator
from typing import NamedTuple

from app.domain import Deployment, Exposure, Reading, exposure_weight, fix_days


class Totals(NamedTuple):
    open_exposures: int = 0
    overdue: int = 0
    exploited_open: int = 0
    risk: int = 0


class Timeline:
    def __init__(self) -> None:
        self._now = _Differences()
        self._learned: dict[int, _Differences] = {}  # late changes, by the day they were learned

    def add(self, deployment: Deployment, exposure: Exposure, first: int, known: int) -> None:
        """Count the exposure from day ``first`` on, as learned on day ``known``."""
        self._change(deployment, exposure, first, known, sign=1)

    def remove(self, deployment: Deployment, exposure: Exposure, first: int, known: int) -> None:
        """Take back an earlier ``add`` from day ``first`` on, as learned on day ``known``. The
        deployment, the exposure and its advisory must still be as they were then."""
        self._change(deployment, exposure, first, known, sign=-1)

    def totals(self, reading: Reading) -> Totals:
        day, known = reading
        totals = self._now.until(day)
        for learned, differences in self._learned.items():
            if learned > known:
                late = differences.until(day)
                totals = Totals(*(now - part for now, part in zip(totals, late, strict=True)))
        return totals

    def _change(
        self, deployment: Deployment, exposure: Exposure, first: int, known: int, sign: int
    ) -> None:
        for day, difference in _shares(deployment, exposure, first):
            self._now.add(day, difference, sign)
            if day < known:
                self._learned.setdefault(known, _Differences()).add(day, difference, sign)


class _Differences:
    def __init__(self) -> None:
        self._days: list[int] = []  # days with a difference, ascending
        self._by_day: dict[int, Totals] = {}

    def add(self, day: int, difference: Totals, sign: int) -> None:
        known = self._by_day.get(day)
        if known is None:
            insort(self._days, day)
            known = Totals()
        self._by_day[day] = Totals(
            known[0] + sign * difference[0],
            known[1] + sign * difference[1],
            known[2] + sign * difference[2],
            known[3] + sign * difference[3],
        )

    def until(self, day: int) -> Totals:
        """The sum of the differences up to ``day``."""
        days = self._days[: bisect_right(self._days, day)]
        return Totals(*map(sum, zip(*(self._by_day[d] for d in days), strict=True)))


def _shares(
    deployment: Deployment, exposure: Exposure, first: int
) -> Iterator[tuple[int, Totals]]:
    """The differences an exposure makes, counting it from day ``first`` on."""
    first = max(first, exposure.opened_day)
    end = exposure.closed_day
    if end is not None and end <= first:
        return
    share = Totals()
    later = {day for day in _turning_points(deployment, exposure) if day > first}
    for day in (first, *sorted(later)):
        if end is None or day < end:
            new = _share(deployment, exposure, day)
            if new != share:
                yield day, _minus(new, share)
                share = new
    if end is not None:
        yield end, _minus(Totals(), share)


def _minus(new: Totals, old: Totals) -> Totals:
    return Totals(new[0] - old[0], new[1] - old[1], new[2] - old[2], new[3] - old[3])


def _turning_points(deployment: Deployment, exposure: Exposure) -> set[int]:
    """The days on which the exposure's share can change."""
    advisory = exposure.advisory
    days = {settings.day for settings in deployment.settings}
    for revision in advisory.revisions:
        days.add(revision.day)
        days.add(exposure.opened_day + fix_days(revision.severity) + 1)
    if advisory.exploited_day is not None:
        days.add(advisory.exploited_day)
    for acceptance in deployment.acceptances.get(advisory.advisory_id, ()):
        days.add(acceptance.first)
        days.add(acceptance.last + 1)
    return days


def _share(deployment: Deployment, exposure: Exposure, day: int) -> Totals:
    advisory = exposure.advisory
    exploited = int(advisory.is_exploited_on(day))
    if deployment.accepted_until(advisory.advisory_id, day) is not None:
        return Totals(1, 0, exploited, 0)
    fix_by = exposure.fix_by_on(day)
    criticality = deployment.settings_on(day).criticality
    return Totals(1, int(day > fix_by), exploited, exposure_weight(criticality, advisory, fix_by, day))
