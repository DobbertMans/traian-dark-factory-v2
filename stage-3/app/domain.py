"""Domain values shared by the state, the operations and the planner."""
from __future__ import annotations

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


class PackageId(NamedTuple):
    """A package is its ecosystem and its name together; ids order as records list them."""

    ecosystem: str
    name: str


@dataclass(frozen=True, slots=True)
class Release:
    package: PackageId
    version: Version
    day: int
    yanked_day: int | None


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
class Advisory:
    advisory_id: str
    package: PackageId
    ranges: tuple[Range, ...]
    severity: int
    likelihood: int
    published_day: int
    exploited_day: int | None

    def affects(self, version: Version) -> bool:
        return any(r.contains(version) for r in self.ranges)

    def fix_by(self, opened_day: int) -> int:
        return opened_day + next(days for floor, days in FIX_DAYS if self.severity >= floor)


@dataclass(frozen=True, slots=True)
class Exposure:
    """An open exposure; closed ones are not kept."""

    deployment_id: str
    advisory_id: str
    opened_day: int
    fix_by: int


@dataclass(frozen=True, slots=True)
class Freeze:
    """Days from ``first`` to ``last``, both included, on which no plan upgrades a deployment."""

    deployment_id: str
    first: int
    last: int


@dataclass(slots=True)
class Deployment:
    deployment_id: str
    team_id: str
    criticality: int
    windows: tuple[int, ...]
    packages: dict[PackageId, Version]
    last_scan_day: int | None
    exposures: dict[str, Exposure] = field(default_factory=dict)  # by advisory_id
    freezes: list[Freeze] = field(default_factory=list)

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
    advisories: Mapping[str, Advisory]
    advisories_by_package: Mapping[PackageId, Mapping[str, Advisory]]
    releases: Mapping[PackageId, Sequence[Version]]  # every release, ascending
    installable: Mapping[PackageId, Sequence[Version]]  # those not yanked, ascending
    plans: Mapping[int, Plan]  # earlier plans, by day


def exposure_weight(criticality: int, advisory: Advisory, fix_by: int, day: int) -> int:
    """The weight of an open exposure on ``day`` (§11)."""
    weight = criticality * advisory.severity
    if advisory.exploited_day is not None and advisory.exploited_day <= day:
        weight *= EXPLOITED_FACTOR
    if day > fix_by:
        weight *= OVERDUE_FACTOR
    return weight
