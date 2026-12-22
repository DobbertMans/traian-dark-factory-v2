"""The fleet's totals at the end of any day (§11), kept as day-by-day differences.

Each exposure adds its share on the days its weight changes: when it opens, turns overdue, is
exploited, gets another criticality and closes. The totals of a day are the sum of the
differences up to it, so reading any past day costs the same as reading the latest.
"""
from __future__ import annotations

from bisect import bisect_right, insort
from collections.abc import Iterator
from typing import NamedTuple

from app.domain import Advisory, Deployment, Exposure, exposure_weight


class Totals(NamedTuple):
    open_exposures: int = 0
    overdue: int = 0
    exploited_open: int = 0
    risk: int = 0


class Timeline:
    def __init__(self) -> None:
        self._days: list[int] = []  # days with a difference, ascending
        self._differences: dict[int, Totals] = {}

    def add(self, deployment: Deployment, advisory: Advisory, exposure: Exposure) -> None:
        self._apply(deployment, advisory, exposure, sign=1)

    def remove(self, deployment: Deployment, advisory: Advisory, exposure: Exposure) -> None:
        """Take back an earlier ``add``; the arguments must still be as they were then."""
        self._apply(deployment, advisory, exposure, sign=-1)

    def totals(self, day: int) -> Totals:
        """The totals at the end of ``day``."""
        days = self._days[: bisect_right(self._days, day)]
        return Totals(*map(sum, zip(*(self._differences[d] for d in days), strict=True)))

    def _apply(
        self, deployment: Deployment, advisory: Advisory, exposure: Exposure, sign: int
    ) -> None:
        for day, change in _differences(deployment, advisory, exposure):
            known = self._differences.get(day)
            if known is None:
                insort(self._days, day)
                known = Totals()
            self._differences[day] = Totals(
                *(total + sign * part for total, part in zip(known, change, strict=True))
            )


def _differences(
    deployment: Deployment, advisory: Advisory, exposure: Exposure
) -> Iterator[tuple[int, tuple[int, ...]]]:
    closed_day = exposure.closed_day
    days = {exposure.opened_day, exposure.fix_by + 1}
    days.update(settings.day for settings in deployment.settings)
    if advisory.exploited_day is not None:
        days.add(advisory.exploited_day)
    share = Totals()
    for day in sorted(days):
        if day >= exposure.opened_day and (closed_day is None or day < closed_day):
            new_share = _share(deployment, advisory, exposure, day)
            yield day, tuple(new - old for new, old in zip(new_share, share, strict=True))
            share = new_share
    if closed_day is not None:
        yield closed_day, tuple(-part for part in share)


def _share(deployment: Deployment, advisory: Advisory, exposure: Exposure, day: int) -> Totals:
    criticality = deployment.settings_on(day).criticality
    return Totals(
        open_exposures=1,
        overdue=int(exposure.is_overdue_on(day)),
        exploited_open=int(advisory.is_exploited_on(day)),
        risk=exposure_weight(criticality, advisory, exposure.fix_by, day),
    )
