"""The in-memory state every read is answered from.

It is only ever changed by ``apply``, with records that are already durable. Startup, import
and live writes all go through it, so a restarted service holds exactly what it held before.
"""
from __future__ import annotations

from bisect import bisect_left, insort
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, NamedTuple

from app.domain import (
    Acceptance,
    Advisory,
    Deployment,
    Exposure,
    FleetSnapshot,
    Freeze,
    PackageId,
    Plan,
    Range,
    Reading,
    Release,
    Requirement,
    Revision,
    Scan,
    Settings,
    Upgrade,
)
from app.history import History
from app.reachability import Via, via_of
from app.storage import Record
from app.versions import Version, parse_version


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


class Clock(NamedTuple):
    """The days the service goes by. The last two only change by an import."""

    day: int = 0  # the highest accepted one
    history_start: int = 0  # the first one that can be read
    sealed_day: int = 0  # what was known before it can neither be read nor changed


class State:
    def __init__(self, records: Iterable[Record] = ()) -> None:
        self.clock = Clock()
        self.event_count = 0
        self.teams: set[str] = set()
        self.callers: dict[str, Caller] = {}  # by current token
        self.known_tokens: set[str] = set()  # held now or earlier
        self.deployments: dict[str, Deployment] = {}
        self.advisories: dict[str, Advisory] = {}
        self._in_force: dict[str, Advisory] = {}  # those not withdrawn
        self._in_force_by_package: dict[PackageId, dict[str, Advisory]] = {}
        self._releases: dict[tuple[PackageId, Version], Release] = {}
        self._released_versions: dict[PackageId, list[Version]] = {}  # ascending
        self._installable_versions: dict[PackageId, list[Version]] = {}  # ascending
        self.plans: dict[int, Plan] = {}
        self.responses: dict[tuple[str, str], CompletedResponse] = {}
        self._all_deployment_ids: list[str] = []  # ascending
        self._team_deployment_ids: dict[str, list[str]] = {}  # ascending
        self._history = History(self.deployments)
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
        self, deployment_ids: Sequence[str], after: tuple[str, str] | None, reading: Reading
    ) -> Iterator[Exposure]:
        """The (ordered) deployments' exposures open on the day read, in list order, following
        ``after``."""
        start = 0 if after is None else bisect_left(deployment_ids, after[0])
        for deployment_id in deployment_ids[start:]:
            exposures = self.deployments[deployment_id].exposures_on(reading)
            for exposure in sorted(exposures, key=lambda e: e.advisory_id):
                if after is None or (deployment_id, exposure.advisory_id) > after:
                    yield exposure

    def via(self, scan: Scan) -> Via:
        """Which top-level packages bring in each package of ``scan``."""
        via = self._via.get(scan)
        if via is None:
            via = self._via[scan] = via_of(scan.packages, self._releases)
        return via

    def summary(self, reading: Reading) -> Summary:
        """The fleet at the end of the day read."""
        return Summary(reading.day, *self._history.totals(reading))

    def snapshot(self) -> FleetSnapshot:
        return FleetSnapshot(
            highest_day=self.clock.day,
            deployments=self.deployments,
            advisories=self._in_force,
            advisories_by_package=self._in_force_by_package,
            releases=self._released_versions,
            installable=self._installable_versions,
            release_records=self._releases,
            plans=self.plans,
        )

    # Changes

    def apply(self, records: Iterable[Record]) -> None:
        for kind, record_id, doc in records:
            if kind == "event":
                self.event_count = int(record_id)
                _EVENTS[doc["event"]](self, doc)
            else:
                _LOADERS[kind](self, doc)

    def _load_clock(self, doc: dict[str, Any]) -> None:
        self.clock = Clock(**doc)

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

    def _load_carried(self, doc: dict[str, Any]) -> None:
        self._history.carry(doc["deployment_id"], doc["advisory_id"], doc["opened_day"])

    def _load_freeze(self, doc: dict[str, Any]) -> None:
        freeze = Freeze(doc["deployment_id"], doc["first"], doc["last"])
        self.deployments[freeze.deployment_id].freezes.append(freeze)

    def _load_release(self, doc: dict[str, Any]) -> None:
        package, version = _load_package_version(doc)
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

    def _load_plan(self, doc: dict[str, Any]) -> None:
        upgrades = tuple(
            Upgrade(u["deployment_id"], *_load_package_version(u))
            for u in doc["upgrades"]
        )
        self.plans[doc["day"]] = Plan(doc["day"], doc["slots"], upgrades)

    def _load_response(self, doc: dict[str, Any]) -> None:
        self.responses[doc["caller"], doc["key"]] = CompletedResponse(
            doc["fingerprint"], doc["status"], doc["body"]
        )


    # Events, in the order the service accepted them

    def _change(self, doc: dict[str, Any]) -> None:
        settings = Settings(doc["day"], doc["criticality"], tuple(doc["windows"]))
        self._history.change(self.deployments[doc["deployment_id"]], settings)

    def _publish(self, doc: dict[str, Any]) -> None:
        advisory_id, package, day = doc["advisory_id"], _load_package(doc), doc["day"]
        ranges, severity = _load_ranges(package, doc["ranges"]), doc["severity"]
        advisory = Advisory(advisory_id, package, ranges, severity, doc["likelihood"], day)
        advisory.revisions.append(Revision(day, self.event_count, ranges, severity))
        self.advisories[advisory_id] = self._in_force[advisory_id] = advisory
        self._in_force_by_package.setdefault(package, {})[advisory_id] = advisory
        self._history.publish(advisory)

    def _amend(self, doc: dict[str, Any]) -> None:
        advisory, day = self.advisories[doc["advisory_id"]], doc["day"]
        advisory.ranges = _load_ranges(advisory.package, doc["ranges"])
        advisory.severity = doc["severity"]
        advisory.amended_day = day
        revision = Revision(day, self.event_count, advisory.ranges, advisory.severity)
        self._history.revise(advisory, revision)

    def _withdraw(self, doc: dict[str, Any]) -> None:
        advisory = self.advisories[doc["advisory_id"]]
        advisory.withdrawn_day = doc["day"]
        del self._in_force[advisory.advisory_id]
        del self._in_force_by_package[advisory.package][advisory.advisory_id]
        revision = Revision(doc["day"], self.event_count, (), advisory.severity)
        self._history.revise(advisory, revision)

    def _flag(self, doc: dict[str, Any]) -> None:
        self._history.flag(self.advisories[doc["advisory_id"]], doc["exploited_day"], doc["day"])

    def _scan(self, doc: dict[str, Any]) -> None:
        deployment, day = self.deployments[doc["deployment_id"]], doc["day"]
        before = deployment.last_scan_by(day)
        packages = dict(before.packages) if before else {}
        for removed in doc["removed"]:
            del packages[_load_package(removed)]
        for entry in doc["installed"]:
            package, version = _load_package_version(entry)
            packages[package] = self._as_released(package, version)
        self._history.scan(deployment, Scan(day, self.event_count, doc["known"], packages))

    def _as_released(self, package: PackageId, version: Version) -> Version:
        """The release's own version object if it is written the same, so that scans share it."""
        released = self._releases[package, version].version
        return released if released.text == version.text else version

    def _accept(self, doc: dict[str, Any]) -> None:
        deployment = self.deployments[doc["deployment_id"]]
        self._history.accept(deployment, doc["advisory_id"], Acceptance(doc["first"], doc["last"]))


_LOADERS = {
    "clock": State._load_clock,
    "team": State._load_team,
    "token": State._load_token,
    "deployment": State._load_deployment,
    "carried": State._load_carried,
    "freeze": State._load_freeze,
    "release": State._load_release,
    "plan": State._load_plan,
    "response": State._load_response,
}
_EVENTS = {
    "change": State._change,
    "publication": State._publish,
    "amendment": State._amend,
    "withdrawal": State._withdraw,
    "flag": State._flag,
    "scan": State._scan,
    "acceptance": State._accept,
}


def _load_package(doc: dict[str, Any]) -> PackageId:
    return PackageId(doc["ecosystem"], doc["package"])


def _load_package_version(doc: dict[str, Any]) -> tuple[PackageId, Version]:
    package = _load_package(doc)
    return package, parse_version(package.ecosystem, doc["version"])


def _load_ranges(package: PackageId, docs: list[dict[str, Any]]) -> tuple[Range, ...]:
    return tuple(_load_range(package, doc) for doc in docs)


def _load_range(package: PackageId, doc: dict[str, Any]) -> Range:
    return Range(_load_bound(package, doc["introduced"]), _load_bound(package, doc["fixed"]))


def _load_bound(package: PackageId, text: str | None) -> Version | None:
    return None if text is None else parse_version(package.ecosystem, text)
