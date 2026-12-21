"""Domain values shared by the state, the operations and the planner.

Versions are ``(major, minor, patch)`` tuples, so Python's own ordering is the ordering of §3.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

Version = tuple[int, int, int]

EXPLOITED_FACTOR = 10
OVERDUE_FACTOR = 5
DAYS_PER_WEEK = 7
# (lowest severity, days to fix), most severe first (§9).
FIX_DAYS = ((90, 7), (70, 30), (40, 90), (0, 180))


def parse_version(text: str) -> Version:
    """Parse a version whose syntax was already validated."""
    major, minor, patch = text.split(".")
    return int(major), int(minor), int(patch)


def optional_version(text: str | None) -> Version | None:
    return None if text is None else parse_version(text)


def format_version(version: Version) -> str:
    return "{}.{}.{}".format(*version)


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
    package: str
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


@dataclass(slots=True)
class Deployment:
    deployment_id: str
    team_id: str
    criticality: int
    windows: tuple[int, ...]
    packages: dict[str, Version]
    last_scan_day: int | None
    exposures: dict[str, Exposure] = field(default_factory=dict)  # by advisory_id

    def in_window(self, day: int) -> bool:
        return day % DAYS_PER_WEEK in self.windows


@dataclass(frozen=True, slots=True)
class Upgrade:
    deployment_id: str
    package: str
    version: Version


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
    advisories_by_package: Mapping[str, Mapping[str, Advisory]]
    releases: Mapping[str, Sequence[Version]]  # ascending
    release_days: Mapping[str, Mapping[Version, int]]
    plans: Mapping[int, Plan]  # earlier plans, by day


def exposure_weight(criticality: int, advisory: Advisory, fix_by: int, day: int) -> int:
    """The weight of an open exposure on ``day`` (§11)."""
    weight = criticality * advisory.severity
    if advisory.exploited_day is not None and advisory.exploited_day <= day:
        weight *= EXPLOITED_FACTOR
    if day > fix_by:
        weight *= OVERDUE_FACTOR
    return weight
