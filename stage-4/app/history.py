"""How each event changes the exposures (stage 4, "Exposures over time").

Events come in the order the service accepted them, which is the order of their moments except
for late scans. An event that is the latest moment opens and closes exposures as of its day. A
late scan has the exposures it touches worked out again from its day on; those that turn out
different are kept as superseded, for reading what was known before.
"""
from __future__ import annotations

from bisect import bisect_left, insort
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from operator import attrgetter

from app.domain import (
    Acceptance,
    Advisory,
    Deployment,
    Exposure,
    PackageId,
    Reading,
    Revision,
    Scan,
    Settings,
)
from app.timeline import Timeline, Totals

Exposed = tuple[Deployment, Exposure]
_day_of = attrgetter("day")


class History:
    def __init__(self, deployments: Mapping[str, Deployment]) -> None:
        self._deployments = deployments
        self._advisories: dict[PackageId, list[Advisory]] = {}  # withdrawn ones included
        self._carried: dict[tuple[str, str], int] = {}
        self._timeline = Timeline()

    def totals(self, reading: Reading) -> Totals:
        return self._timeline.totals(reading)

    def carry(self, deployment_id: str, advisory_id: str, opened_day: int) -> None:
        """An exposure that a deployment's first scan shows had opened earlier, on this day."""
        self._carried[deployment_id, advisory_id] = opened_day

    def change(self, deployment: Deployment, settings: Settings) -> None:
        exposed = [(deployment, exposure) for exposure in deployment.exposures.values()]
        with self._reweighed(exposed, settings.day, settings.day):
            deployment.settings.append(settings)

    def accept(self, deployment: Deployment, advisory_id: str, acceptance: Acceptance) -> None:
        exposed = [(deployment, deployment.exposures[advisory_id])]
        with self._reweighed(exposed, acceptance.first, acceptance.first):
            deployment.acceptances.setdefault(advisory_id, []).append(acceptance)

    def publish(self, advisory: Advisory) -> None:
        self._advisories.setdefault(advisory.package, []).append(advisory)
        self._follow(advisory, advisory.published_day)

    def revise(self, advisory: Advisory, revision: Revision) -> None:
        """An amendment or a withdrawal."""
        exposed = [
            (deployment, deployment.exposures[advisory.advisory_id])
            for deployment in self._deployments.values()
            if advisory.advisory_id in deployment.exposures
        ]
        with self._reweighed(exposed, revision.day, revision.day):
            advisory.revisions.append(revision)
        self._follow(advisory, revision.day)

    def flag(self, advisory: Advisory, exploited_day: int, day: int) -> None:
        """On ``day`` the service learns that the advisory is exploited since ``exploited_day``."""
        exposed = [
            (deployment, exposure)
            for deployment in self._deployments.values()
            for exposure in _exposures_to(deployment, advisory, exploited_day)
        ]
        with self._reweighed(exposed, exploited_day, day):
            advisory.exploited_day, advisory.flagged_day = exploited_day, day

    def scan(self, deployment: Deployment, scan: Scan) -> None:
        last = deployment.last_scan_by(scan.day)
        before = last.packages if last else {}
        insort(deployment.scans, scan, key=_day_of)
        latest = scan.day == scan.known  # no moment follows it
        for package in before.keys() | scan.packages.keys():
            old, new = before.get(package), scan.packages.get(package)
            if old == new:
                continue
            for advisory in self._advisories.get(package, ()):
                if latest:
                    affected = new is not None and advisory.affects(new)
                    self._set_exposed(deployment, advisory, affected, scan.day)
                elif any(_covers(r, old) != _covers(r, new) for r in advisory.revisions):
                    self._work_out_again(deployment, advisory, scan)

    @contextmanager
    def _reweighed(self, exposed: list[Exposed], first: int, known: int) -> Iterator[None]:
        """What is done within changes the weight of these exposures from day ``first`` on, as
        learned on day ``known``."""
        for deployment, exposure in exposed:
            self._timeline.remove(deployment, exposure, first, known)
        yield
        for deployment, exposure in exposed:
            self._timeline.add(deployment, exposure, first, known)

    def _follow(self, advisory: Advisory, day: int) -> None:
        """Open and close the exposures to an advisory that covers something else from now on."""
        for deployment in self._deployments.values():
            version = deployment.packages.get(advisory.package)
            if version is not None:
                self._set_exposed(deployment, advisory, advisory.affects(version), day)

    def _set_exposed(
        self, deployment: Deployment, advisory: Advisory, exposed: bool, day: int
    ) -> None:
        """Whether the deployment is exposed from now on, the latest moment, on ``day``."""
        known = deployment.exposures.get(advisory.advisory_id)
        if exposed and known is None:
            opened_day = self._opening_day(deployment, advisory, day)
            self._add(deployment, Exposure(deployment.deployment_id, advisory, opened_day, day), day)
        elif not exposed and known is not None:
            self._timeline.remove(deployment, known, day, day)
            del deployment.exposures[advisory.advisory_id]
            if known.opened_day < day:  # else no day ended with it
                deployment.closed_exposures.append(replace(known, closed_day=day))

    def _opening_day(self, deployment: Deployment, advisory: Advisory, day: int) -> int:
        if len(deployment.scans) > 1:
            return day
        return self._carried.get((deployment.deployment_id, advisory.advisory_id), day)

    def _add(self, deployment: Deployment, exposure: Exposure, known: int) -> None:
        self._timeline.add(deployment, exposure, exposure.opened_day, known)
        if exposure.closed_day is None:
            deployment.exposures[exposure.advisory_id] = exposure
        else:
            insort(deployment.closed_exposures, exposure, key=lambda e: e.closed_day)

    def _work_out_again(self, deployment: Deployment, advisory: Advisory, late: Scan) -> None:
        touched = list(_exposures_to(deployment, advisory, late.day - 1))
        carried = self._carried.get((deployment.deployment_id, advisory.advisory_id))
        periods = _periods_from(late.day, deployment.scans, advisory, touched, carried)
        for exposure in touched:
            period = (exposure.opened_day, exposure.closed_day)
            if period in periods:
                periods.remove(period)
            else:
                self._supersede(deployment, exposure, late.known)
        for opened_day, closed_day in periods:
            exposure = Exposure(
                deployment.deployment_id, advisory, opened_day, late.known, closed_day)
            self._add(deployment, exposure, late.known)

    def _supersede(self, deployment: Deployment, exposure: Exposure, known: int) -> None:
        self._timeline.remove(deployment, exposure, exposure.opened_day, known)
        if exposure.closed_day is None:
            del deployment.exposures[exposure.advisory_id]
        else:
            deployment.closed_exposures.remove(exposure)
        if exposure.known_from < known:  # else no day ended with it known
            deployment.superseded.append(replace(exposure, known_until=known))


def _exposures_to(deployment: Deployment, advisory: Advisory, day: int) -> Iterator[Exposure]:
    """The deployment's exposures to the advisory not closed by ``day``, as known now."""
    for exposure in deployment.closed_after(day):
        if exposure.advisory is advisory:
            yield exposure
    exposure = deployment.exposures.get(advisory.advisory_id)
    if exposure is not None:
        yield exposure


def _covers(revision: Revision, version: object) -> bool:
    return version is not None and revision.covers(version)


def _periods_from(
    day: int, scans: list[Scan], advisory: Advisory, touched: list[Exposure], carried: int | None
) -> list[tuple[int, int | None]]:
    """The days on which each exposure not over before ``day`` opened and closed, going through
    every moment from then on at which the deployment ran something else or the advisory covered
    something else. Those that opened and closed on one day are left out.

    ``touched`` are these exposures as known so far, which is right up to ``day``. ``carried`` is
    the opening day of the one the first scan starts with, if that is earlier than the scan."""
    first_scan = bisect_left(scans, day, key=_day_of)
    first_revision = bisect_left(advisory.revisions, day, key=_day_of)
    opened_day = version = None
    if first_scan > 0:
        version = scans[first_scan - 1].packages.get(advisory.package)
        opened_day = next((e.opened_day for e in touched if e.opened_day < day), None)
    revision = advisory.revisions[first_revision - 1] if first_revision > 0 else None
    periods: list[tuple[int, int | None]] = []
    moments = (*scans[first_scan:], *advisory.revisions[first_revision:])
    for moment in sorted(moments, key=lambda moment: (moment.day, moment.number)):
        if isinstance(moment, Scan):
            version = moment.packages.get(advisory.package)
        else:
            revision = moment
        exposed = revision is not None and _covers(revision, version)
        if exposed and opened_day is None:
            opened_day = moment.day
            if moment is scans[0] and carried is not None:
                opened_day = carried
        elif not exposed and opened_day is not None:
            if opened_day < moment.day:
                periods.append((opened_day, moment.day))
            opened_day = None
    if opened_day is not None:
        periods.append((opened_day, None))
    return periods
