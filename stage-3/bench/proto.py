"""Prototype Stage 3 planner, kept in bench/ until the bootstrap merge.

A deployment's upgrades must leave requirements holding, so the unit of choice is no longer
one upgrade but a *bundle*: a set of upgrades of one deployment that is valid together. Slots
are still shared across deployments, so bundles are chosen by the slots they newly need.

`plan(snapshot, day, slots, requires, params)`; `requires(package_id, version)` lists what the
release that `version` is the same as requires, as (package_id, Range).
"""
from __future__ import annotations

import time
from bisect import bisect_left
from dataclasses import dataclass

from app.domain import Upgrade
from app.planner_lib.model import covers, fix_days, packages_of
from app.planner_lib.policy import FAR, PRIOR, Forecast, Params, is_shared


@dataclass(frozen=True)
class Bundling:
    """How bundles are searched and ranked."""
    exponent: float = 0.8       # a slot set scores gain / slots ** exponent
    per_seed: int = 1           # solutions proposed for each exposed package
    nodes: int = 300            # search nodes for each exposed package while proposing
    exact_nodes: int = 2000     # search nodes of one rule-4 question
    # Work is counted in packages revised by arc consistency: it bounds a whole plan, and is
    # far above what a harness quarter needs (see results.json).
    work: int = 120_000         # for proposing
    exact_work: int = 60_000    # for rule 4
    seconds: float = 0.3        # second guard for a slow machine: propose no further

# --- what a release is worth ------------------------------------------------------------

class Catalog:
    """Releases, advisories and requirements of every package, read once per plan."""

    def __init__(self, snapshot, day: int, requires, params: Params):
        self.snapshot, self.day, self.requires, self.params = snapshot, day, requires, params
        self.packages = packages_of(snapshot)
        self.work = 0
        self._closing: dict = {}
        self._covered: dict = {}
        self._moves: dict = {}
        self._factors: dict = {}
        self.forecast = Forecast(day, params)
        self.general = {a.advisory_id:
                        a.severity * self.forecast.factor(a, day + fix_days(a.severity))
                        for a in snapshot.advisories.values()}
        self._residual: dict = {}
        self._domains: dict = {}
        self._pairs: dict = {}
        self.steps = [round(1000 * k ** (params.gap_percent / 100)) for k in range(FAR + 1)]
        runners: dict = {}
        for deployment in snapshot.deployments.values():
            for key in deployment.packages:
                runners[key] = runners.get(key, 0) + 1
        self.runners = runners
        self.total_runners = sum(runners.values()) or 1
        self.scale = (len(snapshot.advisories) + PRIOR) * self.total_runners

    def residual(self, key) -> list:
        """For each release position, the weight its advisories would open on a newcomer."""
        found = self._residual.get(key)
        if found is None:
            package = self.packages[key]
            diff = [0] * (len(package.versions) + 1)
            for advisory, spans in package.advisories:
                for lo, hi in spans:
                    diff[lo] += self.general[advisory.advisory_id]
                    diff[hi] -= self.general[advisory.advisory_id]
            found, total = [], 0
            for i in range(len(package.versions)):
                total += diff[i]
                found.append(total)
            self._residual[key] = found
        return found

    def covered(self, key) -> list:
        """For each release position, the mask of the package's advisories that cover it."""
        found = self._covered.get(key)
        if found is None:
            package = self.packages[key]
            found = self._covered[key] = [0] * len(package.versions)
            for n, (_, spans) in enumerate(package.advisories):
                bit = 1 << n
                for lo, hi in spans:
                    for i in range(lo, hi):
                        found[i] |= bit
        return found

    def move(self, key, current: int, target: int) -> tuple:
        """What moving from release `current` to `target` closes, and what it costs: the
        weight `target` newly opens plus a discount for all it would still leave open."""
        found = self._moves.get((key, current, target))
        if found is None:
            package, covered = self.packages[key], self.covered(key)
            here, there = covered[current], covered[target]
            closed = [package.advisories[n][0] for n in bits(here & ~there)]
            kept = sum(self.general[package.advisories[n][0].advisory_id]
                       for n in bits(here & there))
            left = self.residual(key)[target]
            found = self._moves[(key, current, target)] = (
                closed, left - kept + self.params.leftover * left)
        return found

    def factor(self, advisory, due: int) -> int:
        found = self._factors.get((advisory.advisory_id, due))
        if found is None:
            found = self._factors[(advisory.advisory_id, due)] = \
                advisory.severity * self.forecast.factor(advisory, due)
        return found

    def damp(self, key) -> int:
        package = self.packages[key]
        share = len(package.advisories) * self.total_runners + PRIOR * self.runners[key]
        return max(self.scale // 10, self.scale - self.params.spread * share)

    def domain(self, key, current):
        """What a deployment running `current` of `key` may run after today: the versions
        (the current one first), their release positions and their requirements."""
        found = self._domains.get((key, current.key))
        if found is None:
            versions, positions = [current], [None]
            needs = [dict(self.requires(key, current))]
            package = self.packages.get(key)
            if package is not None:
                for i, v in enumerate(package.versions):
                    if i not in package.gone and current < v:
                        versions.append(v)
                        positions.append(i)
                        needs.append(dict(self.requires(key, v)))
            deps = frozenset(dep for wanted in needs for dep in wanted)
            found = self._domains[(key, current.key)] = (versions, positions, needs, deps)
        return found

    def pair(self, u, u_now, v, v_now) -> tuple:
        """Which values of two linked packages go together: for each value of one, the mask
        of the other's, both ways. 0 is "stay", and staying both is always fine."""
        found = self._pairs.get((u, u_now.key, v, v_now.key))
        if found is None:
            first, second = self.domain(u, u_now), self.domain(v, v_now)
            forward = self._accepted(first, v, second)
            back = self._accepted(second, u, first)
            # both ways: a goes with b when each requirement on the other holds
            forward_ok = [m & t for m, t in zip(forward, transposed(back, len(forward)))]
            forward_ok[0] |= 1
            found = self._pairs[(u, u_now.key, v, v_now.key)] = (
                forward_ok, transposed(forward_ok, len(back)))
            self._pairs[(v, v_now.key, u, u_now.key)] = (found[1], found[0])
        return found

    @staticmethod
    def _accepted(holder, key, required) -> list:
        """For each value of `holder`, the values of `key` its requirement allows. The values
        of a domain ascend, so a range allows a run of them."""
        versions = required[0]
        everything = (1 << len(versions)) - 1
        made = []
        for wanted in holder[2]:
            allowed = wanted.get(key)
            if allowed is None:
                made.append(everything)
                continue
            low = 0 if allowed.introduced is None else bisect_left(versions, allowed.introduced)
            high = len(versions) if allowed.fixed is None else bisect_left(versions,
                                                                          allowed.fixed)
            made.append(((1 << high) - 1) & ~((1 << low) - 1) if low < high else 0)
        return made


def transposed(table: list, width: int) -> list:
    """The same relation read from the other side."""
    made = [0] * width
    for a, mask in enumerate(table):
        bit = 1 << a
        while mask:
            low = mask & -mask
            made[low.bit_length() - 1] |= bit
            mask ^= low
    return made


# --- one deployment as a constraint problem ----------------------------------------------

def bits(mask: int):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


class Fleet1:
    """One deployment: its packages as variables whose value 0 is "leave as it is". Two
    packages are linked when a release of one requires the other."""

    def __init__(self, catalog: Catalog, deployment, wait: int):
        self.catalog, self.deployment, self.wait = catalog, deployment, wait
        self.names = sorted(deployment.packages)
        index = {key: i for i, key in enumerate(self.names)}
        self.versions, self.positions, full, deps = [], [], [], []
        for key in self.names:
            versions, positions, wanted, required = catalog.domain(key, deployment.packages[key])
            self.versions.append(versions)
            self.positions.append(positions)
            deps.append(required)
            mask = 1
            for a in range(1, len(versions)):
                if all(dep in index for dep in wanted[a]):   # nothing can be added
                    mask |= 1 << a
            full.append(mask)
        self.full = full
        self.allow: list[dict] = [{} for _ in self.names]    # allow[u][v][a]: mask of v
        for u, required in enumerate(deps):
            for dep in required:
                v = index.get(dep)
                if v is not None and v != u and v not in self.allow[u]:
                    self.allow[u][v], self.allow[v][u] = catalog.pair(
                        self.names[u], self.versions[u][0], dep, self.versions[v][0])
        self._support: dict[tuple, int] = {}
        self.component: list = [None] * len(self.names)     # packages linked to each other
        for i in range(len(self.names)):
            if self.component[i] is None:
                members = self.component[i] = [i]
                for u in members:
                    for v in self.allow[u]:
                        if self.component[v] is None:
                            self.component[v] = members
                            members.append(v)
                members.sort()
        self.values: dict[tuple, int] = {}
        self.choices: dict[int, tuple] = {}
        for i, key in enumerate(self.names):
            self._exposed(i, key)

    def _closers(self, i: int, key) -> list:
        """The values of package `i` that close an exposure of its running release, best
        first; the same for every deployment that runs it."""
        catalog, current = self.catalog, self.versions[i][0]
        found = catalog._closing.get((key, current.key))
        if found is None:
            found = catalog._closing[(key, current.key)] = []
            package = catalog.packages.get(key)
            position = None if package is None else package.position(current)
            held = [] if position is None else \
                [spans for _, spans in package.advisories if covers(spans, position)]
            if held:
                residual = catalog.residual(key)
                positions = self.positions[i]
                found.extend(a for a in range(1, len(self.versions[i]))
                             if not all(covers(spans, positions[a]) for spans in held))
                found.sort(key=lambda a: (residual[positions[a]], -a))
        return found

    def _exposed(self, i: int, key) -> None:
        """Record, for a package with an open exposure, the values that close one."""
        full = self.full[i]
        closing = [a for a in self._closers(i, key) if full >> a & 1]
        if closing:
            mask = 0
            for a in closing:
                mask |= 1 << a
            self.choices[i] = (mask, closing)

    # -- worth ------------------------------------------------------------------------

    def value(self, i: int, a: int) -> int:
        """The priority of moving package `i` to value `a`."""
        found = self.values.get((i, a))
        if found is None:
            catalog, key, deployment = self.catalog, self.names[i], self.deployment
            current = catalog.packages[key].position(self.versions[i][0])
            target = self.positions[i][a]
            if current is None:             # the running version is no release we know
                closed, cost = [], (1 + catalog.params.leftover) * catalog.residual(key)[target]
            else:
                closed, cost = catalog.move(key, current, target)
            worth = -cost
            for advisory in closed:
                exposure = deployment.exposures.get(advisory.advisory_id)
                due = exposure.fix_by if exposure else catalog.day + fix_days(advisory.severity)
                worth += catalog.factor(advisory, due)
            found = worth * deployment.criticality * self.wait * catalog.damp(key) \
                // catalog.scale
            self.values[(i, a)] = found
        return found

    def slot(self, i: int, a: int) -> tuple:
        key = self.names[i]
        if is_shared(key):
            return 1, key, self.positions[i][a], ""
        return 0, key, self.positions[i][a], self.deployment.deployment_id

    # -- search -----------------------------------------------------------------------

    def propagate(self, domains: list, queue: list) -> bool:
        """Arc consistency from the packages in `queue`."""
        supports, catalog = self._support, self.catalog
        while queue:
            if catalog.work <= 0:       # out of budget: give up on this question
                return False
            catalog.work -= 1
            u = queue.pop()
            here = domains[u]
            for v, table in self.allow[u].items():
                support = supports.get((u, v, here))
                if support is None:
                    support, mask = 0, here
                    while mask:
                        low = mask & -mask
                        support |= table[low.bit_length() - 1]
                        mask ^= low
                    supports[(u, v, here)] = support
                narrowed = domains[v] & support
                if narrowed != domains[v]:
                    if not narrowed:
                        return False
                    domains[v] = narrowed
                    queue.append(v)
        return True

    def fits(self, assigned: dict, i: int, a: int) -> bool:
        """Whether `i` may move to value `a` beside `assigned`, nothing else moving."""
        for v, table in self.allow[i].items():
            if not table[a] >> assigned.get(v, 0) & 1:
                return False
        return True

    def start(self, assigned: dict, seed: int, mask: int) -> list | None:
        """Domains where `assigned` is settled, nothing else has moved yet and `seed` takes
        a value of `mask`."""
        domains = list(self.full)
        for i, a in assigned.items():
            domains[i] = 1 << a
        domains[seed] &= mask
        if not domains[seed] or not self.propagate(domains, [seed, *assigned]):
            return None
        return domains

    def solutions(self, assigned: dict, seed: int, taken: set, spare: int, limit: int,
                  nodes: int) -> list[dict]:
        """Sets of upgrades that move `seed` to close an exposure, may join `assigned` and
        need at most `spare` slots beyond `taken`: each as {package: value}, only what is
        new. Only what a requirement forces moves. Complete unless `nodes` runs out."""
        mask, order = self.choices[seed]
        if limit == 1 and self.fits(assigned, seed, order[0]):     # nothing else has to move
            alone = self.slot(seed, order[0])
            return [{seed: order[0]}] if alone in taken or spare >= 1 else []
        domains = self.start(assigned, seed, mask)
        if domains is None:
            return []
        found: list[dict] = []
        budget = [nodes]
        members = self.component[seed]

        def search(domains: list) -> None:
            if budget[0] <= 0 or len(found) >= limit:
                return
            budget[0] -= 1
            need, branch, width = set(), None, 0
            for i in members:
                dom = domains[i]
                if dom & 1 or i in assigned:
                    continue
                if dom & (dom - 1):
                    size = dom.bit_count()
                    if branch is None or size < width:
                        branch, width = i, size
                else:
                    slot = self.slot(i, dom.bit_length() - 1)
                    if slot not in taken:
                        need.add(slot)
            if len(need) > spare:
                return
            if branch is None:
                found.append({i: domains[i].bit_length() - 1 for i in members
                              if not domains[i] & 1 and i not in assigned})
                return
            if branch == seed:
                values = order
            else:
                residual = self.catalog.residual(self.names[branch])
                positions = self.positions[branch]
                values = sorted(bits(domains[branch]), key=lambda a: (
                    self.slot(branch, a) not in taken, residual[positions[a]], -a))
            for a in values:
                if domains[branch] >> a & 1:
                    child = list(domains)
                    child[branch] = 1 << a
                    if self.propagate(child, [branch]):
                        search(child)

        search(domains)
        return found

    def holds(self, moved: dict) -> bool:
        """Rule 3 for this deployment's upgrades `moved`."""
        for u in moved:
            for v, table in self.allow[u].items():
                if not table[moved[u]] >> moved.get(v, 0) & 1:
                    return False
        return True


# --- choosing ----------------------------------------------------------------------------

def propose(fleet: Fleet1, assigned: dict, taken: set, spare: int, how: Bundling, seed: int):
    """(slots, worth, upgrades) of the way to close what `seed` leaves open, or None."""
    best = None
    for extra in fleet.solutions(assigned, seed, taken, spare, how.per_seed, how.nodes):
        worth = sum(fleet.value(i, a) for i, a in extra.items())
        if worth > 0 and (best is None or worth > best[1]):
            best = ({fleet.slot(i, a) for i, a in extra.items()}, worth, extra)
    return best


def settle(fleet: Fleet1, assigned: dict, candidates: dict, taken: set, spare: int,
           how: Bundling) -> None:
    """Apply every candidate that needs no further slot, best first."""
    while True:
        free = [(worth, -len(extra), -seed, extra) for seed, (slots, worth, extra)
                in candidates.items() if slots <= taken]
        if not free:
            return
        extra = max(free, key=lambda f: f[:3])[3]
        assigned.update(extra)
        near = {v for i in extra for v in fleet.allow[i]}
        for seed in fleet.choices:
            if seed in assigned:
                candidates.pop(seed, None)
                continue
            found = candidates.get(seed)
            if found is None:
                if seed not in near:
                    continue
            elif len(found[2]) == 1:
                (i, a), = found[2].items()
                if fleet.fits(assigned, i, a):
                    continue
            found = propose(fleet, assigned, taken, spare, how, seed)
            if found is None:
                candidates.pop(seed, None)
            else:
                candidates[seed] = found


def used(fleets: dict, assigned: dict) -> set:
    return {fleets[d].slot(i, a) for d, moved in assigned.items() for i, a in moved.items()}


BATCH = 32      # with this many times more slots left than a set needs, don't re-rank yet


def urgency(fleet: Fleet1) -> int:
    """How much is open on a deployment: who is proposed for first, should work run short."""
    catalog, deployment = fleet.catalog, fleet.deployment
    return deployment.criticality * sum(catalog.general.get(a, 0) for a in deployment.exposures)


def choose(fleets: dict, slots: int, how: Bundling) -> tuple[set, dict]:
    """Take slots a set at a time, the set worth most per slot first."""
    taken: set = set()
    assigned = {d: {} for d in fleets}
    candidates: dict = {d: {} for d in fleets}
    deadline = time.perf_counter() + how.seconds
    catalog = next(iter(fleets.values())).catalog if fleets else None
    if catalog:
        catalog.work = how.work
    for d, fleet in sorted(fleets.items(), key=lambda row: (-urgency(row[1]), row[0])):
        if time.perf_counter() > deadline:
            catalog.work = 0
        found = candidates[d]
        for seed in fleet.choices:
            way = propose(fleet, assigned[d], taken, slots, how, seed)
            if way is not None:
                found[seed] = way
        settle(fleet, assigned[d], found, taken, slots, how)
    while len(taken) < slots:
        spare = slots - len(taken)
        offers: dict = {}                       # slot set -> {deployment: worth}
        for d, found in candidates.items():
            for wanted, worth, _ in found.values():
                need = frozenset(wanted - taken)
                if 0 < len(need) <= spare:
                    by = offers.setdefault(need, {})
                    if worth > by.get(d, 0):
                        by[d] = worth
        if not offers:
            break
        totals = {}
        for need, by in offers.items():
            gain = dict(by)
            if len(need) > 1:
                members = sorted(need)
                for chosen in range(1, (1 << len(members)) - 1):
                    part = frozenset(members[i] for i in bits(chosen))
                    for d, worth in offers.get(part, {}).items():
                        if worth > gain.get(d, 0):
                            gain[d] = worth
            totals[need] = sum(gain.values()) / len(need) ** how.exponent
        ranked = sorted(totals, key=lambda need: (-totals[need], len(need), sorted(need)))
        picked = set(ranked[0])
        for need in ranked[1:]:             # many slots left: take several sets at a time
            if len(picked | need) > spare // BATCH:
                break
            picked |= need
        taken |= picked
        spare = slots - len(taken)
        for d, fleet in fleets.items():
            if any(wanted & picked for wanted, _, _ in candidates[d].values()):
                settle(fleet, assigned[d], candidates[d], taken, spare, how)
        # A set can be picked whose slots not every deployment ends up using: count only what
        # is used, or the rest of the day would be planned around slots nothing fills.
        taken = used(fleets, assigned)
    return taken, assigned


def fill(fleets: dict, slots: int, taken: set, assigned: dict) -> None:
    """For a fleet whose requirements cost more to search than the budget: rule 4 holds once
    every slot is used, so take any upgrade that may go alone, the least harmful first."""
    singles = []
    for d, fleet in fleets.items():
        for i in range(len(fleet.names)):
            if i not in assigned[d]:
                singles.extend((-fleet.value(i, a), d, i, a) for a in bits(fleet.full[i] & ~1)
                               if fleet.fits(assigned[d], i, a))
    for _, d, i, a in sorted(singles):
        slot = fleets[d].slot(i, a)
        if i not in assigned[d] and fleets[d].fits(assigned[d], i, a) \
                and (slot in taken or len(taken) < slots):
            assigned[d][i] = a
            taken.add(slot)


def complete(fleets: dict, slots: int, taken: set, assigned: dict, how: Bundling) -> None:
    """Rule 4: while a slot is left, no set that could close an exposure stays out."""
    if fleets:
        next(iter(fleets.values())).catalog.work = how.exact_work
    again = len(taken) < slots
    while again and len(taken) < slots:
        again = False
        order = []
        for d, fleet in fleets.items():
            for seed in fleet.choices:
                if seed not in assigned[d]:
                    order.append((-fleet.value(seed, fleet.choices[seed][1][0]), d, seed))
        for _, d, seed in sorted(order):
            fleet = fleets[d]
            if seed in assigned[d] or len(taken) >= slots:
                continue
            found = fleet.solutions(assigned[d], seed, taken, slots - len(taken),
                                    how.per_seed, how.exact_nodes)
            if found:
                extra = max(found, key=lambda e: (sum(fleet.value(i, a) for i, a in e.items()),
                                                  -len(e)))
                assigned[d].update(extra)
                taken.update(fleet.slot(i, a) for i, a in extra.items())
                again = True


def fleets_of(snapshot, day: int, requires, params: Params) -> dict:
    catalog = Catalog(snapshot, day, requires, params)
    fleets = {}
    for deployment_id in sorted(snapshot.deployments):
        deployment = snapshot.deployments[deployment_id]
        if deployment.exposures and deployment.can_upgrade_on(day):
            wait = catalog.steps[next(
                (k for k in range(1, FAR) if deployment.can_upgrade_on(day + k)), FAR)]
            fleet = Fleet1(catalog, deployment, wait)
            if fleet.choices:
                fleets[deployment_id] = fleet
    return fleets


def upgrades_of(fleets: dict, assigned: dict) -> list:
    made = []
    for d, moved in sorted(assigned.items()):
        fleet = fleets[d]
        if not fleet.holds(moved):
            raise AssertionError(f"a requirement would break on {d}")
        made.extend(Upgrade(d, fleet.names[i], fleet.versions[i][a])
                    for i, a in sorted(moved.items()))
    return made


def plan(snapshot, day: int, slots: int, requires, params: Params = Params(),
         how: Bundling = Bundling()) -> list:
    if slots <= 0:
        return []
    fleets = fleets_of(snapshot, day, requires, params)
    taken, assigned = choose(fleets, slots, how)
    complete(fleets, slots, taken, assigned, how)
    if fleets and len(taken) < slots and next(iter(fleets.values())).catalog.work <= 0:
        fill(fleets, slots, taken, assigned)
    return upgrades_of(fleets, assigned)


# --- the starting policy of stage 3, as the bench's baseline ------------------------------

def starting(snapshot, day: int, slots: int, requires) -> list:
    """§14 as stage 3 changes it. The service's own version is builder-core's."""
    fleets = fleets_of(snapshot, day, requires, Params())
    if fleets:
        next(iter(fleets.values())).catalog.work = 10 ** 9
    taken: set = set()
    assigned = {d: {} for d in fleets}
    ranked = []
    for d, fleet in fleets.items():
        deployment = fleet.deployment
        for exposure in deployment.exposures.values():
            advisory = snapshot.advisories[exposure.advisory_id]
            weight = deployment.criticality * advisory.severity
            if advisory.exploited_day is not None and advisory.exploited_day <= day:
                weight *= 10
            if day > exposure.fix_by:
                weight *= 5
            ranked.append(((-weight, d, advisory.advisory_id), d,
                           fleet.names.index(advisory.package), advisory))
    ranked.sort(key=lambda row: row[0])

    def single() -> bool:
        for _, d, i, advisory in ranked:
            fleet = fleets[d]
            if i in assigned[d] or i not in fleet.choices:
                continue
            for a in range(1, len(fleet.versions[i])):          # oldest first
                if fleet.full[i] >> a & 1 and not advisory.affects(fleet.versions[i][a]) \
                        and fleet.holds({**assigned[d], i: a}):
                    slot = fleet.slot(i, a)
                    if len(taken) < slots or slot in taken:
                        assigned[d][i] = a
                        taken.add(slot)
                        return True
        return False

    def several() -> bool:
        for _, d, i, advisory in ranked:
            fleet = fleets[d]
            if i in assigned[d] or i not in fleet.choices:
                continue
            found = [e for e in fleet.solutions(assigned[d], i, taken, slots - len(taken),
                                                1000, 20000)
                     if not advisory.affects(fleet.versions[i][e[i]])]
            if found:
                extra = min(found, key=lambda e: (len(e), sorted(e.items())))
                assigned[d].update(extra)
                taken.update(fleet.slot(j, a) for j, a in extra.items())
                return True
        return False

    while single() or several():
        pass
    return upgrades_of(fleets, assigned)
