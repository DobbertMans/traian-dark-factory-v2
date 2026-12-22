"""How each event changes the exposures (stage 4, "Exposures over time").

Events come in the order the service accepted them, which is the order of their moments except
for late scans. An event that is the latest moment opens and closes exposures as of its day. A
late scan has the exposures it touches worked out again from all moments; those that turn out
different are kept as superseded, for reading what was known before.
"""
from __future__ import annotations

from bisect import insort
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace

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
        insort(deployment.scans, scan, key=lambda other: other.day)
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
                    self._work_out_again(deployment, advisory, scan.known)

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

    def _work_out_again(self, deployment: Deployment, advisory: Advisory, known: int) -> None:
        carried = self._carried.get((deployment.deployment_id, advisory.advisory_id))
        periods = exposed_periods(deployment.scans, advisory, carried)
        for exposure in list(_exposures_to(deployment, advisory, 0)):
            period = (exposure.opened_day, exposure.closed_day)
            if period in periods:
                periods.remove(period)
            else:
                self._supersede(deployment, exposure, known)
        for opened_day, closed_day in periods:
            exposure = Exposure(deployment.deployment_id, advisory, opened_day, known, closed_day)
            self._add(deployment, exposure, known)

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


def exposed_periods(
    scans: list[Scan], advisory: Advisory, carried: int | None = None
) -> list[tuple[int, int | None]]:
    """The days on which each exposure to the advisory opened and closed, going through every
    moment at which a deployment with these scans ran something else or the advisory covered
    something else. Those that opened and closed on one day are left out. ``carried`` is the
    opening day of the one the first scan starts with, if that is earlier than the scan."""
    moments = sorted((*scans, *advisory.revisions), key=lambda moment: (moment.day, moment.number))
    periods: list[tuple[int, int | None]] = []
    version = revision = opened_day = None
    for moment in moments:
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
