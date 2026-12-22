"""The starting policy: §14 with the shared slots, yanks and freezes of stage 2 and the
requirements between packages of stage 3.

A package's versions are numbered from the oldest and sets of them are integers with one bit per
version, so whether a version is in a range or closes an exposure is a single bit test.
"""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Mapping
from functools import cached_property
from heapq import heappop, heappush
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
from app.versions import Version

Needs = Mapping[PackageId, int]  # the versions that satisfy it, by required package
Moves = dict[PackageId, int]  # the version number each package moves to


def starting_plan(snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    """Walk the exposures, heaviest first, adding the oldest fix the rules allow. Once no single
    upgrade closes any, add the smallest set for the first exposure one closes, and go on."""
    return walk(snapshot, day, slots, {})


def walk(
    snapshot: FleetSnapshot,
    day: int,
    slots: int,
    chosen: Mapping[str, Mapping[PackageId, Version]],
    brief: bool = False,
) -> list[Upgrade]:
    """The upgrades of ``chosen`` ({deployment: {package: version}}, which the rules allow within
    ``slots``) and everything the starting policy adds to them, so that the result holds rule 4.

    With ``brief`` an exposure is passed over when every version that closes it also closes a
    heavier one on the same deployment's package: rule 4 holds all the same, as whatever could be
    added for it could be added for those, and the walk is several times shorter."""
    catalogue, budget = _Catalogue(snapshot), _Budget(slots)
    exposed = _ranked_exposures(snapshot, catalogue, day)
    if brief:
        exposed = _without_covered(exposed)
    targets = {exposure.target.deployment_id: exposure.target for exposure in exposed}
    for deployment_id, moves in chosen.items():
        if deployment_id not in targets:
            targets[deployment_id] = _Target(snapshot.deployments[deployment_id], catalogue)
        numbers = {p: catalogue.number(p, version.key) for p, version in moves.items()}
        targets[deployment_id].add(numbers, budget)
    ranks: dict[_Target, list[int]] = {target: [] for target in targets.values()}
    for rank, exposure in enumerate(exposed):
        ranks.setdefault(exposure.target, []).append(rank)

    # What was not possible for a deployment only becomes possible when the plan changes that
    # deployment, as the others can only take slots away. So only those are looked at again.
    walk = list(range(len(exposed)))
    without_single = walk.copy()
    while walk:
        changed = {exposed[rank].target for rank in walk if _add_single(exposed[rank], budget)}
        changed = changed or _add_smallest_set(exposed, without_single, budget)
        walk = sorted(rank for target in changed for rank in ranks[target])
        for rank in walk:
            heappush(without_single, rank)
    return [
        Upgrade(target.deployment_id, package, snapshot.releases[package][number])
        for target in ranks
        for package, number in target.moves.items()
    ]


class _Exposed(NamedTuple):
    """An open exposure: where it is, its package and the versions that would close it."""

    target: _Target
    package: PackageId
    closing: int


def _ranked_exposures(snapshot: FleetSnapshot, catalogue: _Catalogue, day: int) -> list[_Exposed]:
    """The exposures some version closes, heaviest first. Of those on one deployment's package
    that the same versions close, only the heaviest: the walk treats the others like it."""
    ranked: list[tuple[tuple[int, str, str], _Exposed]] = []
    # What all deployments with an exposure to an advisory, opened the same day, have in common.
    shared: dict[tuple[str, int], tuple[PackageId, int, int]] = {}
    for deployment in snapshot.deployments.values():
        if not deployment.exposures or not deployment.can_upgrade_on(day):
            continue
        target, criticality = _Target(deployment, catalogue), deployment.criticality
        newer: dict[PackageId, int] = {}
        heaviest: dict[tuple[PackageId, int], tuple[int, str]] = {}
        accepted = deployment.acceptances  # most have none, and there are many exposures
        for exposure in deployment.exposures.values():
            advisory_id = exposure.advisory_id
            if advisory_id in accepted and deployment.accepted_until(advisory_id, day) is not None:
                continue
            key = (advisory_id, exposure.opened_day)
            found = shared.get(key)
            if found is None:
                advisory = exposure.advisory
                found = shared[key] = (  # exposure_weight is proportional to criticality
                    advisory.package,
                    exposure_weight(1, advisory, exposure.fix_by, day),
                    catalogue.affected(advisory),
                )
            package, weight, affected = found
            versions = newer.get(package)
            if versions is None:
                versions = newer[package] = target.newer(package)
            closing = versions & ~affected
            if not closing:
                continue
            rank = (-weight * criticality, advisory_id)
            best = heaviest.get((package, closing))
            if best is None or rank < best:
                heaviest[package, closing] = rank
        ranked += [
            ((weight, deployment.deployment_id, advisory_id), _Exposed(target, package, closing))
            for (package, closing), (weight, advisory_id) in heaviest.items()
        ]
    ranked.sort(key=lambda entry: entry[0])
    return [exposed for _, exposed in ranked]


def _without_covered(exposed: list[_Exposed]) -> list[_Exposed]:
    """Those with a closing version that no heavier one of the same package has."""
    seen: dict[tuple[_Target, PackageId], int] = {}
    kept = []
    for exposure in exposed:
        target, package, closing = exposure
        before = seen.get((target, package), 0)
        if closing & ~before:
            seen[target, package] = before | closing
            kept.append(exposure)
    return kept


def _add_single(exposure: _Exposed, budget: _Budget) -> bool:
    """Add the oldest fix that is allowed without any other upgrade, if there is one."""
    target, package, closing = exposure
    if package in target.moves:
        return False
    number = target.oldest_alone(package, budget.affordable(package, closing))
    if number is None:
        return False
    target.add({package: number}, budget)
    return True


def _add_smallest_set(exposed: list[_Exposed], ranks: list[int], budget: _Budget) -> set[_Target]:
    """Add the smallest set for the first exposure that has one; the deployments it changed.
    ``ranks`` is a heap, and loses the exposures up to that one."""
    while ranks:
        target, package, closing = exposed[heappop(ranks)]
        moves = target.smallest_set(package, closing, budget)
        if moves:
            target.add(moves, budget)
            return {target}
    return set()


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
        self._ever_needed: dict[PackageId, frozenset[PackageId]] = {}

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

    def ever_needed(self, package: PackageId) -> frozenset[PackageId]:
        """The packages required by any version of the package."""
        needed = self._ever_needed.get(package)
        if needed is None:
            numbers = range(len(self._snapshot.releases[package]))
            needed = frozenset(other for number in numbers for other in self.needs(package, number))
            self._ever_needed[package] = needed
        return needed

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

    def unpaid(self, packages: frozenset[PackageId]) -> int:
        """How many of the packages have no version with a slot, so that each needs a slot."""
        return sum(1 for package in packages if package not in self._taken)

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
        self.size = len(self._running)
        self._without_set: dict[PackageId, int] = {}  # closing versions no set reaches, likewise
        self._not_alone: dict[PackageId, int] = {}  # versions that need others to move, likewise

    def add(self, moves: Moves, budget: _Budget) -> None:
        for package, number in moves.items():
            budget.take(package, number)
        self.moves |= moves
        self._without_set.clear()
        self._not_alone.clear()

    def newer(self, package: PackageId) -> int:
        """The versions an upgrade can install, requirements aside."""
        return self._catalogue.installable(package) & -2 << self._running[package]

    def oldest_alone(self, package: PackageId, versions: int) -> int | None:
        """The oldest of ``versions``, all newer than the running one, that the package can move
        to without any other upgrade added."""
        known = self._not_alone.get(package, 0)
        versions &= ~known
        if versions:  # what the others require of it, moved or left as they are
            for client, number in self.moves.items():
                versions &= self._catalogue.needs(client, number).get(package, -1)
            for client, allowed in self._clients.get(package, ()):
                if client not in self.moves:
                    versions &= allowed
        for number in _numbers(versions):
            for needed, satisfying in self._catalogue.needs(package, number).items():
                running = self._running.get(needed)
                if running is None or not satisfying >> self.moves.get(needed, running) & 1:
                    break
            else:
                return number
            self._not_alone[package] = self._not_alone.get(package, 0) | 1 << number
        return None

    def smallest_set(self, package: PackageId, closing: int, budget: _Budget) -> Moves | None:
        """The fewest upgrades that move the package to one of ``closing`` and that the rules
        allow to be added together. A failure is remembered, as fewer slots never help."""
        closing &= ~self._without_set.get(package, 0)
        if package in self.moves or not closing:
            return None
        found = _SetSearch(self, budget, package, closing).run()
        if found is None:
            self._without_set[package] = self._without_set.get(package, 0) | closing
        return found

    def options(
        self, package: PackageId, versions: int, moves: Mapping[PackageId, int]
    ) -> Iterator[tuple[int, frozenset[PackageId]]]:
        """Which of ``versions`` the package can move to on top of ``moves``, oldest first, each
        with the packages that must then move as well."""
        for client, number in moves.items():
            versions &= self._catalogue.needs(client, number).get(package, -1)
        clients = [c for c in self._clients.get(package, ()) if c[0] not in moves]
        for number in _numbers(versions):
            needed = self._needed_moves(package, number, moves)
            if needed is not None:
                outdated = (client for client, allowed in clients if not allowed >> number & 1)
                yield number, needed.union(outdated)

    def _needed_moves(
        self, package: PackageId, number: int, moves: Mapping[PackageId, int]
    ) -> frozenset[PackageId] | None:
        """The packages that must move for this version's requirements; None if they cannot hold."""
        waiting = []
        for needed, satisfying in self._catalogue.needs(package, number).items():
            if needed not in self._running:
                return None
            if not satisfying >> moves.get(needed, self._running[needed]) & 1:
                if needed in moves:
                    return None
                waiting.append(needed)
        return frozenset(waiting)

    @cached_property
    def neighbours(self) -> dict[PackageId, set[PackageId]]:
        """For each package, the others any version of which it requires or is required by."""
        neighbours: dict[PackageId, set[PackageId]] = {package: set() for package in self._running}
        for client in self._running:
            for needed in self._catalogue.ever_needed(client) & self._running.keys():
                neighbours[client].add(needed)
                neighbours[needed].add(client)
        return neighbours

    @cached_property
    def _clients(self) -> dict[PackageId, list[tuple[PackageId, int]]]:
        """For each package, the packages whose running version requires it, and which versions."""
        clients: dict[PackageId, list[tuple[PackageId, int]]] = {}
        for client, number in self._running.items():
            for needed, satisfying in self._catalogue.needs(client, number).items():
                clients.setdefault(needed, []).append((client, satisfying))
        return clients


class _SetSearch:
    """Finds the smallest set that moves one package to one of the versions that are wanted.

    Once a package's new version is fixed, a requirement it breaks can only be mended by moving
    the package at its other end. So the search moves the packages that must move, one at a
    time, trying each version, until none is left. How that goes on depends only on which
    packages wait, the slots left and the fixed versions the packages not yet moved can still
    conflict with, so the answer is remembered for each such situation.
    """

    def __init__(self, target: _Target, budget: _Budget, package: PackageId, closing: int) -> None:
        self._target = target
        self._budget = budget
        self._package = package
        self._closing = closing
        self._known: dict[tuple[object, ...], Moves | None] = {}

    def run(self) -> Moves | None:
        return self._completion({}, frozenset({self._package}), spent=0)

    def _completion(self, added: Moves, waiting: frozenset[PackageId], spent: int) -> Moves | None:
        """The fewest upgrades that complete the set, or None if nothing does."""
        if not waiting:
            return {}
        slots_left = self._budget.free - spent
        if len(waiting) > slots_left and self._budget.unpaid(waiting) > slots_left:
            return None  # every waiting package moves, so no search can fit them in
        if slots_left >= self._target.size - len(added):
            slots_left = self._target.size  # enough for whatever follows, so no matter how many
        situation = (waiting, slots_left, self._still_in_play(added))
        if situation not in self._known:
            self._known[situation] = self._shortest(added, waiting, spent)
        return self._known[situation]

    def _shortest(self, added: Moves, waiting: frozenset[PackageId], spent: int) -> Moves | None:
        moves = {**self._target.moves, **added}
        choices = []
        for package in waiting:
            options = self._options(package, moves, spent)
            if not options:
                return None
            choices.append((len(options), package, options))
        _, package, options = min(choices)
        shortest = None
        for number, also in options:
            still_waiting = (waiting - {package}) | also
            if shortest is not None and len(still_waiting) + 1 >= len(shortest):
                continue
            cost = self._budget.cost(package, number)
            rest = self._completion({**added, package: number}, still_waiting, spent + cost)
            if rest is not None and (shortest is None or len(rest) + 1 < len(shortest)):
                shortest = {package: number, **rest}
        return shortest

    def _still_in_play(self, added: Moves) -> frozenset[tuple[PackageId, int]]:
        neighbours = self._target.neighbours
        return frozenset(
            (package, number) for package, number in added.items()
            if not neighbours[package] <= added.keys()
        )

    def _options(
        self, package: PackageId, moves: Moves, spent: int
    ) -> list[tuple[int, frozenset[PackageId]]]:
        """The versions the package can move to, each with what must then move too; those that
        need the fewest others first."""
        versions = self._closing if package == self._package else self._target.newer(package)
        affordable = self._budget.affordable(package, versions, spent)
        options = self._target.options(package, affordable, moves)
        return sorted(options, key=lambda option: (len(option[1]), option[0]))
