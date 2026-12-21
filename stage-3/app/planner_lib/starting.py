"""The starting policy: §14 with the shared slots, yanks and freezes of stage 2 and the
requirements between packages of stage 3.

A package's versions are numbered from the oldest and sets of them are integers with one bit per
version, so whether a version is in a range or closes an exposure is a single bit test.
"""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Mapping
from functools import cached_property
from typing import Any, NamedTuple

from app.domain import (
    UNSHARED_ECOSYSTEM,
    Advisory,
    Deployment,
    FleetSnapshot,
    PackageId,
    Range,
    Upgrade,
    exposure_weight,
)

Needs = Mapping[PackageId, int]  # the versions that satisfy it, by required package
Moves = dict[PackageId, int]  # the version number each package moves to


def starting_plan(snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    """Walk the exposures, heaviest first, adding the oldest fix the rules allow. Once no single
    upgrade closes any, add the smallest set for the first exposure one closes, and go on."""
    catalogue, budget = _Catalogue(snapshot), _Budget(slots)
    exposed = _ranked_exposures(snapshot, catalogue, day)
    walk = exposed
    while walk:
        changed = [exposure.target for exposure in walk if _add_single(exposure, budget)]
        changed = changed or _add_smallest_set(exposed, budget)
        # The other deployments have not changed and can only have lost slots, so what was not
        # possible for them still is not.
        walk = [exposure for exposure in exposed if exposure.target in changed]
    return [
        Upgrade(target.deployment_id, package, snapshot.releases[package][number])
        for target in dict.fromkeys(exposure.target for exposure in exposed)
        for package, number in target.moves.items()
    ]


class _Exposed(NamedTuple):
    """An open exposure: where it is, its package and the versions that would close it."""

    target: _Target
    package: PackageId
    closing: int


def _ranked_exposures(snapshot: FleetSnapshot, catalogue: _Catalogue, day: int) -> list[_Exposed]:
    ranked = []
    for deployment in snapshot.deployments.values():
        if not deployment.exposures or not deployment.can_upgrade_on(day):
            continue
        target = _Target(deployment, catalogue)
        for exposure in deployment.exposures.values():
            advisory = snapshot.advisories[exposure.advisory_id]
            weight = exposure_weight(deployment.criticality, advisory, exposure.fix_by, day)
            closing = target.newer(advisory.package) & ~catalogue.affected(advisory)
            rank = (-weight, deployment.deployment_id, advisory.advisory_id)
            ranked.append((rank, _Exposed(target, advisory.package, closing)))
    ranked.sort(key=lambda entry: entry[0])
    return [exposed for _, exposed in ranked]


def _add_single(exposure: _Exposed, budget: _Budget) -> bool:
    """Add the oldest fix that is allowed without any other upgrade, if there is one."""
    target, package, closing = exposure
    if package in target.moves or not closing:
        return False
    fits = budget.affordable(package, closing & target.movable_alone(package))
    if fits:
        target.add({package: next(_numbers(fits))}, budget)
    return bool(fits)


def _add_smallest_set(exposed: list[_Exposed], budget: _Budget) -> list[_Target]:
    """Add the smallest set for the first exposure that has one; the deployments it changed."""
    for exposure in exposed:
        moves = exposure.target.smallest_set(exposure.package, exposure.closing, budget)
        if moves:
            exposure.target.add(moves, budget)
            return [exposure.target]
    return []


def _numbers(versions: int) -> Iterator[int]:
    """The version numbers in a set, oldest first."""
    while versions:
        lowest = versions & -versions
        yield lowest.bit_length() - 1
        versions ^= lowest


class _Catalogue:
    """The releases as numbers and sets of them, worked out as they are needed."""

    def __init__(self, snapshot: FleetSnapshot) -> None:
        self._snapshot = snapshot
        self._keys: dict[PackageId, list[tuple[Any, ...]]] = {}
        self._installable: dict[PackageId, int] = {}
        self._affected: dict[str, int] = {}
        self._needs: dict[tuple[PackageId, int], Needs] = {}

    def number(self, package: PackageId, key: tuple[Any, ...]) -> int:
        """How many releases of the package are older than the version with this key."""
        keys = self._keys.get(package)
        if keys is None:
            keys = [version.key for version in self._snapshot.releases.get(package, ())]
            self._keys[package] = keys
        return bisect_left(keys, key)

    def installable(self, package: PackageId) -> int:
        versions = self._installable.get(package)
        if versions is None:
            installable = self._snapshot.installable[package]
            versions = sum(1 << self.number(package, version.key) for version in installable)
            self._installable[package] = versions
        return versions

    def affected(self, advisory: Advisory) -> int:
        versions = self._affected.get(advisory.advisory_id)
        if versions is None:
            versions = 0
            for affected in advisory.ranges:
                versions |= self._inside(advisory.package, affected)
            self._affected[advisory.advisory_id] = versions
        return versions

    def needs(self, package: PackageId, number: int) -> Needs:
        """What this version of the package requires."""
        needs = self._needs.get((package, number))
        if needs is None:
            version = self._snapshot.releases[package][number]
            requires = self._snapshot.release_records[package, version].requires
            needs = {r.package: self._inside(r.package, r.range) for r in requires}
            self._needs[package, number] = needs
        return needs

    def _inside(self, package: PackageId, versions: Range) -> int:
        inside = -1  # every version
        if versions.fixed is not None:
            inside = (1 << self.number(package, versions.fixed.key)) - 1
        if versions.introduced is not None:
            inside &= -1 << self.number(package, versions.introduced.key)
        return inside


class _Budget:
    """The slots of the plan. A slot once taken can be joined by equal upgrades (stage 2)."""

    def __init__(self, slots: int) -> None:
        self.free = slots
        self._taken: dict[PackageId, int] = {}  # versions with a slot others may join

    def cost(self, package: PackageId, number: int) -> int:
        return 0 if self._taken.get(package, 0) >> number & 1 else 1

    def affordable(self, package: PackageId, versions: int, spent: int = 0) -> int:
        """Those of ``versions`` the package can move to after spending so many of the slots."""
        return versions if spent < self.free else versions & self._taken.get(package, 0)

    def take(self, package: PackageId, number: int) -> None:
        self.free -= self.cost(package, number)
        if package.ecosystem != UNSHARED_ECOSYSTEM:
            self._taken[package] = self._taken.get(package, 0) | 1 << number


class _Target:
    """A deployment the plan may upgrade and the upgrades the plan has for it so far."""

    def __init__(self, deployment: Deployment, catalogue: _Catalogue) -> None:
        self.deployment_id = deployment.deployment_id
        self.moves: Moves = {}
        self._catalogue = catalogue
        self._running = {
            package: catalogue.number(package, version.key)
            for package, version in deployment.packages.items()
        }
        self._alone: dict[PackageId, int] = {}  # answers of movable_alone, until something is added
        self._without_set: dict[PackageId, int] = {}  # closing versions no set reaches, likewise

    def add(self, moves: Moves, budget: _Budget) -> None:
        for package, number in moves.items():
            budget.take(package, number)
        self.moves |= moves
        self._alone.clear()
        self._without_set.clear()

    def newer(self, package: PackageId) -> int:
        """The versions an upgrade can install, requirements aside."""
        return self._catalogue.installable(package) & -2 << self._running[package]

    def movable_alone(self, package: PackageId) -> int:
        """The versions the package can move to without any other upgrade added."""
        versions = self._alone.get(package)
        if versions is None:
            versions = sum(
                1 << number
                for number in _numbers(self.newer(package))
                if self.also_moving(package, number, self.moves) == frozenset()
            )
            self._alone[package] = versions
        return versions

    def smallest_set(self, package: PackageId, closing: int, budget: _Budget) -> Moves | None:
        """The fewest upgrades that move the package to one of ``closing`` and that the rules
        allow to be added together. A failure is remembered, as fewer slots never help."""
        closing &= ~self._without_set.get(package, 0)
        if package in self.moves or not closing:
            return None
        found = _SetSearch(self, budget).run(package, closing)
        if found is None:
            self._without_set[package] = self._without_set.get(package, 0) | closing
        return found

    def also_moving(
        self, package: PackageId, number: int, moves: Mapping[PackageId, int]
    ) -> frozenset[PackageId] | None:
        """The packages that must move as well when, on top of ``moves``, the package moves to
        this version; None if it cannot."""
        also = set()
        for needed, satisfying in self._catalogue.needs(package, number).items():
            if needed not in self._running:
                return None
            if not satisfying >> moves.get(needed, self._running[needed]) & 1:
                also.add(needed)
        for client, satisfying in self._clients.get(package, ()):
            if client not in moves and not satisfying >> number & 1:
                also.add(client)
        for client, client_number in moves.items():
            if not self._catalogue.needs(client, client_number).get(package, -1) >> number & 1:
                also.add(client)
        return None if any(other in moves for other in also) else frozenset(also)

    @cached_property
    def _clients(self) -> dict[PackageId, list[tuple[PackageId, int]]]:
        """For each package, the packages whose running version requires it, and which versions."""
        clients: dict[PackageId, list[tuple[PackageId, int]]] = {}
        for client, number in self._running.items():
            for needed, satisfying in self._catalogue.needs(client, number).items():
                clients.setdefault(needed, []).append((client, satisfying))
        return clients


class _SetSearch:
    """Looks through every set that can work, smallest completions first.

    Once a package's new version is fixed, a requirement it breaks can only be mended by moving
    the package at its other end. So the search moves the packages that must move, one at a
    time, trying each version, until none is left. A branch ends when it cannot stay within the
    slots or cannot become smaller than the smallest set found.
    """

    def __init__(self, target: _Target, budget: _Budget) -> None:
        self._target = target
        self._budget = budget
        self._smallest: Moves | None = None

    def run(self, package: PackageId, closing: int) -> Moves | None:
        self._extend({}, frozenset({package}), spent=0, closing={package: closing})
        return self._smallest

    def _extend(
        self, added: Moves, waiting: frozenset[PackageId], spent: int, closing: Mapping[PackageId, int]
    ) -> None:
        if not waiting:
            self._smallest = added
            return
        moves = {**self._target.moves, **added}
        choices = []
        for package in waiting:
            options = self._options(package, moves, spent, closing)
            if not options:
                return
            choices.append((len(options), package, options))
        _, package, options = min(choices)
        for also, number in options:
            still_waiting = (waiting - {package}) | also
            if self._smallest is None or len(added) + 1 + len(still_waiting) < len(self._smallest):
                cost = self._budget.cost(package, number)
                self._extend({**added, package: number}, still_waiting, spent + cost, closing)

    def _options(
        self, package: PackageId, moves: Moves, spent: int, closing: Mapping[PackageId, int]
    ) -> list[tuple[frozenset[PackageId], int]]:
        """The versions the package can move to, each with what must then move too; those that
        need the fewest others first."""
        versions = closing.get(package) or self._target.newer(package)
        options = []
        for number in _numbers(self._budget.affordable(package, versions, spent)):
            also = self._target.also_moving(package, number, moves)
            if also is not None:
                options.append((also, number))
        return sorted(options, key=lambda option: (len(option[0]), option[1]))
