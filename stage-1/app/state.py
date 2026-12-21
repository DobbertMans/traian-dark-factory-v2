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
    Plan,
    Range,
    Upgrade,
    Version,
    exposure_weight,
    format_version,
    optional_version,
    parse_version,
)
from app.storage import Record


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
        self.teams: set[str] = set()
        self.callers: dict[str, Caller] = {}  # by current token
        self.known_tokens: set[str] = set()  # held now or earlier
        self.deployments: dict[str, Deployment] = {}
        self.advisories: dict[str, Advisory] = {}
        self.advisories_by_package: dict[str, dict[str, Advisory]] = {}
        self.releases: dict[str, list[Version]] = {}  # ascending
        self.release_days: dict[str, dict[Version, int]] = {}
        self.plans: dict[int, Plan] = {}
        self.responses: dict[tuple[str, str], CompletedResponse] = {}
        self._all_deployment_ids: list[str] = []  # ascending
        self._team_deployment_ids: dict[str, list[str]] = {}  # ascending
        self._summary: Summary | None = None
        self.apply(records)

    # Reads

    def current_token(self, caller: Caller) -> str:
        return next(token for token, holder in self.callers.items() if holder == caller)

    def is_released(self, package: str, version: Version) -> bool:
        return version in self.release_days.get(package, ())

    def deployment_ids(self, team_id: str | None) -> Sequence[str]:
        """Deployment ids in order: one team's, or all for None."""
        if team_id is None:
            return self._all_deployment_ids
        return self._team_deployment_ids.get(team_id, ())

    def exposures_after(
        self, deployment_ids: Sequence[str], after: tuple[str, str] | None
    ) -> Iterator[Exposure]:
        """Open exposures of the (ordered) deployments in list order, following ``after``."""
        start = 0 if after is None else bisect_left(deployment_ids, after[0])
        for deployment_id in deployment_ids[start:]:
            exposures = self.deployments[deployment_id].exposures
            for advisory_id in sorted(exposures):
                if after is None or (deployment_id, advisory_id) > after:
                    yield exposures[advisory_id]

    def is_overdue(self, exposure: Exposure) -> bool:
        return self.highest_day > exposure.fix_by

    def summary(self) -> Summary:
        """The fleet on the highest accepted day, computed once between writes."""
        if self._summary is None:
            self._summary = self._summarize()
        return self._summary

    def snapshot(self) -> FleetSnapshot:
        return FleetSnapshot(
            highest_day=self.highest_day,
            deployments=self.deployments,
            advisories=self.advisories,
            advisories_by_package=self.advisories_by_package,
            releases=self.releases,
            release_days=self.release_days,
            plans=self.plans,
        )

    def _summarize(self) -> Summary:
        count = overdue = exploited = risk = 0
        for deployment in self.deployments.values():
            for exposure in deployment.exposures.values():
                advisory = self.advisories[exposure.advisory_id]
                count += 1
                overdue += self.is_overdue(exposure)
                exploited += advisory.exploited_day is not None
                risk += exposure_weight(
                    deployment.criticality, advisory, exposure.fix_by, self.highest_day
                )
        return Summary(self.highest_day, count, overdue, exploited, risk)

    # Changes

    def apply(self, records: Iterable[Record]) -> None:
        for kind, record_id, doc in records:
            if doc is None:
                self._close_exposure(record_id)
            else:
                _LOADERS[kind](self, doc)
        self._summary = None

    def _close_exposure(self, record_id: str) -> None:
        deployment_id, advisory_id = record_id.split("/")
        del self.deployments[deployment_id].exposures[advisory_id]

    def _load_clock(self, doc: dict[str, Any]) -> None:
        self.highest_day = doc["day"]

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
        deployment_id, team_id = doc["deployment_id"], doc["team_id"]
        known = self.deployments.get(deployment_id)
        if known is None:
            insort(self._all_deployment_ids, deployment_id)
            insort(self._team_deployment_ids.setdefault(team_id, []), deployment_id)
        self.deployments[deployment_id] = Deployment(
            deployment_id=deployment_id,
            team_id=team_id,
            criticality=doc["criticality"],
            windows=tuple(doc["windows"]),
            packages={name: parse_version(text) for name, text in doc["packages"].items()},
            last_scan_day=doc["last_scan_day"],
            exposures={} if known is None else known.exposures,
        )

    def _load_release(self, doc: dict[str, Any]) -> None:
        package, version = doc["package"], parse_version(doc["version"])
        insort(self.releases.setdefault(package, []), version)
        self.release_days.setdefault(package, {})[version] = doc["day"]

    def _load_advisory(self, doc: dict[str, Any]) -> None:
        advisory = Advisory(
            advisory_id=doc["advisory_id"],
            package=doc["package"],
            ranges=tuple(
                Range(optional_version(r["introduced"]), optional_version(r["fixed"]))
                for r in doc["ranges"]
            ),
            severity=doc["severity"],
            likelihood=doc["likelihood"],
            published_day=doc["published_day"],
            exploited_day=doc["exploited_day"],
        )
        self.advisories[advisory.advisory_id] = advisory
        self.advisories_by_package.setdefault(advisory.package, {})[advisory.advisory_id] = advisory

    def _load_exposure(self, doc: dict[str, Any]) -> None:
        exposure = Exposure(**doc)
        self.deployments[exposure.deployment_id].exposures[exposure.advisory_id] = exposure

    def _load_plan(self, doc: dict[str, Any]) -> None:
        upgrades = tuple(
            Upgrade(u["deployment_id"], u["package"], parse_version(u["version"]))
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
    "release": State._load_release,
    "advisory": State._load_advisory,
    "exposure": State._load_exposure,
    "plan": State._load_plan,
    "response": State._load_response,
}


# Records


def clock_record(day: int) -> Record:
    return Record("clock", "clock", {"day": day})


def team_record(team_id: str) -> Record:
    return Record("team", team_id, {"team_id": team_id})


def token_record(token: str, caller: Caller, *, current: bool) -> Record:
    # Escaped, so that a token with any characters makes a storable id.
    doc = {"token": token, "role": caller.role, "team_id": caller.team_id, "current": current}
    return Record("token", ascii(token), doc)


def deployment_record(deployment: Deployment) -> Record:
    doc = {
        "deployment_id": deployment.deployment_id,
        "team_id": deployment.team_id,
        "criticality": deployment.criticality,
        "windows": list(deployment.windows),
        "packages": {name: format_version(v) for name, v in deployment.packages.items()},
        "last_scan_day": deployment.last_scan_day,
    }
    return Record("deployment", deployment.deployment_id, doc)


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
