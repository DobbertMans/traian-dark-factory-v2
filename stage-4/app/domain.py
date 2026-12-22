"""Domain values shared by the state, the operations and the planner."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from app.versions import Version

EXPLOITED_FACTOR = 10
OVERDUE_FACTOR = 5
DAYS_PER_WEEK = 7
UNSHARED_ECOSYSTEM = "plain"
# (lowest severity, days to fix), most severe first (§9).
FIX_DAYS = ((90, 7), (70, 30), (40, 90), (0, 180))


def fix_days(severity: int) -> int:
    return next(days for floor, days in FIX_DAYS if severity >= floor)


def _day_of(dated: Settings | Scan | Revision) -> int:
    return dated.day


def _closed_day_of(exposure: Exposure) -> int | None:
    return exposure.closed_day


def _known_until_of(exposure: Exposure) -> int | None:
    return exposure.known_until


class PackageId(NamedTuple):
    """A package is its ecosystem and its name together; ids order as records list them."""

    ecosystem: str
    name: str


@dataclass(frozen=True, slots=True)
class Range:
    """Versions from ``introduced`` (inclusive) to ``fixed`` (exclusive); None is unbounded."""

    introduced: Version | None
    fixed: Version | None

    def contains(self, version: Version) -> bool:
        return (self.introduced is None or version >= self.introduced) and (
            self.fixed is None or version < self.fixed
        )


@dataclass(frozen=True, slots=True)
class Requirement:
    """What a release needs: another package of its ecosystem at a version inside a range."""

    package: PackageId
    range: Range


@dataclass(frozen=True, slots=True)
class Release:
    package: PackageId
    version: Version
    day: int
    yanked_day: int | None
    requires: tuple[Requirement, ...]


class Reading(NamedTuple):
    """What a read shows: the end of ``day``, as the service knew it at the end of ``known``."""

    day: int
    known: int


@dataclass(frozen=True, slots=True)
class Revision:
    """What an advisory covers, and how severe it is, from a moment on. Moments are ordered by
    day and, within a day, by the number of the event that brought them."""

    day: int
    number: int
    ranges: tuple[Range, ...]  # empty once withdrawn
    severity: int

    def covers(self, version: Version) -> bool:
        return any(r.contains(version) for r in self.ranges)


@dataclass(slots=True, eq=False)
class Advisory:
    """An advisory with its history; ``ranges`` and ``severity`` are the current ones."""

    advisory_id: str
    package: PackageId
    ranges: tuple[Range, ...]
    severity: int
    likelihood: int
    published_day: int
    exploited_day: int | None = None
    flagged_day: int | None = None  # when the service learned of the exploit
    amended_day: int | None = None
    withdrawn_day: int | None = None
    revisions: list[Revision] = field(default_factory=list)  # in the order of their moments

    def affects(self, version: Version) -> bool:
        """Whether the advisory covers the version now."""
        return self.revisions[-1].covers(version)

    def severity_on(self, day: int) -> int:
        """The severity at the end of ``day``, which is not before the publication."""
        return self.revisions[bisect_right(self.revisions, day, key=_day_of) - 1].severity

    def is_exploited_on(self, day: int) -> bool:
        return self.exploited_day is not None and self.exploited_day <= day

    def fix_by(self, opened_day: int) -> int:
        """The day to fix an exposure by, going by the current severity."""
        return opened_day + fix_days(self.severity)


@dataclass(frozen=True, slots=True, eq=False)
class Exposure:
    """One exposure. It is open at the end of every day from ``opened_day`` until, and not
    including, ``closed_day``; None while it is open. The service took it to be so from the end
    of day ``known_from`` until, and not including, ``known_until``; None while it still does."""

    deployment_id: str
    advisory: Advisory
    opened_day: int
    known_from: int
    closed_day: int | None = None
    known_until: int | None = None

    @property
    def advisory_id(self) -> str:
        return self.advisory.advisory_id

    @property
    def fix_by(self) -> int:
        """Going by the advisory's current severity."""
        return self.advisory.fix_by(self.opened_day)

    def fix_by_on(self, day: int) -> int:
        """Going by the severity at the end of ``day``."""
        return self.opened_day + fix_days(self.advisory.severity_on(day))

    def is_open(self, reading: Reading) -> bool:
        day, known = reading
        return (
            self.opened_day <= day
            and self.known_from <= known
            and (self.closed_day is None or day < self.closed_day)
            and (self.known_until is None or known < self.known_until)
        )


@dataclass(frozen=True, slots=True)
class Acceptance:
    """Days from ``first`` to ``last``, both included, on which a risk is accepted."""

    first: int
    last: int


@dataclass(frozen=True, slots=True)
class Freeze:
    """Days from ``first`` to ``last``, both included, on which no plan upgrades a deployment."""

    deployment_id: str
    first: int
    last: int


@dataclass(frozen=True, slots=True)
class Settings:
    """A deployment's criticality and windows from ``day`` on."""

    day: int
    criticality: int
    windows: tuple[int, ...]


@dataclass(frozen=True, slots=True, eq=False)
class Scan:
    """What a deployment runs from a moment on (see ``Revision``). ``known`` is the highest
    accepted day once the scan was: later than ``day`` for a late one. Every scan is its own, so
    they compare by identity."""

    day: int
    number: int
    known: int
    packages: Mapping[PackageId, Version]


@dataclass(slots=True)
class Deployment:
    """A deployment with its history; everything not asked for by day is as it is now."""

    deployment_id: str
    team_id: str
    settings: list[Settings] = field(default_factory=list)  # in day order, never empty once loaded
    scans: list[Scan] = field(default_factory=list)  # in the order of their moments
    exposures: dict[str, Exposure] = field(default_factory=dict)  # open ones, by advisory_id
    closed_exposures: list[Exposure] = field(default_factory=list)  # in closed_day order
    superseded: list[Exposure] = field(default_factory=list)  # in known_until order
    acceptances: dict[str, list[Acceptance]] = field(default_factory=dict)  # by advisory_id
    freezes: list[Freeze] = field(default_factory=list)

    @property
    def criticality(self) -> int:
        return self.settings[-1].criticality

    @property
    def windows(self) -> tuple[int, ...]:
        return self.settings[-1].windows

    @property
    def packages(self) -> Mapping[PackageId, Version]:
        return self.scans[-1].packages if self.scans else {}

    def settings_on(self, day: int) -> Settings:
        """The settings at the end of ``day``."""
        return self.settings[bisect_right(self.settings, day, key=_day_of) - 1]

    def last_scan_by(self, day: int) -> Scan | None:
        """The latest scan up to the end of ``day``, of all known now."""
        count = bisect_right(self.scans, day, key=_day_of)
        return self.scans[count - 1] if count else None

    def scan_on(self, reading: Reading) -> Scan | None:
        """The latest scan up to the end of the day read, of those known by then."""
        scans = self.scans
        for index in range(bisect_right(scans, reading.day, key=_day_of) - 1, -1, -1):
            if scans[index].known <= reading.known:
                return scans[index]
        return None

    def closed_after(self, day: int) -> list[Exposure]:
        return self.closed_exposures[bisect_right(self.closed_exposures, day, key=_closed_day_of):]

    def exposures_on(self, reading: Reading) -> list[Exposure]:
        """The exposures open at the end of the day read, in no particular order."""
        superseded = bisect_right(self.superseded, reading.known, key=_known_until_of)
        candidates = [
            *self.exposures.values(), *self.closed_after(reading.day), *self.superseded[superseded:]
        ]
        return [exposure for exposure in candidates if exposure.is_open(reading)]

    def accepted_until(self, advisory_id: str, day: int) -> int | None:
        """The last day of the acceptances covering ``day``; None if there is none."""
        covering = (a.last for a in self.acceptances.get(advisory_id, ()) if a.first <= day <= a.last)
        return max(covering, default=None)

    def in_window(self, day: int) -> bool:
        return day % DAYS_PER_WEEK in self.windows

    def is_frozen(self, day: int) -> bool:
        return any(freeze.first <= day <= freeze.last for freeze in self.freezes)

    def can_upgrade_on(self, day: int) -> bool:
        """Whether a plan for ``day`` may upgrade this deployment at all."""
        return self.in_window(day) and not self.is_frozen(day)


@dataclass(frozen=True, slots=True)
class Upgrade:
    deployment_id: str
    package: PackageId
    version: Version

    @property
    def slot(self) -> tuple[object, ...]:
        """Upgrades with equal slots share one: all but ``plain`` share by package and version."""
        if self.package.ecosystem == UNSHARED_ECOSYSTEM:
            return self.package, self.deployment_id
        return self.package, self.version


@dataclass(frozen=True, slots=True)
class Plan:
    day: int
    slots: int
    upgrades: tuple[Upgrade, ...]


@dataclass(frozen=True, slots=True)
class FleetSnapshot:
    """What the planner sees. It must not modify anything reachable from here.

    No write runs while a plan is being made, so the snapshot stays consistent throughout.
    """

    highest_day: int
    deployments: Mapping[str, Deployment]
    advisories: Mapping[str, Advisory]  # those not withdrawn
    advisories_by_package: Mapping[PackageId, Mapping[str, Advisory]]
    releases: Mapping[PackageId, Sequence[Version]]  # every release, ascending
    installable: Mapping[PackageId, Sequence[Version]]  # those not yanked, ascending
    release_records: Mapping[tuple[PackageId, Version], Release]  # with what each requires
    plans: Mapping[int, Plan]  # earlier plans, by day


def exposure_weight(criticality: int, advisory: Advisory, fix_by: int, day: int) -> int:
    """The weight on ``day`` of an open exposure whose risk is not accepted (§11)."""
    weight = criticality * advisory.severity_on(day)
    if advisory.is_exploited_on(day):
        weight *= EXPLOITED_FACTOR
    if day > fix_by:
        weight *= OVERDUE_FACTOR
    return weight
