"""The in-memory state every read is answered from.

It is only ever changed by ``apply``, with records that are already durable. Startup, import
and live writes all go through it, so a restarted service holds exactly what it held before.
"""
from __future__ import annotations

from bisect import bisect_left, insort
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, NamedTuple

from app.domain import (
    Advisory,
    Deployment,
    Exposure,
    FleetSnapshot,
    Freeze,
    PackageId,
    Plan,
    Range,
    Release,
    Requirement,
    Scan,
    Settings,
    Upgrade,
)
from app.reachability import Via, via_of
from app.storage import Record
from app.timeline import Timeline
from app.versions import Version, parse_version
from app.views import advisory_view, package_version_view, package_view, release_view


class Caller(NamedTuple):
    """Who holds a token. ``team_id`` is set exactly for the role ``team``."""

    role: str
    team_id: str | None = None

    @property
    def key(self) -> str:
        return self.role if self.team_id is None else f"{self.role}:{self.team_id}"


class CompletedResponse(NamedTuple):
    """The first response to a request with an idempotency key (§12)."""

    fingerprint: str
    status: int
    body: str


class Summary(NamedTuple):
    day: int
    open_exposures: int
    overdue: int
    exploited_open: int
    risk: int


class State:
    def __init__(self, records: Iterable[Record] = ()) -> None:
        self.highest_day = 0
        self.history_start = 0  # the first day the past can be read at
        self.teams: set[str] = set()
        self.callers: dict[str, Caller] = {}  # by current token
        self.known_tokens: set[str] = set()  # held now or earlier
        self.deployments: dict[str, Deployment] = {}
        self.advisories: dict[str, Advisory] = {}
        self.advisories_by_package: dict[PackageId, dict[str, Advisory]] = {}
        self._releases: dict[tuple[PackageId, Version], Release] = {}
        self._released_versions: dict[PackageId, list[Version]] = {}  # ascending
        self._installable_versions: dict[PackageId, list[Version]] = {}  # ascending
        self.plans: dict[int, Plan] = {}
        self.responses: dict[tuple[str, str], CompletedResponse] = {}
        self._all_deployment_ids: list[str] = []  # ascending
        self._team_deployment_ids: dict[str, list[str]] = {}  # ascending
        self._timeline = Timeline()
        self._via: dict[Scan, Via] = {}  # of the scans read so far; a scan's never changes
        self.apply(records)

    # Reads

    def current_token(self, caller: Caller) -> str:
        return next(token for token, holder in self.callers.items() if holder == caller)

    def release(self, package: PackageId, version: Version) -> Release | None:
        """The release of this version, however either of them is written."""
        return self._releases.get((package, version))

    def deployment_ids(self, team_id: str | None) -> Sequence[str]:
        """Deployment ids in order: one team's, or all for None."""
        if team_id is None:
            return self._all_deployment_ids
        return self._team_deployment_ids.get(team_id, ())

    def exposures_after(
        self, deployment_ids: Sequence[str], after: tuple[str, str] | None, day: int
    ) -> Iterator[Exposure]:
        """Exposures of the (ordered) deployments open at the end of ``day``, in list order,
        following ``after``."""
        start = 0 if after is None else bisect_left(deployment_ids, after[0])
        for deployment_id in deployment_ids[start:]:
            exposures = self.deployments[deployment_id].exposures_on(day)
            for exposure in sorted(exposures, key=lambda e: e.advisory_id):
                if after is None or (deployment_id, exposure.advisory_id) > after:
                    yield exposure

    def ecosystem_of(self, exposure: Exposure) -> str:
        return self.advisories[exposure.advisory_id].package.ecosystem

    def via(self, scan: Scan) -> Via:
        """Which top-level packages bring in each package of ``scan``."""
        via = self._via.get(scan)
        if via is None:
            via = self._via[scan] = via_of(scan.packages, self._releases)
        return via

    def summary(self, day: int) -> Summary:
        """The fleet at the end of ``day``."""
        return Summary(day, *self._timeline.totals(day))

    def snapshot(self) -> FleetSnapshot:
        return FleetSnapshot(
            highest_day=self.highest_day,
            deployments=self.deployments,
            advisories=self.advisories,
            advisories_by_package=self.advisories_by_package,
            releases=self._released_versions,
            installable=self._installable_versions,
            release_records=self._releases,
            plans=self.plans,
        )

    # Changes

    def apply(self, records: Iterable[Record]) -> None:
        for kind, record_id, doc in records:
            if doc is None:
                self._forget_exposure(record_id)
            else:
                _LOADERS[kind](self, doc)

    def _forget_exposure(self, record_id: str) -> None:
        """Drop an exposure whose row is deleted; the scan that closed it has kept its history."""
        deployment_id, advisory_id = record_id.split("/")
        self.deployments[deployment_id].exposures.pop(advisory_id, None)

    def _load_clock(self, doc: dict[str, Any]) -> None:
        self.highest_day = doc["day"]
        self.history_start = doc["history_start"]

    def _load_team(self, doc: dict[str, Any]) -> None:
        self.teams.add(doc["team_id"])

    def _load_token(self, doc: dict[str, Any]) -> None:
        token = doc["token"]
        self.known_tokens.add(token)
        if doc["current"]:
            self.callers[token] = Caller(doc["role"], doc["team_id"])
        else:
            self.callers.pop(token, None)

    def _load_deployment(self, doc: dict[str, Any]) -> None:
        deployment = Deployment(doc["deployment_id"], doc["team_id"])
        self.deployments[deployment.deployment_id] = deployment
        insort(self._all_deployment_ids, deployment.deployment_id)
        insort(
            self._team_deployment_ids.setdefault(deployment.team_id, []), deployment.deployment_id
        )

    def _load_change(self, doc: dict[str, Any]) -> None:
        deployment = self.deployments[doc["deployment_id"]]
        exposed = [
            (deployment, self.advisories[exposure.advisory_id], exposure)
            for exposure in deployment.exposures.values()
        ]
        for entry in exposed:
            self._timeline.remove(*entry)
        deployment.settings.append(Settings(doc["day"], doc["criticality"], tuple(doc["windows"])))
        for entry in exposed:
            self._timeline.add(*entry)

    def _load_scan(self, doc: dict[str, Any]) -> None:
        deployment = self.deployments[doc["deployment_id"]]
        packages = dict(deployment.packages)
        for removed in doc["removed"]:
            del packages[_load_package(removed)]
        for entry in doc["installed"]:
            package, version = load_package_version(entry)
            packages[package] = self._as_released(package, version)
        deployment.scans.append(Scan(doc["day"], packages))
        for advisory_id, opened_day in doc["closed"]:
            self._close_exposure(deployment, self.advisories[advisory_id], opened_day, doc["day"])

    def _as_released(self, package: PackageId, version: Version) -> Version:
        """The release's own version object if it is written the same, so that scans share it."""
        released = self._releases[package, version].version
        return released if released.text == version.text else version

    def _close_exposure(
        self, deployment: Deployment, advisory: Advisory, opened_day: int, day: int
    ) -> None:
        """Move an exposure to the history. It is not among the open ones while loading, as only
        those still open have a row."""
        known = deployment.exposures.pop(advisory.advisory_id, None)
        if known is not None:
            self._timeline.remove(deployment, advisory, known)
        closed = Exposure(
            deployment.deployment_id,
            advisory.advisory_id,
            opened_day,
            advisory.fix_by(opened_day),
            closed_day=day,
        )
        deployment.closed_exposures.append(closed)
        self._timeline.add(deployment, advisory, closed)

    def _load_freeze(self, doc: dict[str, Any]) -> None:
        freeze = Freeze(doc["deployment_id"], doc["first"], doc["last"])
        self.deployments[freeze.deployment_id].freezes.append(freeze)

    def _load_release(self, doc: dict[str, Any]) -> None:
        package, version = load_package_version(doc)
        known = self.release(package, version)
        requires = tuple(
            Requirement(PackageId(package.ecosystem, r["package"]), _load_range(package, r["range"]))
            for r in doc["requires"]
        )
        self._releases[package, version] = Release(
            package, version, doc["day"], doc["yanked_day"], requires
        )
        if known is None:
            insort(self._released_versions.setdefault(package, []), version)
            insort(self._installable_versions.setdefault(package, []), version)
        if doc["yanked_day"] is not None:
            self._installable_versions[package].remove(version)

    def _load_advisory(self, doc: dict[str, Any]) -> None:
        package = _load_package(doc)
        advisory = Advisory(
            advisory_id=doc["advisory_id"],
            package=package,
            ranges=tuple(_load_range(package, r) for r in doc["ranges"]),
            severity=doc["severity"],
            likelihood=doc["likelihood"],
            published_day=doc["published_day"],
            exploited_day=doc["exploited_day"],
        )
        known = self.advisories.get(advisory.advisory_id)
        if known is not None:
            for deployment, exposure in self._exposed_to(known):
                self._timeline.remove(deployment, known, exposure)
                self._timeline.add(deployment, advisory, exposure)
        self.advisories[advisory.advisory_id] = advisory
        self.advisories_by_package.setdefault(advisory.package, {})[advisory.advisory_id] = advisory

    def _exposed_to(self, advisory: Advisory) -> Iterator[tuple[Deployment, Exposure]]:
        for deployment in self.deployments.values():
            exposure = deployment.exposures.get(advisory.advisory_id)
            if exposure is not None:
                yield deployment, exposure

    def _load_exposure(self, doc: dict[str, Any]) -> None:
        exposure = Exposure(**doc)
        deployment = self.deployments[exposure.deployment_id]
        deployment.exposures[exposure.advisory_id] = exposure
        self._timeline.add(deployment, self.advisories[exposure.advisory_id], exposure)

    def _load_plan(self, doc: dict[str, Any]) -> None:
        upgrades = tuple(
            Upgrade(u["deployment_id"], *load_package_version(u))
            for u in doc["upgrades"]
        )
        self.plans[doc["day"]] = Plan(doc["day"], doc["slots"], upgrades)

    def _load_response(self, doc: dict[str, Any]) -> None:
        self.responses[doc["caller"], doc["key"]] = CompletedResponse(
            doc["fingerprint"], doc["status"], doc["body"]
        )


_LOADERS = {
    "clock": State._load_clock,
    "team": State._load_team,
    "token": State._load_token,
    "deployment": State._load_deployment,
    "change": State._load_change,
    "freeze": State._load_freeze,
    "release": State._load_release,
    "advisory": State._load_advisory,
    "scan": State._load_scan,
    "exposure": State._load_exposure,
    "plan": State._load_plan,
    "response": State._load_response,
}


def _load_package(doc: dict[str, Any]) -> PackageId:
    return PackageId(doc["ecosystem"], doc["package"])


def load_package_version(doc: dict[str, Any]) -> tuple[PackageId, Version]:
    package = _load_package(doc)
    return package, parse_version(package.ecosystem, doc["version"])


def _load_range(package: PackageId, doc: dict[str, Any]) -> Range:
    return Range(_load_bound(package, doc["introduced"]), _load_bound(package, doc["fixed"]))


def _load_bound(package: PackageId, text: str | None) -> Version | None:
    return None if text is None else parse_version(package.ecosystem, text)


# Records


def clock_record(day: int, history_start: int) -> Record:
    return Record("clock", "clock", {"day": day, "history_start": history_start})


def team_record(team_id: str) -> Record:
    return Record("team", team_id, {"team_id": team_id})


def token_record(token: str, caller: Caller, *, current: bool) -> Record:
    # Escaped, so that a token with any characters makes a storable id.
    doc = {"token": token, "role": caller.role, "team_id": caller.team_id, "current": current}
    return Record("token", ascii(token), doc)


def deployment_record(deployment_id: str, team_id: str) -> Record:
    doc = {"deployment_id": deployment_id, "team_id": team_id}
    return Record("deployment", deployment_id, doc)


def _dated_id(deployment_id: str, number: int) -> str:
    """Ids of one deployment's records that load in the order of their numbers."""
    return f"{deployment_id}/{number:09d}"


def change_record(deployment_id: str, settings: Settings, number: int) -> Record:
    """``number`` counts the deployment's earlier settings."""
    doc = {
        "deployment_id": deployment_id,
        "day": settings.day,
        "criticality": settings.criticality,
        "windows": list(settings.windows),
    }
    return Record("change", _dated_id(deployment_id, number), doc)


def scan_record(deployment: Deployment, scan: Scan, closed: Iterable[Exposure]) -> Record:
    """The deployment's next scan: how it differs from the last one and what it closes."""
    before = {package: version.text for package, version in deployment.packages.items()}
    doc = {
        "deployment_id": deployment.deployment_id,
        "day": scan.day,
        "installed": [
            package_version_view(package, version)
            for package, version in scan.packages.items()
            if before.get(package) != version.text
        ],
        "removed": [package_view(package) for package in before if package not in scan.packages],
        "closed": [[exposure.advisory_id, exposure.opened_day] for exposure in closed],
    }
    return Record("scan", _dated_id(deployment.deployment_id, len(deployment.scans)), doc)


def freeze_record(freeze: Freeze, number: int) -> Record:
    """``number`` tells the deployment's freezes apart."""
    doc = {"deployment_id": freeze.deployment_id, "first": freeze.first, "last": freeze.last}
    return Record("freeze", f"{freeze.deployment_id}/{number}", doc)


def release_record(release: Release) -> Record:
    doc = {**release_view(release), "yanked_day": release.yanked_day}
    return Record("release", "/".join((*release.package, release.version.text)), doc)


def advisory_record(advisory: Advisory) -> Record:
    return Record("advisory", advisory.advisory_id, advisory_view(advisory))


def exposure_record(exposure: Exposure) -> Record:
    doc = {
        "deployment_id": exposure.deployment_id,
        "advisory_id": exposure.advisory_id,
        "opened_day": exposure.opened_day,
        "fix_by": exposure.fix_by,
    }
    return Record("exposure", f"{exposure.deployment_id}/{exposure.advisory_id}", doc)


def closed_exposure_record(exposure: Exposure) -> Record:
    return exposure_record(exposure)._replace(doc=None)


def response_record(caller: Caller, key: str, response: CompletedResponse) -> Record:
    doc = {"caller": caller.key, "key": key, **response._asdict()}
    return Record("response", f"{caller.key} {key}", doc)
